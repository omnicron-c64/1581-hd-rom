"""Small adapter for the archived Commodore ASM dialect using py65 opcodes.

It is deliberately limited to the directives in the 1581 source archive.
Its acceptance criterion is byte-for-byte reproduction of the published ROM.
"""
import re
from dataclasses import dataclass
from pathlib import Path

from py65.devices.mpu6502 import MPU


@dataclass
class Line:
    file: str
    number: int
    label: str
    op: str
    arg: str
    scope: str


def read_source(directory, entry="SERLIB.SRC"):
    result = []
    scope = ""

    def read(name):
        nonlocal scope
        for number, raw in enumerate((directory / name).read_text().splitlines(), 1):
            raw = raw.replace("#' ", "#$20 ")
            # Source comments never contain executable text. A semicolon can
            # also be an immediate character literal in this dialect.
            code = re.split(r"(?<!')\s*;", raw, maxsplit=1)[0].rstrip()
            if not code.strip():
                continue
            label = ""
            if not code[0].isspace() and not code.startswith("*"):
                match = re.match(r"([\w$]+)\s*(.*)", code)
                if not match:
                    raise ValueError(raw)
                label, code = match.groups()
                if not label[0].isdigit():
                    scope = label.lower()
            code = code.strip()
            if code.startswith("="):
                op, arg = "=", code[1:].strip()
            elif code.startswith("*="):
                op, arg = "*=", code[2:].strip()
            else:
                pieces = code.split(None, 1)
                op = pieces[0].lower() if pieces else ""
                arg = pieces[1].strip() if len(pieces) > 1 else ""
            if op == ".include":
                read(arg.upper()[:8] + ".SRC")
            elif name != "MFMMACRO.SRC":
                result.append(Line(name, number, label.lower(), op, arg, scope))
    read(entry)
    return result


class LegacyAssembler:
    opcodes = {(op.lower(), mode): code for code, (op, mode) in
               enumerate(MPU.disassemble) if op != "???"}

    def __init__(self, lines):
        self.lines = lines
        self.symbols = {}
        self.local_defs = {}
        for index, line in enumerate(lines):
            if line.label.endswith("$"):
                self.local_defs.setdefault(line.label, []).append(index)

    def evaluate(self, expr, pc, index, strict=False):
        # Unary high/low selectors bind to a following symbol or literal;
        # parentheses allow selecting a complete expression.
        expr = re.sub(r"'(.)", lambda m: str(ord(m[1])), expr)
        tokens = re.findall(r"\$[0-9a-f]+|%[01]+|\d+\$|[a-z_]\w*|\d+|[()+\-*/<>]", expr.lower())
        pos = 0

        def atom():
            nonlocal pos
            if pos >= len(tokens):
                raise ValueError(f"Incomplete expression: {expr}")
            t = tokens[pos]
            pos += 1
            if t in ("<", ">", "+", "-"):
                v = atom()
                return {"<": lambda: v & 255, ">": lambda: (v >> 8) & 255,
                        "+": lambda: v, "-": lambda: -v}[t]()
            if t == "(":
                v = expression()
                if tokens[pos] != ")":
                    raise ValueError(expr)
                pos += 1
                return v
            if t == "*":
                return pc
            if t.startswith("'"):
                return ord(t[1])
            if t.startswith("$"):
                return int(t[1:], 16)
            if t.startswith("%"):
                return int(t[1:], 2)
            if t.isdigit():
                return int(t)
            if t.endswith("$"):
                # Numeric labels are local to the preceding named symbol.
                candidates = self.local_defs.get(t, [])
                same = [i for i in candidates if self.lines[i].scope == self.lines[index].scope]
                if same:
                    target = min(same, key=lambda i: abs(i-index))
                else:
                    target = min(candidates, key=lambda i: abs(i-index))
                key = f"@{target}"
            else:
                key = t
            if key not in self.symbols:
                if strict:
                    raise ValueError(f"Undefined {key} in {expr}")
                return 0xffff
            return self.symbols[key]

        def expression():
            nonlocal pos
            value = atom()
            while pos < len(tokens) and tokens[pos] != ")":
                operator = tokens[pos]
                pos += 1
                rhs = atom()
                if operator == "+":
                    value += rhs
                elif operator == "-":
                    value -= rhs
                elif operator == "*":
                    value *= rhs
                elif operator == "/":
                    value //= rhs
                else:
                    raise ValueError(expr)
            return value

        return expression()

    def encode(self, line, pc, index, strict):
        op, arg = line.op, line.arg
        ev = lambda e: self.evaluate(e, pc, index, strict)
        if op in (".byte", ".byt", ".word"):
            data = []
            for part in re.findall(r"'[^']*'|\"[^\"]*\"|[^,]+", arg):
                part = part.strip()
                if part.startswith(("'", '"')):
                    if op == ".word":
                        raise ValueError("String in word directive")
                    data.extend(part[1:-1].encode("ascii"))
                else:
                    value = ev(part)
                    data.append(value & 255)
                    if op == ".word":
                        data.append((value >> 8) & 255)
            return data
        if op == "wdtest":
            return [0xea] if (pc & 3) == 0 else []
        if op.startswith(".") or not op:
            return []
        if not arg or arg == "a":
            mode = "acc" if (op, "acc") in self.opcodes else "imp"
            value = 0
        elif arg.startswith("#"):
            mode, value = "imm", ev(arg[1:])
        elif op in ("bcc", "bcs", "beq", "bne", "bmi", "bpl", "bvc", "bvs"):
            mode, value = "rel", ev(arg)
            if strict and not -128 <= value - (pc+2) <= 127:
                raise ValueError(f"Branch out of range: {value-(pc+2)}")
            value = (value - pc - 2) & 255
        elif arg.startswith("("):
            if arg.endswith(",x)"):
                mode, value = "inx", ev(arg[1:-3])
            elif arg.endswith("),y"):
                mode, value = "iny", ev(arg[1:-3])
            else:
                mode, value = "ind", ev(arg[1:-1])
        else:
            suffix = ""
            if arg.endswith((",x", ",y")):
                suffix, arg = arg[-1], arg[:-2]
            value = ev(arg)
            zp = {"": "zpg", "x": "zpx", "y": "zpy"}[suffix]
            mode = zp if value < 256 and (op, zp) in self.opcodes else {"": "abs", "x": "abx", "y": "aby"}[suffix]
        data = [self.opcodes[op, mode]]
        if mode not in ("acc", "imp"):
            data.append(value & 255)
        if mode in ("abs", "abx", "aby", "ind"):
            data.append((value >> 8) & 255)
        return data

    def assemble(self):
        last = None
        for iteration in range(30):
            strict = last == self.symbols and iteration > 0
            previous = dict(self.symbols)
            memory = bytearray([0xff]) * 65536
            pc = 0
            listing = []
            for index, line in enumerate(self.lines):
                try:
                    key = f"@{index}" if line.label.endswith("$") else line.label
                    if key and line.op != "=":
                        self.symbols[key] = pc
                    if line.op == "=":
                        self.symbols[key] = self.evaluate(line.arg, pc, index, strict)
                    elif line.op == "*=":
                        pc = self.evaluate(line.arg, pc, index, strict)
                    else:
                        data = self.encode(line, pc, index, strict)
                        if data:
                            memory[pc:pc+len(data)] = bytes(data)
                            listing.append((pc, len(data), line.file, line.number))
                            pc += len(data)
                except Exception as error:
                    raise ValueError(f"{line.file}:{line.number}: {line.label} {line.op} {line.arg}: {error}") from error
            if strict:
                self.listing = listing
                return bytes(memory[0x8000:])
            last = previous
        raise ValueError("Assembly did not converge")
