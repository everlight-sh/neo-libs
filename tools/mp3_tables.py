"""Reproduce the constant data at the end of audio/src/mp3.neo.

Pass minimp3.h from https://github.com/lieff/minimp3 at the revision
below. No external sources or generation steps are needed at build time.
"""
import hashlib
from pathlib import Path
import re
import sys

REVISION = "4d4fc5c9cf7446eab24f14dde6e322891dc82135"
raw = Path(sys.argv[1]).read_bytes()
if hashlib.sha256(raw).hexdigest() != "329779f0a72c8b2169e020ddbf358567543b20c96b0d7e5a84862dc86708d203":
    raise ValueError(f"expected minimp3.h at {REVISION}")
source = raw.decode()


def table(name):
    return source.split(" " + name + "[", 1)[1].split("=", 1)[1].split("};", 1)[0]


def numbers(text):
    return list(map(int, re.findall(r"-?\d+", text)))


def emit(name, data):
    print("private fn l3_" + name + "()->Arr u8 _")
    lines = ['"' + "".join("\\x%02x" % n for n in data[i:i+32]) + '"'
             for i in range(0, len(data), 32)]
    print("  = " + (lines[0] if len(lines) == 1 else "concat(" + ",\n    ".join(lines) + ")"))


def words(values):
    return [b for a in values for b in [(a >> 8) & 255, a & 255]]


def reverse_book(book, dim):
    # A non-leaf selects another lookup of 1..5 bits. The unused low
    # bits of a leaf prefix are lookahead into the following symbol.
    pairs = {}

    def walk(offset, width, prefix=0, bits=0):
        for i in range(1 << width):
            leaf = tree[roots[book] + offset + i]
            if leaf < 0:
                walk(-(leaf >> 3), leaf & 7, (prefix << width) | i, bits + width)
            else:
                used = leaf >> 8
                key = (leaf & 15, (leaf >> 4) & 15)
                value = (bits + used, (prefix << used) | (i >> (width - used)))
                assert pairs.setdefault(key, value) == value

    walk(0, 5)
    assert len(pairs) == dim**2
    for x in range(dim):
        for y in range(dim):
            width, code = pairs[(x, y)]
            assert code < 65536
            yield from [width, code >> 8, code & 255]


tree = numbers(table("tabs"))
roots = numbers(table("tabindex"))
emit("tree", words(tree))
emit("roots", words(roots))
emit("lins", numbers(table("g_linbits")))
for name in ["tab32", "tab33", "g_scfc_decode", "g_scf_partitions", "g_mod", "g_preamp"]:
    emit(name, numbers(table(name)))
for name in ["long", "mixed", "short"]:
    data = []
    for row in re.findall(r"{([^{}]+)}", table("g_scf_" + name)):
        widths = numbers(row)
        assert sum(widths) == 576
        data.extend(widths + [0] * (40 - len(widths)))
    assert len(data) == 320
    emit(name, data)
books = [(1, 2), (5, 4), (7, 6), (10, 8), (13, 16), (16, 16), (24, 16)]
emit("codes", [v for book, dim in books for v in reverse_book(book, dim)])
