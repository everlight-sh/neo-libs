# SQLite file source package

`import "pkg:sqlite"` after adding a locked path dependency, or import
`src/lib.neo` directly. It reads and writes SQLite database files in Neo: the
file format, not the SQL language, and without the SQLite library.

```neo
let db=sqlite_open(fs_read("app.db").value) in
let users=sqlite_table(db,"users") in
let row=sqlite_next(db,sqlite_rows(db,users)) in ... sqlite_text(row,1)
```

`sqlite_open(bytes)` takes the bytes of a database file. `sqlite_tables(db)`
lists the tables and `sqlite_table(db,name)` finds one, with its column names
read from its `CREATE TABLE` text. `sqlite_rows` starts before the first row
and `sqlite_next` moves to the next one, in rowid order, until `done`;
`sqlite_find(db,table,rowid)` goes to a rowid through the table's tree. A row
is read with `sqlite_rowid`, `sqlite_columns`, `sqlite_kind(row,column)`
(0 null, 1 integer, 2 float, 3 text, 4 blob), `sqlite_int`, `sqlite_float`
and `sqlite_text` (the bytes of a text or blob). `sqlite_json(db,table,limit)`
gives a table as a JSON array of objects, with blobs as hex.

Read: every page size (512 to 65536), tables of any depth, values that
continue on overflow pages, all integer widths, floats, and an
`INTEGER PRIMARY KEY` column, whose value is the rowid. A row written before
`ALTER TABLE ADD COLUMN` has fewer values than the table has columns; the
missing ones read as null (the column's `DEFAULT` is not applied).

## Writing

```neo
let made=sqlite_create_table(sqlite_new(),"CREATE TABLE calls(id INTEGER PRIMARY KEY,who TEXT,seconds INTEGER)") in
let added=sqlite_insert(made.db,"calls",values) in
... fs_write("app.db",sqlite_bytes(added.db))
```

Each write returns `ok`, an `error`, the new database value `db` and the
`rowid` it wrote; `sqlite_bytes(db)` is the file to save. `sqlite_new()` is
an empty database. `sqlite_create_table(db,sql)` adds a table from its
`CREATE TABLE` text and `sqlite_drop_table(db,name)` removes one.
`sqlite_insert(db,table,values)` adds a row: its rowid is the
`INTEGER PRIMARY KEY` value when one is given (it must be free), else one
more than the largest. `sqlite_put(db,table,rowid,values)` writes the row at
a rowid whether or not it exists, and `sqlite_delete(db,table,rowid)` removes
one. Values are `sqlite_null()`, `sqlite_integer`, `sqlite_real`,
`sqlite_string` and `sqlite_blob`, one for each column.

Several changes to one table go together: `sqlite_batch(db,table)`, then
`sqlite_batch_insert`, `sqlite_batch_put` and `sqlite_batch_delete`, then
`sqlite_apply(db,batch)`. Use this for more than a few rows, because every
write lays the whole file out again, compactly. The cost of a write is the
size of the database, not of the change. That suits settings, state and logs
of a few megabytes written in batches; for a busy or large database use a
server (the `postgres` package). For cooperating Neo writers use `sqlite_transaction`.
It takes the companion lock, checks for sidecars and commits via fsync and
atomic replacement. Never mix this with active native SQLite writers.

Not written: a database that has an index (`CREATE INDEX`, `UNIQUE`, or a
`PRIMARY KEY` that is not one `INTEGER` column), `WITHOUT ROWID` tables, WAL
mode, and files with reserved page bytes; each gives an error and leaves the
database as it was. Constraints, defaults and triggers are not applied: the
values given are the values stored. `AUTOINCREMENT` tables can be read and
copied, but their sequence table is not advanced.

Tested (`tests/test_sqlite_write.py`) with SQLite itself: files this package
writes pass `PRAGMA integrity_check`, hold the same rows as a database SQLite
changed the same way (3,500 rows, rows of 9,000 and 70,000 bytes, a mixed
batch), keep working when SQLite then inserts, indexes and vacuums them, and
databases SQLite made with 512, 4,096 and 65,536 byte pages keep their other
tables, views, user version and application id after a change here.

Not provided: SQL queries; indexes (rows are found by rowid or by
scanning); `WITHOUT ROWID` tables (an error); UTF-16 databases (an error);
live WAL or checkpointing, views and triggers. For a stable, matching database
and WAL capture use `sqlite_open_wal` to read through the last valid commit. The whole file is held in memory.

A file that is not a database, or whose pages do not fit together, gives
`ok` false with a message. Page numbers, cell pointers, overflow chains and
tree depth are checked, so a damaged file gives an error or fewer rows, not
a read outside the file.

Tested (`tests/test_sqlite.py`) against databases written by SQLite 3.46
through Python's `sqlite3`: what Neo reads must equal what SQLite returns,
for every value kind and integer width, 20,000 rows with deletions at four
page sizes, values from 10 bytes to 1 MB on overflow pages, a column added
later, and truncated or overwritten files.
