"""Deterministic generator for the benchmark's CSV files.

The same generator version, seed and size always give byte-identical files;
`data/MANIFEST.sha256` records their checksums. Rows are generated in chunks,
each with its own child seed, so memory stays bounded at 100M rows.

Usage: python -m datagen.generate --sizes 100 1000 --out data
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import sys
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

GENERATOR_VERSION = 1
SEED = 20261202
CHUNK = 1_000_000

FIRST = [
    "ada", "alan", "anna", "bart", "carla", "daan", "edsger", "emma", "fleur",
    "grace", "hans", "ingrid", "jan", "julia", "kees", "linus", "lotte", "mila",
    "noor", "olaf", "pieter", "quinn", "rosa", "sanne", "tim", "ugo", "vera",
    "willem", "xander", "yara", "zoe",
]
LAST = [
    "bakker", "brouwer", "dekker", "devries", "dijkstra", "hopper", "jansen",
    "janssens", "kernighan", "knuth", "lovelace", "meijer", "mulder", "peters",
    "ritchie", "smit", "thompson", "torvalds", "vandam", "visser", "wirth",
]
DOMAINS = ["example.com", "example.org", "example.net"]
WORDS = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel"]
N_CATEGORIES = 20
DATE_START = date(2000, 1, 1)
DATE_DAYS = 9_497  # through 2025-12-31

COLUMNS = [
    "id", "key", "category", "v_int", "v_float", "v_na", "s_na",
    "name", "email", "date", "flag",
]


def chunk_frame(rng: np.random.Generator, ids: np.ndarray, n_keys: int) -> pl.DataFrame:
    n = len(ids)
    weights = 1.0 / np.arange(1, N_CATEGORIES + 1)  # Zipf-like skew
    category = rng.choice(N_CATEGORIES, size=n, p=weights / weights.sum()) + 1
    first = rng.integers(0, len(FIRST), n)
    last = rng.integers(0, len(LAST), n)
    domain = rng.integers(0, len(DOMAINS), n)
    # About 20% of e-mail addresses get a number, so the regex task has to work.
    digits = np.where(rng.random(n) < 0.2, rng.integers(1, 100, n), -1)
    v_float = np.clip(rng.normal(50, 15, n), 0, 100).round(2)
    v_na = np.clip(rng.normal(50, 15, n), 0, 100).round(2)
    na_mask = rng.random(n) < 0.05
    s_na = rng.integers(0, len(WORDS), n)
    s_na_mask = rng.random(n) < 0.10

    df = pl.DataFrame(
        {
            "id": ids,
            "key": rng.integers(1, n_keys + 1, n),
            "category": category,
            "v_int": rng.integers(0, 100, n),
            "v_float": v_float,
            "v_na": v_na,
            "v_na_mask": na_mask,
            "s_na": s_na,
            "s_na_mask": s_na_mask,
            "first": first,
            "last": last,
            "domain": domain,
            "digits": digits,
            "date": rng.integers(0, DATE_DAYS, n),
            "flag": rng.random(n) < 0.5,
        }
    )
    first_s = pl.col("first").replace_strict(list(range(len(FIRST))), FIRST, return_dtype=pl.String)
    last_s = pl.col("last").replace_strict(list(range(len(LAST))), LAST, return_dtype=pl.String)
    num = pl.when(pl.col("digits") >= 0).then(pl.col("digits").cast(pl.String)).otherwise(pl.lit(""))
    return df.select(
        pl.col("id"),
        pl.format("k{}", pl.col("key").cast(pl.String).str.zfill(8)).alias("key"),
        pl.format("C{}", pl.col("category").cast(pl.String).str.zfill(2)).alias("category"),
        pl.col("v_int"),
        pl.col("v_float"),
        pl.when(pl.col("v_na_mask")).then(None).otherwise(pl.col("v_na")).alias("v_na"),
        pl.when(pl.col("s_na_mask"))
        .then(None)
        .otherwise(pl.col("s_na").replace_strict(list(range(len(WORDS))), WORDS, return_dtype=pl.String))
        .alias("s_na"),
        pl.concat_str(first_s, pl.lit(" "), last_s).alias("name"),
        pl.concat_str(
            first_s, pl.lit("."), last_s, num, pl.lit("@"),
            pl.col("domain").replace_strict(list(range(len(DOMAINS))), DOMAINS, return_dtype=pl.String),
        ).alias("email"),
        (pl.lit(DATE_START) + pl.duration(days=pl.col("date"))).cast(pl.Date).alias("date"),
        pl.col("flag"),
    )


def generate(n: int, path: Path) -> None:
    seq = np.random.SeedSequence([SEED, GENERATOR_VERSION, n])
    id_seed, *chunk_seeds = seq.spawn(1 + max(1, -(-n // CHUNK)))
    ids = np.random.Generator(np.random.PCG64(id_seed)).permutation(np.arange(1, n + 1, dtype=np.int64))
    n_keys = max(1, n // 10)
    tmp = path.with_suffix(".csv.tmp")
    with open(tmp, "wb") as f:
        for i, start in enumerate(range(0, n, CHUNK)):
            rng = np.random.Generator(np.random.PCG64(chunk_seeds[i]))
            df = chunk_frame(rng, ids[start : start + CHUNK], n_keys)
            df.write_csv(f, include_header=(i == 0), float_precision=2, null_value="")
    tmp.replace(path)


def generate_lookups(n: int, out: Path) -> list[Path]:
    """Join targets, without randomness.

    lookup_small.csv: 1,000 keys (k00000001-k00001000) with a label; the same for every size.
    keys_<n>.csv:     every even key of rows_<n>.csv (half of them) with a weight.
    """
    one = out / "one.csv"  # for t00 in tools that can't print 1 without reading a file
    if not one.exists():
        one.write_text("x\n1\n")
    small = out / "lookup_small.csv"
    if not small.exists():
        k = pl.int_range(1, 1001, eager=True)
        pl.DataFrame({
            "key": k.map_elements(lambda i: f"k{i:08d}", return_dtype=pl.String),
            "label": k.map_elements(lambda i: f"L{i:04d}", return_dtype=pl.String),
        }).write_csv(small)
    n_keys = max(1, n // 10)
    keys = out / f"keys_{n}.csv"
    k = pl.int_range(2, n_keys + 1, 2, eager=True)
    pl.DataFrame({"key": k}).select(
        pl.format("k{}", pl.col("key").cast(pl.String).str.zfill(8)).alias("key"),
        (pl.col("key") % 97).alias("weight"),
    ).write_csv(keys)
    return [one, small, keys]


def generate_variants(n: int, out: Path) -> list[Path]:
    """Copies of rows_<n>.csv for the tasks that need another input, without randomness.

    rows_<n>.csv.gz: the same file, gzip-compressed (level 6, no name or time in the header).
    dups_<n>.csv:    the same rows, then every 10th data row once more (10% exact duplicates).
    """
    src = data_path(out, n)
    gz, dups = out / f"rows_{n}.csv.gz", out / f"dups_{n}.csv"
    if not gz.exists():
        tmp = gz.with_suffix(".gz.tmp")
        with open(src, "rb") as f, open(tmp, "wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw,
                                                                           compresslevel=6, mtime=0) as z:
            for block in iter(lambda: f.read(1 << 22), b""):
                z.write(block)
        tmp.replace(gz)
    if not dups.exists():
        tmp = dups.with_suffix(".csv.tmp")
        with open(src, "rb") as f, open(tmp, "wb") as o:
            for line in f:
                o.write(line)
            f.seek(0)
            next(f)  # the header
            for i, line in enumerate(f):
                if i % 10 == 0:
                    o.write(line)
        tmp.replace(dups)
    return [gz, dups]


def sha256(path: Path, gunzip: bool = False) -> str:
    h = hashlib.sha256()
    with (gzip.open(path, "rb") if gunzip else open(path, "rb")) as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def data_path(out: Path, n: int) -> Path:
    return out / f"rows_{n}.csv"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sizes", type=int, nargs="+", required=True)
    ap.add_argument("--out", type=Path, default=Path("data"))
    ap.add_argument("--force", action="store_true", help="regenerate existing files")
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    manifest_path = args.out / "MANIFEST.sha256"
    manifest = {}
    if manifest_path.exists():
        for line in manifest_path.read_text().splitlines():
            digest, name = line.split(maxsplit=1)
            manifest[name] = digest
    for n in sorted(args.sizes):
        path = data_path(args.out, n)
        if path.exists() and path.name in manifest and not args.force:
            print(f"{path.name}: exists", file=sys.stderr)
            continue
        print(f"{path.name}: generating", file=sys.stderr)
        generate(n, path)
        manifest[path.name] = sha256(path)
    names = []
    for n in sorted(args.sizes):
        names.append(data_path(args.out, n).name)
        for extra in generate_lookups(n, args.out) + generate_variants(n, args.out):
            # A .gz file is checked by what it decompresses to: compressed bytes can differ between zlib builds.
            manifest[extra.name] = sha256(extra, gunzip=extra.suffix == ".gz")
            names.append(extra.name)
    manifest_path.write_text("".join(f"{d}  {name}\n" for name, d in sorted(manifest.items())))
    return check(manifest, names)


EXPECTED = Path(__file__).with_name("expected.sha256")


def check(manifest: dict[str, str], names: list[str]) -> int:
    """Compare checksums with the committed ones in datagen/expected.sha256."""
    expected = {}
    if EXPECTED.exists():
        for line in EXPECTED.read_text().splitlines():
            digest, name = line.split(maxsplit=1)
            expected[name] = digest
    bad = 0
    for name in names:
        if name not in expected:
            print(f"{name}: no expected checksum yet ({manifest[name]})", file=sys.stderr)
        elif expected[name] != manifest[name]:
            print(f"{name}: CHECKSUM MISMATCH, expected {expected[name]}, got {manifest[name]}", file=sys.stderr)
            bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
