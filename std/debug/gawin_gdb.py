# gdb pretty-printers for Gawin programs built with `gawinc -g`.
#   (gdb) source /path/to/gawin/std/debug/gawin_gdb.py
# or add that line to ~/.gdbinit. Shows str values as text, slices and Vectors as their elements.
import gdb
import gdb.printing
import re

def _text(data, length, unit):
    n = int(length)
    if n == 0 or int(data) == 0:
        return ""
    n = min(n, 4096)
    inf = gdb.selected_inferior()
    raw = bytes(inf.read_memory(int(data), n * unit))
    return raw.decode("utf-16-le" if unit == 2 else "utf-8", errors="replace")

class StrPrinter:
    def __init__(self, val, unit): self.val, self.unit = val, unit
    def to_string(self):
        return _text(self.val["data"], self.val["len"], self.unit)
    def display_hint(self): return "string"

class SeqPrinter:
    def __init__(self, val, cap=False): self.val, self.cap = val, cap
    def to_string(self):
        s = "len %d" % int(self.val["len"])
        if self.cap: s += ", cap %d" % int(self.val["cap"])
        return s
    def children(self):
        data, n = self.val["data"], int(self.val["len"])
        for i in range(min(n, 1000)):
            yield "[%d]" % i, (data + i).dereference()
    def display_hint(self): return "array"

def lookup(val):
    t = val.type.strip_typedefs()
    name = t.name or t.tag or ""
    if name == "str[u8]": return StrPrinter(val, 1)
    if name == "str[u16]": return StrPrinter(val, 2)
    if name.startswith("[]"): return SeqPrinter(val)
    if re.match(r"^(core::vector::)?Vector<", name): return SeqPrinter(val, cap=True)
    return None

gdb.pretty_printers.append(lookup)
