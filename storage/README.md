# Files in S3 or in a folder

```neo
import "pkg:storage"

let files=storage_open("data/files",key) in
let saved=storage_put(files,"photos/cat.jpg",bytes,"image/jpeg") in
let photo=storage_get(files,"photos/cat.jpg") in
let link=storage_link(files,"GET","photos/cat.jpg",600,now) in ...
```

`storage_open` uses the service that the environment names, and otherwise the
folder, so an application runs on a laptop without an account anywhere:

| Variable | Meaning |
|---|---|
| `S3_BUCKET` | the bucket; without it files go to the folder |
| `S3_ENDPOINT` | the address, such as `https://s3.eu-west-3.amazonaws.com` |
| `S3_REGION` | the region; `auto` when unset, which Cloudflare R2 expects |
| `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | the keys |

`storage_problem(files)` says why the settings cannot work; check it when the
application starts. `storage_s3` and `storage_folder` take them as arguments.

| Call | What it does |
|---|---|
| `storage_put(files,name,bytes,type)` | saves a file, replacing one of that name |
| `storage_get(files,name)` | its bytes; error 2 when there is none |
| `storage_delete(files,name)` | removes it; not an error when there is none |
| `storage_link(files,method,name,seconds,now)` | an address to read (`GET`) or upload (`PUT`) it without keys |
| `storage_link_valid(...)` | whether a link to a folder may be answered |

Names are 1 to 1024 bytes in parts between `/`. Empty parts, `.`, `..`,
backslashes and control characters are refused, so a name from a user cannot
leave the folder. A user can still name another user's file: put an identifier
of your own in front.

A link to a service goes straight to it, so large files do not pass through the
application. A link to a folder is `/files/NAME?expires=..&signature=..`; the
application answers it after `storage_link_valid`. `key` signs those links:
at least 32 random bytes, or empty for no links. Links last at most seven days.

Requests use AWS Signature Version 4 with the bucket in the path, are tried
three times when the service or the network fails, and never follow redirects.
Endpoints must use https, except on this computer.

Not covered: listing a bucket, uploads in parts, streaming (files are held in
memory, 64 MiB at most unless `storage_with_limit` allows up to 1 GiB), and
addresses with the bucket in the host name.
The tests use a small service that checks signatures with its own code, and
Bun's S3 client. `tests/storage_service.py` runs against a real service named by
the same variables; it passes with Garage 1.0.1 and SeaweedFS. Amazon S3 and
Cloudflare R2 themselves have not been tried.
