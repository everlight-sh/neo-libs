from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from support import compile, run

class Transactions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binary = compile('tests/sqlite_transactions.neo', 'sqlite-transactions')

    def test_writer_serialization_abort_and_sidecars(self):
        with tempfile.TemporaryDirectory() as root:
            db = Path(root) / 'data.db'
            invoke = lambda mode: run(self.binary, db, mode)
            self.assertEqual(invoke('init'), b'ok')
            values = list(map(str,range(12)))
            with ThreadPoolExecutor(4) as threads:
                self.assertEqual(list(threads.map(invoke, values)), [b'ok']*len(values))
            saved = db.read_bytes()
            self.assertEqual(invoke('abort'), b'aborted')
            for suffix in ['-wal','-shm','-journal']:
                sidecar = Path(str(db)+suffix)
                sidecar.touch()
                self.assertEqual(invoke('unexpected'), b'aborted')
                sidecar.unlink()
            self.assertEqual(db.read_bytes(),saved)
            sql = sqlite3.connect(db)
            try:
                self.assertEqual(sql.execute('pragma integrity_check').fetchone(),('ok',))
                self.assertCountEqual([row[0] for row in sql.execute('select value from stuff')],values)
            finally:
                sql.close()

    def test_last_valid_wal_commit(self):
        with tempfile.TemporaryDirectory() as root:
            db = Path(root) / 'data.db'
            sql = sqlite3.connect(db)
            try:
                sql.execute('pragma journal_mode=wal')
                sql.execute('pragma wal_autocheckpoint=0')
                sql.execute('create table stuff(value text)')
                for value in ('one','two'):
                    sql.execute('insert into stuff values(?)',(value,))
                    sql.commit()
                copy = Path(root) / 'snapshot.db'
                copy.write_bytes(db.read_bytes())
                wal = Path(str(copy)+'-wal')
                data = Path(str(db)+'-wal').read_bytes()
                def read(log):
                    wal.write_bytes(log)
                    return run(self.binary,copy,'wal')
                self.assertEqual(json.loads(read(data)),[{'value':'one'},{'value':'two'}])
                for tail in (data[:-1], data[:-1]+bytes([data[-1]^1])):
                    self.assertEqual(json.loads(read(tail)),[{'value':'one'}])
                self.assertEqual(read(data[:24]+b'bad!'+data[28:]),b'invalid')
            finally:
                sql.close()
