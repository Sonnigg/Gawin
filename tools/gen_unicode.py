#!/usr/bin/env python3
"""Generate the Unicode tables of the standard library from the Unicode Character Database (UCD).

    python tools/gen_unicode.py [--ucd DIR] [--version 17.0.0]

Without --ucd the needed UCD files are downloaded from the Unicode Consortium's repository on GitHub
(github.com/unicode-org/unicodetools) into tools/.cache/ucd-<version>.

Writes
    std/core/unicode/Tables.gw              (module core::unicode) the property, case and grapheme tables
    tests/run/unicode_conformance.gw        checks the tables and the grapheme segmentation against the UCD's own tests
    tests/expected/unicode_conformance.out

Tables (looked up with binary search; ~50 KB in a program that uses them, nothing in one that does not):
    PROP_STARTS / PROP_VALUES   ranges of code points with the same packed property word:
        bits 0-4   general category (core::unicode::Category)
        bit  5     Alphabetic        bit 6  Uppercase      bit 7  Lowercase     bit 8  White_Space
        bit  9     Extended_Pictographic
        bits 10-13 Grapheme_Cluster_Break   bits 14-15 Indic_Conjunct_Break (none, Consonant, Extend, Linker)
        bits 16-19 numeric type (none, decimal, digit, numeric)
    UPPER_* / LOWER_* / TITLE_*  simple case mappings (UnicodeData.txt)
    FOLD_*                       simple case folding (CaseFolding.txt, status C and S)
"""
import argparse, os, re, sys, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = ["UnicodeData.txt", "DerivedCoreProperties.txt", "PropList.txt", "CaseFolding.txt",
         "auxiliary/GraphemeBreakProperty.txt", "auxiliary/GraphemeBreakTest.txt", "emoji/emoji-data.txt",
         "extracted/DerivedNumericType.txt"]
BASE = "https://raw.githubusercontent.com/unicode-org/unicodetools/main/unicodetools/data/ucd/"

CATS = ["Cn", "Lu", "Ll", "Lt", "Lm", "Lo", "Mn", "Mc", "Me", "Nd", "Nl", "No", "Pc", "Pd", "Ps", "Pe", "Pi", "Pf", "Po",
        "Sm", "Sc", "Sk", "So", "Zs", "Zl", "Zp", "Cc", "Cf", "Cs", "Co"]
CAT_NAMES = ["unassigned", "uppercase_letter", "lowercase_letter", "titlecase_letter", "modifier_letter", "other_letter",
             "nonspacing_mark", "spacing_mark", "enclosing_mark", "decimal_number", "letter_number", "other_number",
             "connector_punctuation", "dash_punctuation", "open_punctuation", "close_punctuation", "initial_punctuation",
             "final_punctuation", "other_punctuation", "math_symbol", "currency_symbol", "modifier_symbol", "other_symbol",
             "space_separator", "line_separator", "paragraph_separator", "control", "format", "surrogate", "private_use"]
GCB = ["Other", "CR", "LF", "Control", "Extend", "ZWJ", "Regional_Indicator", "Prepend", "SpacingMark", "L", "V", "T", "LV", "LVT"]
INCB = {"None": 0, "Consonant": 1, "Extend": 2, "Linker": 3}
NUMT = {"None": 0, "Decimal": 1, "Digit": 2, "Numeric": 3}
MAXCP = 0x110000


def ranges(path, want=None):
    """yield (lo, hi, value) from a UCD property file"""
    for line in open(path, encoding="utf-8"):
        line = line.split("#")[0].strip()
        if not line: continue
        parts = [p.strip() for p in line.split(";")]
        cps = parts[0]
        lo, hi = (int(x, 16) for x in cps.split("..")) if ".." in cps else (int(cps, 16),) * 2
        val = parts[1] if len(parts) > 1 else ""
        extra = parts[2] if len(parts) > 2 else ""
        if want is None or val == want: yield lo, hi, val, extra


def load(ucd):
    cat = [0] * MAXCP
    upper, lower, title = {}, {}, {}
    first = None
    for line in open(os.path.join(ucd, "UnicodeData.txt"), encoding="utf-8"):
        f = line.rstrip("\n").split(";")
        cp = int(f[0], 16); name = f[1]; gc = CATS.index(f[2])
        if name.endswith(", First>"): first = cp; continue
        if name.endswith(", Last>"):
            for c in range(first, cp + 1): cat[c] = gc
            continue
        cat[cp] = gc
        if f[12]: upper[cp] = int(f[12], 16)
        if f[13]: lower[cp] = int(f[13], 16)
        if f[14]: title[cp] = int(f[14], 16)
    prop = [c for c in cat]
    def setbit(path, name, bit):
        for lo, hi, _, _ in ranges(os.path.join(ucd, path), name):
            for c in range(lo, hi + 1): prop[c] |= 1 << bit
    setbit("DerivedCoreProperties.txt", "Alphabetic", 5)
    setbit("DerivedCoreProperties.txt", "Uppercase", 6)
    setbit("DerivedCoreProperties.txt", "Lowercase", 7)
    setbit("PropList.txt", "White_Space", 8)
    setbit("emoji/emoji-data.txt", "Extended_Pictographic", 9)
    for lo, hi, v, _ in ranges(os.path.join(ucd, "auxiliary/GraphemeBreakProperty.txt")):
        for c in range(lo, hi + 1): prop[c] |= GCB.index(v) << 10
    for lo, hi, v, extra in ranges(os.path.join(ucd, "DerivedCoreProperties.txt"), "InCB"):
        for c in range(lo, hi + 1): prop[c] |= INCB[extra] << 14
    for lo, hi, v, _ in ranges(os.path.join(ucd, "extracted/DerivedNumericType.txt")):
        for c in range(lo, hi + 1): prop[c] |= NUMT[v] << 16
    fold = {}
    for lo, hi, status, extra in ranges(os.path.join(ucd, "CaseFolding.txt")):
        if status in ("C", "S"): fold[lo] = int(extra, 16)
    return prop, upper, lower, title, fold


def array(name, values, ty="u32", per=12):
    rows = []
    for i in range(0, len(values), per):
        rows.append("    " + ", ".join("0x%X" % v if v > 9 else str(v) for v in values[i:i + per]))
    return "const " + name + ": [" + str(len(values)) + "]" + ty + " = [\n" + ",\n".join(rows) + "\n]\n"


def gawin_str(cps):
    o = []
    for c in cps:
        if 0x20 <= c < 0x7F and chr(c) not in '\\"$': o.append(chr(c))
        elif c <= 0xFFFF: o.append("\\u%04X" % c)
        else: o.append("\\U%08X" % c)
    return '"' + "".join(o) + '"'


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ucd", help="folder with the UCD files (default: download)")
    ap.add_argument("--version", default="17.0.0")
    a = ap.parse_args()
    ucd = a.ucd or os.path.join(ROOT, "tools", ".cache", "ucd-" + a.version)
    for f in FILES:
        p = os.path.join(ucd, f)
        if not os.path.exists(p):
            if a.ucd: sys.exit("missing " + p)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            print("downloading " + f)
            urllib.request.urlretrieve(BASE + a.version + "/" + f, p)
    prop, upper, lower, title, fold = load(ucd)

    starts, vals = [], []
    for c in range(MAXCP):
        if not vals or prop[c] != vals[-1]: starts.append(c); vals.append(prop[c])

    def pairs(name, m):
        ks = sorted(m)
        return array(name + "_KEYS", ks) + array(name + "_VALUES", [m[k] for k in ks])

    out = ["module std::core::unicode, core::unicode, unicode", "//@GRT-GW",
           "// The above comment makes this file auto included by the compiler; necessary.",
           "//",
           "// Generated by tools/gen_unicode.py from the Unicode Character Database " + a.version + ": do not edit.",
           "// The lookups that use these tables are in Unicode.gw.", "",
           'pub const UNICODE_VERSION := "' + a.version + '"', "",
           "// property ranges: PROP_VALUES[i] holds for PROP_STARTS[i] <= c < PROP_STARTS[i + 1] (bit layout: tools/gen_unicode.py)",
           array("PROP_STARTS", starts), array("PROP_VALUES", vals), "const PROP_COUNT: usize = " + str(len(starts)), "",
           "// simple case mappings and simple case folding: sorted keys, the value at the same index",
           pairs("UPPER", upper), pairs("LOWER", lower), pairs("TITLE", title), pairs("FOLD", fold),
           "// general categories, in the order of the category field (bits 0-4) of PROP_VALUES",
           "pub enum Category {"] + ["    " + n + (" = 0" if i == 0 else "") + ("," if i + 1 < len(CAT_NAMES) else "") for i, n in enumerate(CAT_NAMES)] + ["}", ""]
    path = os.path.join(ROOT, "std", "core", "unicode", "Tables.gw")
    with open(path, "w", encoding="utf-8", newline="\n") as f: f.write("\n".join(out))
    print("wrote %s: %d property ranges, %d/%d/%d case mappings, %d foldings" % (path, len(starts), len(upper), len(lower), len(title), len(fold)))

    # ---------------- conformance test: grapheme clusters (GraphemeBreakTest.txt) and the tables
    cases = []
    for line in open(os.path.join(ucd, "auxiliary/GraphemeBreakTest.txt"), encoding="utf-8"):
        line = line.split("#")[0].strip()
        if not line: continue
        toks = line.split()
        cps, sizes, n = [], [], 0
        for t in toks[1:]:
            if t in ("÷", "×"):
                if t == "÷" and n: sizes.append(n); n = 0
                continue
            cps.append(int(t, 16)); n += 1
        if any(0xD800 <= c <= 0xDFFF for c in cps): continue     # surrogates cannot be in a str
        cases.append((cps, sizes))
    samples = sorted(set(list(upper)[::7] + list(lower)[::7] + list(fold)[::7] + [0x41, 0x61, 0xDF, 0x130, 0x131, 0x1C5, 0x10400, 0x1E9E]))
    test = ["// Generated by tools/gen_unicode.py: the Unicode " + a.version + " tables and grapheme segmentation (UAX #29)",
            "// against the UCD's own GraphemeBreakTest.txt and the case mappings of UnicodeData.txt.",
            "const CASES: [" + str(len(cases)) + "]str = [\n" + ",\n".join("    " + gawin_str(c) for c, _ in cases) + "\n]",
            "const SIZES: [" + str(len(cases)) + "]str = [\n" + ",\n".join('    "' + ",".join(map(str, s)) + '"' for _, s in cases) + "\n]",
            array("SAMPLE", samples),
            array("SAMPLE_UPPER", [upper.get(c, c) for c in samples]),
            array("SAMPLE_LOWER", [lower.get(c, c) for c in samples]),
            array("SAMPLE_FOLD", [fold.get(c, c) for c in samples]),
            "",
            "func main() {",
            "    mut ok := 0",
            "    for i: usize := 0; i < " + str(len(cases)) + "; i += 1 {",
            '        mut got := ""',
            "        for g in CASES[i].graphemes() {",
            "            mut n := 0",
            "            for _c in g.chars() { n += 1 }",
            '            got = if got.len() == 0 then "$(n)" else "$(got),$(n)"',
            "        }",
            "        if got == SIZES[i] { ok += 1 } else { println(\"grapheme case $(i): got $(got), want $(SIZES[i])\") }",
            "    }",
            '    println("grapheme clusters: $(ok) of ' + str(len(cases)) + ' cases agree with GraphemeBreakTest.txt")',
            "    mut cm := 0",
            "    for i: usize := 0; i < " + str(len(samples)) + "; i += 1 {",
            "        c := SAMPLE[i]",
            "        if core::unicode::to_upper(c) == SAMPLE_UPPER[i] && core::unicode::to_lower(c) == SAMPLE_LOWER[i] && core::unicode::case_fold(c) == SAMPLE_FOLD[i] { cm += 1 }",
            '        else { println("case mapping of $(c) differs") }',
            "    }",
            '    println("case mappings: $(cm) of ' + str(len(samples)) + ' agree with UnicodeData.txt and CaseFolding.txt")',
            '    println("unicode $(core::unicode::UNICODE_VERSION)")',
            "}", ""]
    tp = os.path.join(ROOT, "tests", "run", "unicode_conformance.gw")
    with open(tp, "w", encoding="utf-8", newline="\n") as f: f.write("\n".join(l for l in test if l is not None))
    ep = os.path.join(ROOT, "tests", "expected", "unicode_conformance.out")
    with open(ep, "w", encoding="utf-8", newline="\n") as f:
        f.write("grapheme clusters: %d of %d cases agree with GraphemeBreakTest.txt\n" % (len(cases), len(cases)))
        f.write("case mappings: %d of %d agree with UnicodeData.txt and CaseFolding.txt\n" % (len(samples), len(samples)))
        f.write("unicode %s\n" % a.version)
    print("wrote %s (%d grapheme cases, %d case samples)" % (tp, len(cases), len(samples)))


if __name__ == "__main__":
    main()
