from bench.compare import Table, check_scalar_one, compare, parse_csv

REF = Table(["id", "v"], [["1", "2.0"], ["2", "2.0"], ["3", "1.0"]])


def test_numbers_compare_by_value():
    assert compare(parse_csv("id,v\n1,2\n2,2.00\n3,1e0\n"), REF, ordered=True) is None


def test_unordered_rows():
    assert compare(parse_csv("id,v\n3,1\n1,2\n2,2\n"), REF, ordered=False) is None
    assert compare(parse_csv("id,v\n3,1\n1,2\n2,2\n"), REF, ordered=True) is not None


def test_ties_may_come_in_any_order_but_keys_may_not():
    assert compare(parse_csv("id,v\n2,2\n1,2\n3,1\n"), REF, ordered=False, order_by=["v"]) is None
    assert "out of order" in compare(parse_csv("id,v\n3,1\n1,2\n2,2\n"), REF, ordered=False, order_by=["v"])


def test_missing_values_are_one_thing():
    ref = Table(["a"], [[""]])
    for token in ("", "NA", "NULL", "null"):
        assert compare(parse_csv(f"a\n{token}\n" if token else 'a\n""\n'), ref, ordered=True) is None


def test_missing_is_not_zero():
    assert compare(parse_csv("a\n0\n"), Table(["a"], [[""]]), ordered=True) is not None


def test_booleans():
    assert compare(parse_csv("f\nTRUE\nFalse\n1\n"), Table(["f"], [["true"], ["false"], ["true"]]), ordered=True) is None


def test_header_optional_for_scalars():
    ref = Table(["n"], [["42"]])
    assert compare(parse_csv("42\n"), ref, ordered=True, header_optional=True) is None
    assert compare(parse_csv("42\n"), ref, ordered=True) is not None


def test_relative_tolerance():
    ref = Table(["m"], [["50.17644846"]])
    assert compare(parse_csv("m\n50.1764\n"), ref, ordered=True, rel_tol=1e-5) is None
    assert compare(parse_csv("m\n50.18\n"), ref, ordered=True, rel_tol=1e-5) is not None
    assert compare(parse_csv("m\n50.1764\n"), ref, ordered=True) is not None


def test_row_and_column_counts():
    assert "rows" in compare(parse_csv("id,v\n1,2\n"), REF, ordered=True)
    assert "columns" in compare(parse_csv("id\n1\n2\n3\n"), REF, ordered=True)


def test_scalar_one():
    for out in ("1\n", "one\n1\n", '"1"\n', "x\n1.0\n"):
        assert check_scalar_one(out) is None, out
    for out in ("", "2\n", "a\nb\n1\n"):
        assert check_scalar_one(out) is not None, out


def test_compare_large_matches_compare(tmp_path):
    """The on-disk comparison (above 1M rows) gives the same verdicts as compare()."""
    import random
    import tomllib
    from pathlib import Path

    from bench.compare import compare, parse_csv
    from bench.compare_large import References, compare_large
    from bench.reference import duckdb_reference

    from datagen.generate import data_path, generate, generate_lookups, generate_variants

    data = data_path(tmp_path, 1000)
    generate(1000, data)
    generate_lookups(1000, tmp_path)
    generate_variants(1000, tmp_path)
    tasks = tomllib.loads((Path(__file__).parent.parent / "tasks" / "tasks.toml").read_text())
    refs, rng = References(), random.Random(0)
    for tid in ("t03_select", "t09_sort_num", "t10_sort_multi", "t20_na_fill", "t28_rename"):
        task = tasks[tid]
        exp = duckdb_reference(task["reference_sql"], data)
        shuffled = exp.rows[:]
        rng.shuffle(shuffled)
        mutated = [r[:] for r in exp.rows]
        mutated[5][1] += "x"
        for rows in (exp.rows, shuffled, exp.rows[:-1], mutated, exp.rows[:-1] + exp.rows[:1]):
            p = tmp_path / "out.csv"
            p.write_text(",".join(exp.header) + "\n" + "".join(",".join(r) + "\n" for r in rows))
            old = compare(parse_csv(p.read_text()), exp, ordered=task.get("ordered", False),
                          order_by=task.get("order_by"), check_header=task.get("check_header", False))
            new, _ = compare_large(p, refs.get(tid, task, data), task, tmp_path)
            assert (old is None) == (new is None), (tid, old, new)
