"""SQLite files written by the sqlite package, checked by SQLite itself (Python's sqlite3):
the file must pass PRAGMA integrity_check and hold exactly the rows a real database
holds after the same changes."""
import os,sqlite3,tempfile,unittest
from pathlib import Path
from support import compile,run

def v(x):
    if x is None:return 'n'
    if isinstance(x,bool):raise TypeError
    if isinstance(x,int):return 'i%d'%x
    if isinstance(x,float):return 'f'+repr(x)
    if isinstance(x,bytes):return 'b'+x.hex()
    return 'x'+x.encode().hex()
def line(*fields):return '\t'.join(fields)
def rows(path,table):
    c=sqlite3.connect(path)
    try:return c.execute(f'select rowid,* from "{table}" order by rowid').fetchall()
    finally:c.close()
def healthy(path):
    c=sqlite3.connect(path)
    try:return [r[0] for r in c.execute('pragma integrity_check')]
    finally:c.close()

class SqliteWriteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binary=compile('tests/sqlite_write.neo','sqlite-write');cls.dump=compile('tests/sqlite_dump.neo','sqlite-dump');cls.tmp=tempfile.TemporaryDirectory(prefix='neo-sqlite-write-');cls.dir=Path(cls.tmp.name)
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def write(self,source,name,script):
        path=self.dir/name;out=run(self.binary,str(source),str(path),data=('\n'.join(script)+'\n').encode(),timeout=300).decode().splitlines()
        self.assertEqual(out[-1],'saved');return path,out[:-1]
    def test_new_database_tables_and_every_kind_of_value(self):
        values=[(None,'plain',0,1.5,b''),(None,'',1,-0.0,b'\x00\xff'),(None,'tab\tand\nnewline and é中',-1,1e300,bytes(range(256))),(None,None,127,None,None),(None,'x',128,2.0,b'a'),
            (None,'x',-129,3.25,b'a'),(None,'x',32767,-1e-300,b'a'),(None,'x',32768,0.1,b'a'),(None,'x',-8388609,1/3,b'a'),(None,'x',2**31,5.0,b'a'),(None,'x',-2**47-1,6.0,b'a'),(None,'x',2**63-1,7.0,b'a'),(None,'x',-2**63,8.0,b'a')]
        script=[line('create','CREATE TABLE t(id INTEGER PRIMARY KEY, name TEXT, n INTEGER, f REAL, data BLOB)'),line('create','create table if not exists "odd name" ([a b], `c`)')]
        script+=[line('insert','t',*map(v,r)) for r in values]+[line('insert','odd name',v('one'),v(2))]
        path,out=self.write('-','new.db',script)
        self.assertEqual(out,['ok 0','ok 0']+['ok %d'%(i+1) for i in range(len(values))]+['ok 1'])
        self.assertEqual(healthy(path),['ok'])
        self.assertEqual(rows(path,'t'),[(i+1,i+1)+r[1:] for i,r in enumerate(values)]);self.assertEqual(rows(path,'odd name'),[(1,'one',2)])
        # SQLite can go on using the file: its own inserts, an index, a vacuum.
        c=sqlite3.connect(path);c.execute("insert into t(name,n) values('from sqlite',99)");c.execute('create index later on t(n)');c.commit();c.execute('vacuum')
        self.assertEqual(c.execute('select id from t where n=99').fetchall(),[(len(values)+1,)]);self.assertEqual([r[0] for r in c.execute('pragma integrity_check')],['ok']);c.close()
        # And with the index there, this package declines to write.
        _,out=self.write(path,'indexed.db',[line('insert','t',v(None),v('no'),v(1),v(1.0),v(b''))]);self.assertEqual(out,['error a database with an index cannot be written yet'])
    def test_rowids_puts_deletes_and_refusals(self):
        script=[line('create','CREATE TABLE t(id INTEGER PRIMARY KEY,name TEXT)'),line('create','CREATE TABLE plain(a,b)'),
            line('insert','t',v(10),v('ten')),line('insert','t',v(None),v('eleven')),line('insert','t',v(5),v('five')),line('insert','t',v(10),v('again')),
            line('put','t','5',v(None),v('FIVE')),line('put','t','7',v(7),v('seven')),line('put','t','8',v(9),v('wrong')),line('delete','t','11'),line('delete','t','404'),
            line('insert','t',v(None),v('after delete')),line('insert','t',v('text'),v('bad key')),line('insert','t',v(1)),line('insert','nope',v(1)),
            line('insert','plain',v(1),v('one')),line('put','plain','-3',v(-3),v('minus three')),line('insert','plain',v(2),v('two')),
            line('create','CREATE TABLE t(x)'),line('create','CREATE TABLE u(a UNIQUE)'),line('create','CREATE TABLE w(a TEXT PRIMARY KEY)'),line('create','CREATE TABLE sqlite_x(a)'),line('create','DROP TABLE t'),
            line('drop','plain'),line('drop','plain'),line('create','CREATE TABLE plain(z)'),line('insert','plain',v('fresh'))]
        path,out=self.write('-','rowids.db',script)
        self.assertEqual(out,['ok 0','ok 0','ok 10','ok 11','ok 5','error rowid 10 already exists','ok 5','ok 7','error the INTEGER PRIMARY KEY value differs from the rowid','ok 0','ok 0',
            'ok 11','error the INTEGER PRIMARY KEY value must be an integer or null','error table t has 2 columns, 1 values given','error no table nope',
            'ok 1','ok -3','ok 2','error table t already exists','error UNIQUE, a PRIMARY KEY that is not one INTEGER column, and WITHOUT ROWID need what this package does not write',
            'error UNIQUE, a PRIMARY KEY that is not one INTEGER column, and WITHOUT ROWID need what this package does not write',"error table names starting with sqlite_ are SQLite's own",
            'error not a CREATE TABLE statement this package can use','ok 0','error no table plain','ok 0','ok 1'])
        self.assertEqual(healthy(path),['ok']);self.assertEqual(rows(path,'t'),[(5,5,'FIVE'),(7,7,'seven'),(10,10,'ten'),(11,11,'after delete')]);self.assertEqual(rows(path,'plain'),[(1,'fresh')])
    def test_many_rows_long_rows_and_batches_match_sqlite(self):
        # The same changes through this package and through SQLite give the same tables.
        ours,out=self.write('-','many.db',[line('create','CREATE TABLE t(id INTEGER PRIMARY KEY,body TEXT,n INTEGER)'),line('many','t','3000','40'),line('many','t','40','9000'),line('many','t','3','70000'),
            line('batch','t'),line('-','2'),line('-','1500'),line('=','1',v(None),v('first'),v(-1)),line('=','100000',v(100000),v('far'),v(1)),line('+',v(50000),v('middle'),v(2)),line('+',v(None),v('auto'),v(3)),line('-','3043'),'end',
            line('many','t','500','10')])
        self.assertEqual(out,['ok 0','ok 3000','ok 3040','ok 3043','ok 100001','ok 100501']);self.assertEqual(healthy(ours),['ok'])
        theirs=self.dir/'many-ref.db';c=sqlite3.connect(theirs);c.execute('CREATE TABLE t(id INTEGER PRIMARY KEY,body TEXT,n INTEGER)')
        def pad(i,size):
            name='row-%d'%i;return name+''.join(chr(97+(i+k)%26) for k in range(len(name),size))
        for count,size in ((3000,40),(40,9000),(3,70000)):c.executemany('insert into t(body,n) values(?,?)',[(pad(i,size),i) for i in range(count)])
        c.execute('delete from t where id in (2,1500,3043)');c.execute("insert or replace into t values(1,'first',-1)");c.execute("insert into t values(100000,'far',1)");c.execute("insert into t values(50000,'middle',2)")
        c.execute("insert into t(body,n) values('auto',3)");c.executemany('insert into t(body,n) values(?,?)',[(pad(i,10),i) for i in range(500)]);c.commit();c.close()
        self.assertEqual(rows(ours,'t'),rows(theirs,'t'))
        # The package's own reader agrees, and finds rows through the new tree.
        found=run(self.dump,str(ours),'1','3040','100000','100501','2',timeout=300).decode().splitlines()[-5:]
        self.assertEqual(found,['1 3 3 5 -1','3040 3 3 9000 39','100000 3 3 3 1','100501 3 3 10 499','none'])
    def test_changes_a_database_sqlite_made(self):
        for page in (512,4096,65536):
            with self.subTest(page=page):
                source=self.dir/f'made-{page}.db'
                if source.exists():source.unlink()
                c=sqlite3.connect(source);c.execute(f'pragma page_size={page}');c.execute('pragma user_version=7');c.execute('pragma application_id=1234')
                c.execute('create table a(id integer primary key, body text)');c.execute('create table b(x,y)');c.execute('create view both as select * from a');c.execute("create table c(k integer primary key autoincrement, v)")
                c.executemany('insert into a(body) values(?)',[('a%d'%i*(1+i%50),) for i in range(2000)]);c.executemany('insert into b values(?,?)',[(i,None) for i in range(300)]);c.execute("insert into c(v) values('seq')");c.execute('delete from a where id%7=0');c.commit();c.close()
                before={t:rows(source,t) for t in 'abc'}
                path,out=self.write(source,f'changed-{page}.db',[line('insert','a',v(None),v('new')),line('delete','a','1'),line('put','b','150',v('put'),v(1.5)),line('create','CREATE TABLE d(z)'),line('insert','d',v(b'\x01\x02'))])
                self.assertEqual(out,['ok 2001','ok 0','ok 150','ok 0','ok 1']);self.assertEqual(healthy(path),['ok'])
                self.assertEqual(rows(path,'a'),before['a'][1:]+[(2001,2001,'new')]);self.assertEqual(rows(path,'b'),[r if r[0]!=150 else (150,'put',1.5) for r in before['b']])
                self.assertEqual(rows(path,'c'),before['c']);self.assertEqual(rows(path,'d'),[(1,b'\x01\x02')])
                c=sqlite3.connect(path);self.assertEqual(c.execute('pragma user_version').fetchone()[0],7);self.assertEqual(c.execute('pragma application_id').fetchone()[0],1234);self.assertEqual(c.execute('pragma page_size').fetchone()[0],page)
                self.assertEqual(c.execute('select count(*) from both').fetchone()[0],len(before['a']));c.execute("insert into c(v) values('next')");c.commit();self.assertEqual(c.execute('select max(k) from c').fetchone()[0],2);c.close()
    def test_wal_mode_is_refused(self):
        source=self.dir/'wal.db';c=sqlite3.connect(source);c.execute('pragma journal_mode=wal');c.execute('create table t(a)');c.commit();c.close()
        _,out=self.write(source,'wal-out.db',[line('insert','t',v(1))]);self.assertEqual(out,['error a database in WAL mode cannot be written'])
    def test_a_schema_too_large_for_one_page(self):
        script=[line('create','CREATE TABLE table_%03d(id INTEGER PRIMARY KEY, %s)'%(i,', '.join('column_%d TEXT'%k for k in range(12)))) for i in range(120)]+[line('insert','table_119',v(None),*[v('c%d'%k) for k in range(12)])]
        path,out=self.write('-','schema.db',script);self.assertEqual(out,['ok 0']*120+['ok 1']);self.assertEqual(healthy(path),['ok'])
        c=sqlite3.connect(path);self.assertEqual(c.execute("select count(*) from sqlite_schema where type='table'").fetchone()[0],120);self.assertEqual(c.execute('select column_11 from table_119').fetchall(),[('c11',)]);c.close()

if __name__=='__main__':unittest.main()
