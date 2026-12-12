"""Rebuild the checked-in Neo translation in a temporary directory."""

import argparse
import concurrent.futures as cf
import hashlib
import os
import re
import shutil
import subprocess as sp
import sys
import tarfile
import tempfile
from pathlib import Path

here = Path(__file__).resolve().parent
arg = argparse.ArgumentParser()
arg.add_argument("archive", type=Path)
arg.add_argument("--write", action="store_true", help="replace generated Neo source")
args = arg.parse_args()
archive = args.archive.resolve()
if (
    hashlib.sha256(archive.read_bytes()).hexdigest()
    != "65c1d2f78b9f2fb20082c38cbe47c951ad5839345876e46941612ee87f9a7ce1"
):
    raise SystemExit("Expected the original opus-1.5.2.tar.gz release")
llvm = Path(os.environ.get("LLVM_BIN", "/opt/homebrew/opt/llvm@21/bin"))
linker = os.environ.get("WASM_LD", "/opt/homebrew/opt/lld@21/bin/wasm-ld")
with tempfile.TemporaryDirectory() as work:
    os.chdir(work)
    with tarfile.open(archive) as source:
        source.extractall(filter="data")
    Path("shim.h").write_text("typedef __WCHAR_TYPE__ wchar_t;\n")
    shutil.copyfile(here / "helpers.neo", "helpers.neo")

    root = Path("opus-1.5.2")
    files = []
    for f in ["opus", "celt", "silk"]:
        src = (root / (f + "_sources.mk")).read_text().replace("\\\n", " ")
        for group in [f.upper() + "_SOURCES"] + (
            ["SILK_SOURCES_FIXED"] if f == "silk" else []
        ):
            files.extend(
                re.search("^" + group + r"\s*=(.+)$", src, re.MULTILINE)[1].split()
            )
    files = [
        f
        for f in files
        if not any(w in f for w in ["multistream", "projection", "mapping_matrix"])
    ]
    # Preserve the individual source notices alongside the aggregate COPYING.
    notices = {}
    sources = set(files)
    for folder in ("include", "src", "celt", "silk", "silk/fixed"):
        sources.update(
            str(path.relative_to(root)) for path in (root / folder).glob("*.h")
        )
    for source_name in sorted(sources):
        text = (root / source_name).read_text(encoding="utf-8", errors="strict")
        for comment in re.findall(r"/\*(.*?)\*/", text, flags=re.DOTALL):
            if "copyright" not in comment.lower():
                continue
            notice = "\n".join(
                line.rstrip() for line in comment.strip(" *\n\t").splitlines()
            )
            notices.setdefault(notice, []).append(source_name)
    notice_text = "Source notices from Opus 1.5.2. See also COPYING.\n"
    for notice, names in notices.items():
        notice_text += "\n" + "\n".join(names) + "\n\n" + notice + "\n"
    notice_path = here.parents[1] / "opus/NOTICE"
    if args.write:
        notice_path.write_text(notice_text)
    if not notice_path.exists() or notice_path.read_text() != notice_text:
        raise SystemExit("Source notices differ")
    if (root / "COPYING").read_bytes() != (notice_path.parent / "COPYING").read_bytes():
        raise SystemExit("COPYING differs")
    inc = (
        os.environ.get(
            "ZIG_INCLUDE", "/opt/homebrew/opt/zig/lib/zig/libc/include"
        ).rstrip("/")
        + "/"
    )

    def cc(f):
        o = f.replace("/", "_") + ".o"
        if not os.path.exists(o):
            sp.run(
                [
                    llvm / "clang",
                    "--target=wasm32-wasi",
                    "-include",
                    "../shim.h",
                    "-Oz",
                    "-fwrapv",
                    "-ffunction-sections",
                    "-fdata-sections",
                    "-mbulk-memory",
                    "-I" + inc + "wasm-wasi-musl",
                    "-I" + inc + "generic-musl",
                    "-DOPUS_BUILD",
                    "-DOPUS_DISABLE_INTRINSICS",
                    "-DFIXED_POINT",
                    "-DDISABLE_FLOAT_API",
                    "-DVAR_ARRAYS",
                    "-DHAVE_LRINT",
                    "-Iinclude",
                    "-Icelt",
                    "-Isilk",
                    "-Isilk/fixed",
                    "-c",
                    f,
                    "-o",
                    "../" + o,
                ],
                cwd=root,
                check=True,
            )
        return o

    with cf.ThreadPoolExecutor(4) as ex:
        objects = list(ex.map(cc, files))
    sp.run(
        [
            linker,
            "--no-entry",
            "-z",
            "stack-size=393216",
            "-o",
            "port.wasm",
            *[
                "--export=" + fn
                for fn in [
                    "opus_encoder_init",
                    "opus_decoder_init",
                    "opus_encode",
                    "opus_decode",
                    "opus_encoder_get_size",
                    "opus_decoder_get_size",
                    "opus_encoder_ctl",
                    "opus_decoder_ctl",
                ]
            ],
            *objects,
        ],
        check=True,
    )
    with Path("d").open("wb") as disassembly:
        sp.run(
            [llvm / "llvm-objdump", "-d", "--no-show-raw-insn", "port.wasm"],
            stdout=disassembly,
            check=True,
        )
    sp.run([sys.executable, here / "gen.py"], check=True)
    result = (
        "; Generated fixed-point Neo source. See ../README.md and ../COPYING for provenance and license.\n"
        + Path("out.neo").read_text()
        + (here / "api.neo").read_text()
    )
    dest = here.parents[1] / "opus/src/lib.neo"
    if args.write:
        dest.write_text(result)
    if dest.read_bytes() != result.encode():
        raise SystemExit("Generated source differs")
    print("Verified", hashlib.sha256(result.encode()).hexdigest())
    os.chdir(here)
