# storage

Files that an application keeps: uploads, pictures, exports. They are in a
folder on your computer and in an S3-compatible service in production, with the
same calls. It is an extension of [Neo](https://github.com/everlight-sh/neo)
0.3.0 or newer: a library and the command `neo storage`.

```sh
neo add storage           # in a project
neo storage check         # which storage is set up, and does it work?
```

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

`storage_problem(files)` says why the settings cannot work, or is empty; check
it when the application starts. `storage_s3` and `storage_folder` take the
settings as arguments.

## Uploads in a web application

This adds a page with an upload form to the application that `neo init --web`
makes. Each user sees their own files.

```sh
neo init --web notes
cd notes
neo add storage
```

Then add these files. `app/files.neo`:

```neo
import "store.neo"
import "pkg:storage"
import "pkg:storage/web"

; Uploads are kept in data/files, or in the service that the S3_ variables
; name. A file may have 5 MiB.
effect fn app_files() -> Storage
  = storage_with_limit(storage_open(app_file("files"),web_secret(app_file("storage.key"))),5242880)
; A user's files are in a folder of their own. storage_id makes its name, as a
; user could be called "../ada".
fn files_of(user:Arr u8 _,file:Arr u8 _) -> Arr u8 _ = concat(storage_id(user),"/",file)
```

`app/uploads/page.toml`:

```toml
loader = "uploads_page"
guard = "uploads_guard"
```

`app/uploads/page.neo`:

```neo
import "../files.neo"

type Upload = { name:Arr u8 _, size:i64, open:WebURL, share:WebURL }
type UploadsPage = { title:Arr u8 _, csrf:Arr u8 _, problem:Arr u8 _, files:Arr Upload _ }

effect fn uploads_guard(request:WebRequest) -> WebResponse
  = if app_session(request).authenticated then web_continue() else web_redirect("/login",303)

fn uploads_problem(problem:Arr u8 _) -> Arr u8 _
  = if str_equal(problem,"large") then "That file is larger than 5 MiB."
    else if str_equal(problem,"file") then "Choose a file first."
    else if str_equal(problem,"later") then "The file could not be saved. Try again later." else ""
fn upload(name:Arr u8 _,size:i64) -> Upload
  = let query=concat("?name=",url_encode(name,false)) in
    ; Without the time that uploads_save puts in front.
    Upload { name=str_slice(name,str_find(name,"/").value+1,len(name)),size=size,
      open=web_url(concat("/uploads/open",query)),share=web_url(concat("/uploads/share",query)) }
; The first hundred files; storage_list gives the others too.
effect fn uploads_page(request:WebRequest) -> UploadsPage
  = let session=app_session(request) in let folder=files_of(session.subject,"") in
    let files=storage_list(app_files(),folder,"",100).files in
    UploadsPage { title="Files",csrf=session.csrf,problem=uploads_problem(web_query_get(request.query,"problem").value),
      files=arr(i in 0..len(files)) upload(str_slice(files[i].name,len(folder),len(files[i].name)),files[i].size) }
```

`app/uploads/page.view`:

```html
@props(title:text, csrf:text, problem:text, files:Upload[])
@type Upload(name:text, size:int, open:url, share:url)
<h1>{{ title }}</h1>
<form method="post" action="/uploads/save" enctype="multipart/form-data">
  <input type="hidden" name="_csrf" value="{{ csrf }}">
  <input type="file" name="file" required aria-label="File">
  <button>Upload</button>
</form>
{% if problem %}<p role="alert">{{ problem }}</p>{% endif %}
<ul>
  {% for file in files %}
  <li><a href="{{ file.open }}">{{ file.name }}</a> {{ file.size }} bytes, <a href="{{ file.share }}">share</a></li>
  {% endfor %}
</ul>
```

`app/uploads/save/route.toml`:

```toml
handler = "uploads_save"
methods = ["POST"]
```

`app/uploads/save/route.neo`:

```neo
import "../../files.neo"
import "std:multipart"
import "std:sha256"

effect fn uploads_save(request:WebRequest) -> WebResponse
  = let session=app_session(request) in
    if !session.authenticated then web_redirect("/login",303) else
    ; web_csrf reads plain forms. In a form with files the token is a part too.
    if !web_same_origin(request,app_origin(request)) || !crypto_equal(session.csrf,web_upload(request,"_csrf").body) then web_reply(403,"This form has expired. Reload the page.","text/plain") else
    let file=web_upload(request,"file") in
    if !file.ok || len(file.filename)==0 then web_redirect("/uploads?problem=file",303) else
    ; The time in front, a folder, keeps two files of the same name apart.
    let name=files_of(session.subject,concat(int_text(request.stamp),"/",storage_part(file.filename))) in
    let saved=storage_put(app_files(),name,file.body,storage_media(name)) in
    web_redirect(if saved.ok then "/uploads" else if saved.error.code==27 then "/uploads?problem=large" else "/uploads?problem=later",303)
```

`app/uploads/open/route.toml`:

```toml
handler = "uploads_open"
methods = ["GET"]
```

`app/uploads/open/route.neo`:

```neo
import "../../files.neo"

; Sends one of the user's own files.
effect fn uploads_open(request:WebRequest) -> WebResponse
  = let session=app_session(request) in if !session.authenticated then web_redirect("/login",303) else
    storage_reply(app_files(),files_of(session.subject,web_query_get(request.query,"name").value))
```

`app/uploads/share/route.toml`:

```toml
handler = "uploads_share"
methods = ["GET"]
```

`app/uploads/share/route.neo`:

```neo
import "../../files.neo"

; An address that reads the file for a day, without signing in.
effect fn uploads_share(request:WebRequest) -> WebResponse
  = let session=app_session(request) in if !session.authenticated then web_redirect("/login",303) else
    let link=storage_link(app_files(),"GET",files_of(session.subject,web_query_get(request.query,"name").value),86400,request.stamp) in
    if len(link)==0 then web_reply(404,"Not found","text/plain") else
    web_reply(200,if str_starts(link,"/") then concat(app_origin(request),link) else link,"text/plain")
```

`app/files/[...name]/route.toml`:

```toml
handler = "files_answer"
methods = ["GET"]
```

`app/files/[...name]/route.neo`:

```neo
import "../../files.neo"

; Answers shared addresses while files are in a folder. A service answers its
; own.
effect fn files_answer(request:WebRequest) -> WebResponse = storage_answer(app_files(),request)
```

`app/hooks.neo`, which now also stops a server whose storage cannot work:

```neo
import "files.neo"

effect fn app_start() -> IntResult
  = let folder=fs_mkdir(app_folder()) in let problem=storage_problem(app_files()) in
    if len(app_key())==0 then int_error(5,"data/session.key cannot be read or made",0) else
    if len(problem)>0 then (let told=print_error(concat(problem,"\n")) in int_error(22,problem,0)) else db_share(app_db())
```

Run `neo dev`, sign in at http://127.0.0.1:8094 and open `/uploads`. Set the
`S3_` variables to keep the files in a service instead; nothing else changes.

`web_upload` holds the request in memory, and a server refuses more than about
16 MiB with status 413 before the application sees it. For larger files give
the browser a `PUT` link to the service.

## Calls

| Call | What it does |
|---|---|
| `storage_put(files,name,bytes,type)` | saves a file, replacing one of that name as a whole |
| `storage_get(files,name)` | its bytes; error 2 when there is none |
| `storage_info(files,name)` | its `size`, `modified` time and `media` type, in `.file`; error 2 when there is none |
| `storage_list(files,prefix,after,count)` | up to 1,000 files whose names start with `prefix`; pass `.more` as `after` for the next ones |
| `storage_delete(files,name)` | removes it; not an error when there is none |
| `storage_link(files,method,name,seconds,now)` | an address to read (`GET`) or upload (`PUT`) it without keys |
| `storage_link_valid(...)` | whether a link to a folder may be answered |
| `storage_with_limit(files,bytes)` | the largest file, 64 MiB unless changed, up to 1 GiB |
| `storage_part(filename)` | a safe part of a name from the name of an upload |
| `storage_id(text)` | a safe part of a name for any text, such as a user |
| `storage_media(name)` | the type that an extension stands for |
| `storage_file_read(path,limit)` | a file of this computer, also above the 16 MiB of `fs_read` |

With `import "pkg:storage/web"`:

| Call | What it does |
|---|---|
| `storage_reply(files,name)` | a response with the file, or 404 |
| `storage_answer(files,request)` | the answer to a folder's link at `/files/`; a `PUT` link needs a route that accepts `PUT` |

A failed call has an `error` with a `message` and a `code`: 2 no such file, 13
access refused, 22 invalid name or type, 27 larger than the limit; others come
from the network, the service or the disk.

Uploaded files are not to be trusted: a page or an SVG drawing among them could
act as your application in the browser of whoever opens it. `storage_reply` lets
the browser open only pictures, PDF, plain text, sound and video, and downloads
everything else.

## Names

Names are 1 to 1024 bytes in parts between `/`. Empty parts, `.`, `..`,
backslashes and control characters are refused, so a name from a user cannot
leave the folder. A user can still name another user's file: put an identifier
of your own in front, as above.

A folder differs from a service in three ways. A file and a folder cannot have
the same name, so `a` and `a/b` cannot both exist. A part of a name has at most
218 bytes on most disks. On a Mac, `A.txt` and `a.txt` are usually one file. A
folder does not keep the type of a file; `storage_info` tells it from the name.

A list leaves out names that would be refused, such as the `photos/` that some
tools make for a folder, and symbolic links.

## Links

A link to a service goes straight to it, so large files do not pass through the
application. A link to a folder is `/files/NAME?expires=..&signature=..`; the
application answers it with `storage_answer`. `key` signs those links: at least
32 random bytes, or empty for no links; `web_secret` makes one. Links last at
most seven days and cannot be withdrawn before, except by deleting the file or
changing the key.

## The command

```text
neo storage check                  say which storage is set up; write, read and delete a file
neo storage put FILE NAME          save a file of this computer under a name
neo storage get NAME FILE          fetch it
neo storage list [PREFIX]          sizes, times and names
neo storage delete NAME            remove a file
neo storage link NAME [SECONDS]    an address that reads it without keys (10 minutes)
```

It uses the same variables, and without them the folder `data/files` of the
current directory with the key in `data/storage.key`; `--folder DIR` and
`--key-file FILE` name others. It ends with status 1 when something failed and
2 when it was called wrongly, and never prints a key. A link is as good as a key
for its file while it lasts.

## Details and limits

In a folder a file is written beside its place, synced and renamed, so readers
see the old file or the new one, never a part. Only the user that runs the
application can read it.

Requests to a service use AWS Signature Version 4 with the bucket in the path.
They are tried three times when the service or the network fails, and never
follow redirects. Endpoints must use https, except on this computer.

Not covered: uploads in parts, streaming (files are held in memory), parts of a
file (`Range`, which browsers use to jump in a video), temporary AWS credentials
with a session token, and addresses with the bucket in the host name.

`tests/test_storage.py` in neo-libs uses a small service that checks signatures
with its own code, which Bun's S3 client passes too. `tests/storage_example.py`
builds and tries the application above. `tests/storage_service.py` runs against a
real service named by the same variables; it passes with Garage 1.0.1, and
version 0.1.0 passed with SeaweedFS. Amazon S3 and Cloudflare R2 themselves have not been tried.
