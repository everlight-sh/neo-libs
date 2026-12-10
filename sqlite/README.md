# SQLite file reader source package

`import "pkg:sqlite"` after adding a locked path dependency, or import
`src/lib.neo` directly. It reads SQLite database files in Neo: the file
format, not the SQL language, and without the SQLite library.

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

Not provided: writing; SQL queries; indexes (rows are found by rowid or by
scanning); `WITHOUT ROWID` tables (an error); UTF-16 databases (an error);
the `-wal` file of a database in WAL mode, so changes not yet checkpointed
are not seen; views and triggers. The whole file is held in memory.

A file that is not a database, or whose pages do not fit together, gives
`ok` false with a message. Page numbers, cell pointers, overflow chains and
tree depth are checked, so a damaged file gives an error or fewer rows, not
a read outside the file.

Tested (`tests/test_sqlite.py`) against databases written by SQLite 3.46
through Python's `sqlite3`: what Neo reads must equal what SQLite returns,
for every value kind and integer width, 20,000 rows with deletions at four
page sizes, values from 10 bytes to 1 MB on overflow pages, a column added
later, and truncated or overwritten files.
