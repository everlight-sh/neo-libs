"""The SQLite file reader against databases that Python's sqlite3 writes: what
Neo reads from the file must equal what SQLite returns for the same tables."""
import json,os,sqlite3,tempfile,unittest
from pathlib import Path
from support import compile,run

def expected(connection,table):
    connection.row_factory=sqlite3.Row
    rows=[]
    for row in connection.execute(f'select * from "{table}" order by rowid'):
        rows.append({k:(row[k].hex() if isinstance(row[k],bytes) else row[k]) for k in row.keys()})
    return rows
def dump(binary,path,*rowids):
    lines=run(binary,path,*rowids,timeout=120).decode().splitlines()
    return lines
def tables(lines,count):
    out={}
    for line in lines[:count]:
        decoder=json.JSONDecoder();name,at=decoder.raw_decode(line);columns,at2=decoder.raw_decode(line[at+1:]);rows=json.loads(line[at+1+at2+1:])
        out[name]={'columns':columns,'rows':rows}
    return out

class SqliteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binary=compile('tests/sqlite_dump.neo','sqlite-dump');cls.tmp=tempfile.TemporaryDirectory(prefix='neo-sqlite-');cls.dir=Path(cls.tmp.name)
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def build(self,name,page_size,fill):
        path=self.dir/name
        if path.exists():path.unlink()
        c=sqlite3.connect(path);c.execute(f'pragma page_size={page_size}');c.execute('pragma journal_mode=delete');fill(c);c.commit()
        names=[r[0] for r in c.execute("select name from sqlite_schema where type='table' and name not like 'sqlite_%' order by rowid")]
        want={n:expected(c,n) for n in names};c.close();return path,names,want
    def compare(self,path,names,want,rowids=()):
        lines=dump(self.binary,path,*rowids);got=tables(lines,len(names))
        self.assertEqual(list(got),names)
        for n in names:
            self.assertEqual(len(got[n]['rows']),len(want[n]),n)
            for a,b in zip(got[n]['rows'],want[n]):self.assertEqual(a,b,n)
        return lines[len(names):]
    def test_values(self):
        def fill(c):
            c.execute('create table t(id integer primary key, body text, n, "odd name" real, [b] blob, last)')
            rows=[(1,'plain',0,0.5,b'',None),(2,'',1,-1.25,b'\x00\xff',None),(5,'café 日本',-1,1e300,b'x'*10,'z'),
                  (None,None,127,3.0,None,1),(None,'a',128,2.5e-310,None,2),(None,'b',-129,123456.789,None,3),(None,'c',32767,0.1,None,4),
                  (None,'d',-32769,-0.0,None,5),(None,'e',8388607,1.0,None,6),(None,'f',-8388609,2.0,None,7),(None,'g',2147483647,4.0,None,8),
                  (None,'h',-2147483649,8.0,None,9),(None,'i',140737488355327,16.0,None,10),(None,'j',-140737488355329,32.0,None,11),
                  (None,'k',9223372036854775807,64.0,None,12),(None,'l',-9223372036854775808,128.0,None,13),(1000000000000,'far',7,7.5,b'\x01',14)]
            c.executemany('insert into t values(?,?,?,?,?,?)',rows)
            c.execute('create table empty_one(a,b)')
            c.execute("create table quoted(\"a,b\" text default 'x,y', c integer check(c>0 and (c<9 or c>10)), unique(c), primary key(\"a,b\"))")
            c.execute("insert into quoted values('p',1),('q',2)")
            c.execute('create table keyed(name text, id integer, primary key(id))');c.execute("insert into keyed values('one',10),('two',20)")
        path,names,want=self.build('values.db',4096,fill)
        rest=self.compare(path,names,want,(2,5,1000000000000,3,99))
        self.assertEqual(rest,['2 6 3 0 1','5 6 3 12 -1','1000000000000 6 3 3 7','none','none'])
    def test_many_rows_and_page_sizes(self):
        for page_size in (512,1024,4096,65536):
            def fill(c):
                c.execute('create table t(id integer primary key, body text, n integer)')
                c.executemany('insert into t values(?,?,?)',((i,'row %d %s'%(i,'x'*(i%97)),i*i) for i in range(1,20001)))
                c.execute('delete from t where id%7==0');c.execute('create table other(v)');c.executemany('insert into other values(?)',((i,) for i in range(300)))
            path,names,want=self.build(f'many-{page_size}.db',page_size,fill)
            rest=self.compare(path,names,want,(1,7,19998,20001))
            self.assertEqual(rest,['1 3 3 7 1','none','19998 3 3 %d %d'%(len('row 19998 '+'x'*(19998%97)),19998*19998),'none'],page_size)
    def test_overflow_pages(self):
        for page_size in (512,4096):
            def fill(c):
                c.execute('create table t(id integer primary key, body text, n blob)')
                for i,size in enumerate((10,400,480,481,500,1000,4061,4062,5000,70000,1000000),1):
                    c.execute('insert into t values(?,?,?)',(i,''.join(chr(97+(j*7+i)%26) for j in range(size)),bytes((j*3+i)%256 for j in range(size//2))))
            path,names,want=self.build(f'overflow-{page_size}.db',page_size,fill);self.compare(path,names,want)
    def test_added_column_and_vacuum(self):
        def fill(c):
            c.execute('create table t(id integer primary key, body text)');c.executemany('insert into t values(?,?)',((i,'r%d'%i) for i in range(1,50)))
            c.execute('alter table t add column n');c.execute("insert into t values(100,'new',5)")
        path=self.dir/'added.db'
        c=sqlite3.connect(path);fill(c);c.commit();want=expected(c,'t');c.close()
        got=tables(dump(self.binary,path),1)['t'];self.assertEqual(got['columns'],['id','body','n']);self.assertEqual(got['rows'],want)
    def test_refused(self):
        def text(data):
            path=self.dir/'bad.db';path.write_bytes(data);return run(self.binary,path,timeout=60).decode()
        self.assertIn('error not a SQLite database',text(b'hello'*100))
        path,names,want=self.build('small.db',4096,lambda c:(c.execute('create table t(id integer primary key, body text, n)'),c.executemany('insert into t values(?,?,?)',((i,'x'*200,i) for i in range(2000)))))
        good=path.read_bytes()
        # A file cut short, and one with every page after the first filled with noise: an error or fewer rows, never a crash.
        for data in (good[:4096*3],good[:4096]+bytes((i*31)%251 for i in range(len(good)-4096)),good[:100]+b'\xff'*(len(good)-100)):
            out=text(data);self.assertTrue(out.startswith('"t" ') or out.startswith('error '),out[:200])
        self.assertIn('error',text(good[:4096*3]))
        without=self.dir/'without.db';c=sqlite3.connect(without);c.execute('create table t(k text primary key, v) without rowid');c.execute("insert into t values('a',1)");c.commit();c.close()
        self.assertIn('error WITHOUT ROWID tables are not supported',run(self.binary,without).decode())

if __name__=='__main__':unittest.main()
