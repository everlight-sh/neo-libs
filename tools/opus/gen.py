"""Lower the pinned integer-only build into Neo functions.

Read signatures and initial data, then split each function at branch boundaries.
Track operand stack heights and live locals so each straight-line block can
use Neo let bindings. A loop carries the block index across control transfers.
Only the pinned input is supported. Never run this script on untrusted input.
"""

import itertools
import re
from functools import cache
from pathlib import Path


class Bin:
    def __init__(self, b):
        self.b = b
        self.i = 0

    def take(self, n):
        self.i += n
        return self.b[self.i - n : self.i]

    def byte(self):
        return self.take(1)[0]

    def u(self):
        x = s = 0
        while True:
            c = self.byte()
            x |= (c & 127) << s
            s += 7
            if c < 128:
                return x

    def blob(self):
        return self.take(self.u())


b = Bin(Path("port.wasm").read_bytes())
b.take(8)
sec = {}
while b.i < len(b.b):
    n = b.byte()
    sec[n] = Bin(b.blob())
assert 2 not in sec
b = sec[1]
types = []
for i in range(b.u()):
    assert b.byte() == 96
    types.append((len(b.blob()), len(b.blob())))
b = sec[3]
sigs = [types[b.u()] for i in range(b.u())]
b = sec[6]
assert b.u() == 1 and b.take(3) == bytes([127, 1, 65])
sp = b.u()
b = sec[11]
data = []
for i in range(b.u()):
    assert b.u() == 0 and b.byte() == 65
    a = b.u()
    assert b.byte() == 11
    data.append((a, b.blob()))
fns = []
for line in Path("d").read_text().splitlines():
    h = re.match(r"^[0-9a-f]+ <(.*?)>:", line)
    if h and h[1] != "CODE":
        name = "ox_" + h[1]
        name += "_" + str(len(fns)) if any(n == name for n, _ in fns) else ""
        ins = []
        fns.append((name, ins))
    if re.match(r"^ +[0-9a-f]+:", line):
        parts = line.split("#")[0].strip().split(None, 2)
        op = parts[1]
        arg = parts[2] if len(parts) > 2 else ""
        ins.append((op, arg))
assert len(fns) == len(sigs)
assert sp == 417184 and max(a + len(v) for a, v in data) <= sp - 393216
print(len(sigs), sp, [(k, len(v)) for k, v in data])


def flow(i):
    nm, ins = fns[i]
    n, r = sigs[i]
    labels = [[len(ins), 0, r]]
    targets = {}
    height = 0
    h = {}
    dead = False
    for j, (op, arg) in enumerate(ins):
        h[j] = height
        if op in ["block", "loop"]:
            labels.append([j + 1 if op == "loop" else -1, height, int(bool(arg))])
        elif op == "end":
            label = labels.pop()
            if label[0] < 0:
                label[0] = j + 1
            if not dead:
                assert height == label[1] + label[2], (nm, j, op, height, label)
            height = label[1] + label[2]
            dead = False
        elif op in ["br", "br_if", "br_table", "return"]:
            if op in ("br_if", "br_table"):
                height -= 1
            targets[j] = (
                [labels[-1 - int(x)] for x in re.findall("[0-9]+", arg)]
                if op != "return"
                else [labels[0]]
            )
            dead = op != "br_if"
        elif op == "call":
            ar, rr = sigs[int(arg)]
            height += rr - ar
        elif op in ("local.set", "global.set", "drop"):
            height -= 1
        elif op.endswith((".get", ".const")):
            height += 1
        elif op == "local.tee" or any(
            k in op for k in [".load", ".extend", ".eqz", ".wrap", ".clz"]
        ):
            pass
        elif op.startswith("memory."):
            height -= 3
        elif "store" in op or "select" in op:
            height -= 2
        else:
            height -= 1
        assert height >= 0, (nm, j, op, arg)
    assert not labels
    h[len(ins)] = r
    positions = sorted(
        {
            0,
            len(ins),
            *(j + 1 for j in targets),
            *(t[0] for ts in targets.values() for t in ts),
        }
    )
    assert all(t[0] >= 0 for ts in targets.values() for t in ts)
    nv = 1 + max([n - 1] + [int(a) for op, a in ins if op.startswith("local.")])
    nr = nv + max(h.values()) + 1
    return n, r, nv, nr, h, targets, positions


flows = [flow(i) for i in range(len(fns))]


@cache
def frame_extent(i):
    # CELT band subdivision and decoder concealment can recurse. Reserve
    # room for 32 nested calls at each such site in the pinned source.
    calls = {int(arg) for op, arg in fns[i][1] if op == "call"}
    depth = 1
    if i in calls:
        assert fns[i][0] in {
            "ox_quant_partition",
            "ox_opus_decode_native",
            "ox_opus_decode_frame",
        }
        calls.remove(i)
        depth = 32
    return depth * flows[i][3] * 8 + max(map(frame_extent, calls), default=0)


assert max(map(frame_extent, range(len(fns)))) <= 786432 - 655360
print(
    "frames",
    max(f[3] for f in flows),
    "blocks",
    sum(len(f[-1]) for f in flows),
    max(len(f[-1]) for f in flows),
)


def scalar(x):
    return (
        "bit_xor(9223372036854775807, -1)"
        if x == "-9223372036854775808"
        else (" " + x if x.startswith("-") else x)
    )


def sex(x, n):
    return (
        f"arithmetic_shift_right(shift_left({x},{64 - n}),{64 - n})"
        if n < 32
        else f"sx({x})"
        if n == 32
        else x
    )


def binop(op, x, y):
    t, k = op.split(".")
    n = int(t[1:])
    m = n - 1
    if k in ["add", "mul", "sub"]:
        return sex(f"wrapping_{k}({x},{y})", n)
    if k in ["and", "or", "xor"]:
        return f"bit_{k}({x},{y})"
    if k == "shl":
        return sex(f"shift_left({x},bit_and({y},{m}))", n)
    if k == "shr_s":
        return f"arithmetic_shift_right({x},bit_and({y},{m}))"
    if k == "shr_u":
        return (
            f"shift_right(ux({x}),bit_and({y},31))"
            if n == 32 and y.isdecimal() and 0 < int(y) < 32
            else sex(f"shift_right(ux({x}),bit_and({y},31))", 32)
            if n == 32
            else f"shift_right({x},bit_and({y},63))"
        )
    if k.endswith("_u"):
        if n == 32:
            x, y = f"ux({x})", f"ux({y})"
        else:
            x, y = f"bit_xor({x},shift_left(1,63))", f"bit_xor({y},shift_left(1,63))"
    k = k.split("_")[0]
    if k in ["div", "rem"]:
        return sex(("quotient(" if k == "div" else "rem32(") + x + "," + y + ")", n)
    return (
        "flag("
        + x
        + {"ge": ">=", "gt": ">", "le": "<=", "lt": "<", "eq": "==", "ne": "!="}[k]
        + y
        + ")"
    )


def emit(i):
    nm, ins = fns[i]
    n, r, nv, nr, h, targets, pos = flows[i]
    end = len(ins)
    blocks = dict(itertools.pairwise(pos))
    reads = {}
    writes = {}
    succ = {}
    for a, z in blocks.items():
        reads[a] = set()
        writes[a] = set()
        for op, arg in ins[a:z]:
            if op == "local.get" and int(arg) not in writes[a]:
                reads[a].add(int(arg))
            if op in ["local.set", "local.tee"]:
                writes[a].add(int(arg))
        succ[a] = {t[0] for t in targets.get(z - 1, [])}
        if ins[z - 1][0] not in ("br", "br_table", "return"):
            succ[a].add(z)
    reachable = {0}
    while True:
        more = reachable.union(*(succ.get(k, set()) for k in reachable))
        if more == reachable:
            break
        reachable = more
    blocks = {a: z for a, z in blocks.items() if a in reachable}
    live = {a: reads[a].copy() for a in blocks}
    live[end] = set()
    while True:
        old = repr(live)
        for a in reversed(blocks):
            for target in succ[a]:
                live[a] |= live[target] - writes[a]
        if repr(live) == old:
            break
    body = {}

    def reg(k):
        return f"rd(m,b+{k * 8})"

    def store(k, v):
        return f"wr(m,b+{k * 8},{v})"

    def jump(k):
        return str(k) if k < end else " -1"

    for a, z in blocks.items():
        vars = {k: reg(k) for k in range(nv)}
        stack = [reg(nv + k) for k in range(h[a])]
        lines = []

        def let(e, save=True, lines=lines):
            ident = f"t{len(lines)}" if save else "unused"
            lines.append((ident, e))
            return ident

        pop = stack.pop

        def push(v, stack=stack):
            if len(v) > 128:
                v = let(v)
            stack.append(v)

        dest = jump(z)
        for j in range(a, z):
            op, k = ins[j]
            assert len(stack) == h[j], (nm, j, len(stack), h[j])
            if op in ("block", "end", "loop"):
                continue
            if op in ("br_if", "br", "return", "br_table"):
                labels = [jump(t[0]) for t in targets[j]]
                if op == "br_if":
                    dest = f"if {pop()}!=0 then {labels[0]} else {jump(z)}"
                elif op == "br_table":
                    v = let(pop())
                    dest = (
                        "".join(
                            f"if {v}=={q} then {label} else "
                            for q, label in enumerate(labels[:-1])
                        )
                        + labels[-1]
                    )
                else:
                    dest = labels[0]
            elif op == "drop":
                pop()
            elif op.endswith("const"):
                push(scalar(k))
            elif op == "local.get":
                push(vars[int(k)])
            elif op in ["local.set", "local.tee"]:
                v = pop()
                if not re.fullmatch(r" *-?\d+|t\d+", v):
                    v = let(v)
                vars[int(k)] = v
                if op == "local.tee":
                    push(v)
            elif op == "global.get":
                push(let("rd(m,0)"))
            elif op == "global.set":
                let("wr(m,0," + pop() + ")", False)
            elif op == "call":
                fn = int(k)
                ar, rr = sigs[fn]
                args = [pop() for _ in range(ar)][::-1]
                expr = (
                    f"{fns[fn][0]}(m,b+{nr * 8}" + "".join("," + x for x in args) + ")"
                )
                v = let(expr, rr)
                if rr:
                    push(v)
            elif op.startswith("memory."):
                size = pop()
                value = pop()
                base = pop()
                let(
                    ("copy_bytes" if op == "memory.copy" else "fill_bytes")
                    + f"(m,{base},{value},{size})",
                    False,
                )
            elif "store" in op or "load" in op:
                width = (
                    int(re.search(r"(?:load|store)(\d+)", op)[1])
                    if re.search(r"(?:load|store)(\d+)", op)
                    else int(op[1:3])
                )
                val = pop() if "store" in op else None
                addr = pop()
                off = k.split(":")[0]
                addr = addr if off == "0" else f"({addr}+{off})"
                if "store" in op:
                    let(
                        f"wr(m,{addr},{val})"
                        if width == 64
                        else f"st(m,{addr},{val},{2**width - 1})",
                        False,
                    )
                else:
                    x = f"rd(m,{addr})"
                    push(
                        let(
                            f"bit_and({x},{2**width - 1})"
                            if op.endswith("_u")
                            else sex(x, width)
                        )
                    )
            elif op.endswith("select"):
                c, y, x = pop(), pop(), pop()
                push(f"choose({x},{y},{c})")
            elif op == "i32.eqz":
                push(f"flag({pop()}==0)")
            elif op == "i32.clz":
                push(f"cx({pop()})")
            elif op == "i64.extend_i32_s":
                pass
            elif op == "i64.extend_i32_u":
                push("ux(" + pop() + ")")
            elif op == "i32.wrap_i64":
                push(sex(pop(), 32))
            elif op in ("i32.extend16_s", "i32.extend8_s"):
                push(sex(pop(), 16 if "16" in op else 8))
            else:
                y = pop()
                x = pop()
                push(binop(op, x, y))
        # Read all old locals before committing the new values to the frame.
        outs = {}
        for k in sorted(writes[a]):
            if any(k in live[target] for target in succ[a]):
                outs[k] = vars[k]
        for k, x in enumerate(stack):
            if x != reg(nv + k) and any(k < h[t] for t in succ[a]):
                outs[nv + k] = x
        if "rd(" in dest:
            dest = let("(" + dest + ")")
        outs = {k: let(v) if "rd(" in v else v for k, v in outs.items()}
        for k, x in outs.items():
            let(store(k, x), False)
        body[a] = "".join(f"let {ident}= {e} in\n      " for ident, e in lines) + dest

    def branch(ss):
        if len(ss) == 1:
            return body[ss[0]]
        half = len(ss) // 2
        return (
            f"if pc<{ss[half]} then\n      "
            + branch(ss[:half])
            + "\n    else "
            + branch(ss[half:])
        )

    code = (
        f"private effect(process) fn {nm}(m:Buffer,b:i64"
        + "".join(f",a{k}:i64" for k in range(n))
        + ")->i64\n  = "
    )
    for k in sorted(live[0]):
        code += "let unused=" + store(k, f"a{k}" if k < n else "0") + " in\n    "
    code += (
        "loop(pc=0) while pc>=0 next(\n    "
        + branch(list(blocks))
        + ") yield "
        + (reg(nv) if r else "0")
        + "\n"
    )
    return code


if __name__ == "__main__":
    functions = [emit(i) for i in range(len(fns))]
    tables = []
    for a, v in data:
        for i in range(0, len(v), 384):
            text = "".join(f"\\x{x:02x}" for x in v[i : i + 384])
            tables.append(f'let w=buffer_write(m,{a + i},"{text}") in check w.ok in')
    init = (
        "private effect(process) fn ox_tables(m:Buffer)->i64\n  = "
        + "\n    ".join(tables)
        + f"\n    wr(m,0,{sp})\n"
    )
    Path("out.neo").write_text(
        Path("helpers.neo").read_text() + init + "\n".join(functions)
    )
    print(sum(len(s) for s in functions), max(len(s) for s in functions))
