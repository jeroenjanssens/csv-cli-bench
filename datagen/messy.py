"""Small CSV files with one real-world quirk each, for the correctness check.

Every file has the benchmark's 11 columns, so every tool command works on it
unchanged. The rows are the first 20 of rows_100.csv; each quirk changes a
few of them. The files are not timed: they show which tools give the right
answer on CSV as it is found in the wild.

Usage: python -m datagen.messy --out data/messy
"""

from __future__ import annotations

import argparse
import csv
import io
import sys
from pathlib import Path

from datagen.generate import data_path, generate

N_ROWS = 20


def base_rows(tmp: Path) -> tuple[list[str], list[list[str]]]:
    src = data_path(tmp, 100)
    if not src.exists():
        tmp.mkdir(parents=True, exist_ok=True)
        generate(100, src)
    with open(src, newline="") as f:
        rows = list(csv.reader(f))
    return rows[0], rows[1 : N_ROWS + 1]


def write(rows: list[list[str]], header: list[str], *, quoting=csv.QUOTE_MINIMAL, newline="\n") -> str:
    buf = io.StringIO()
    w = csv.writer(buf, quoting=quoting, lineterminator=newline)
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


NAME, EMAIL, S_NA, CATEGORY = 7, 8, 6, 2


def quirks(header: list[str], rows: list[list[str]]) -> dict[str, tuple[str, str]]:
    """name -> (description, file content)."""
    out: dict[str, tuple[str, str]] = {}

    def edit(fn) -> list[list[str]]:
        new = [list(r) for r in rows]
        for i in (2, 5, 11, 17):
            fn(new[i])
        return new

    out["quoted_comma"] = ("A quoted field with a comma: \"janssens, jeroen\"",
                           write(edit(lambda r: r.__setitem__(NAME, ", ".join(r[NAME].split()[::-1]))), header))
    out["embedded_newline"] = ("A quoted field with a line break inside",
                               write(edit(lambda r: r.__setitem__(S_NA, "first line\nsecond line")), header))
    out["escaped_quote"] = ("A quoted field with escaped double quotes: \"ada \"\"jr\"\" lovelace\"",
                            write(edit(lambda r: r.__setitem__(NAME, r[NAME].replace(" ", ' "jr" ', 1))), header))
    out["crlf"] = ("Windows line endings (CRLF)", write(rows, header, newline="\r\n"))
    out["utf8"] = ("Non-ASCII text: accents, CJK and emoji",
                   write(edit(lambda r: r.__setitem__(NAME, r[NAME].replace("a", "ä", 1) + " 日本 🦆")), header))
    out["bom"] = ("A UTF-8 byte order mark before the header", "\ufeff" + write(rows, header))
    out["all_quoted"] = ("Every field quoted, numbers too", write(rows, header, quoting=csv.QUOTE_ALL))
    out["no_final_newline"] = ("No line break after the last row", write(rows, header).rstrip("\n"))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=Path("data/messy"))
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    header, rows = base_rows(args.out.parent)
    index = []
    for name, (description, content) in quirks(header, rows).items():
        (args.out / f"{name}.csv").write_bytes(content.encode("utf-8"))
        index.append(f"{name}\t{description}")
        print(f"messy/{name}.csv", file=sys.stderr)
    (args.out / "INDEX.tsv").write_text("\n".join(index) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
