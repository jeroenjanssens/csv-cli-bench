"""The machine record: parsing, core types, the fingerprint, and the fallback for older runs."""

import json
from pathlib import Path

from bench import machine

ROOT = Path(__file__).resolve().parent.parent


def test_cpu_lists_round_trip():
    assert machine.cpu_list("0-3,8,10-11") == [0, 1, 2, 3, 8, 10, 11]
    assert machine.cpu_ranges([0, 1, 2, 3, 8, 10, 11]) == "0-3,8,10-11"
    assert machine.cpu_list("") == []


def fake_sys(tmp_path, cpus, pmus=None, max_khz=None):
    root = tmp_path / "sys"
    (root / "devices/system/cpu").mkdir(parents=True)
    (root / "devices/system/cpu/online").write_text(machine.cpu_ranges(cpus))
    for c in cpus:
        d = root / f"devices/system/cpu/cpu{c}"
        (d / "topology").mkdir(parents=True)
        (d / "topology/core_cpus_list").write_text(f"{c - c % 2}-{c - c % 2 + 1}" if c < 16 else str(c))
        (d / "cpufreq").mkdir()
        (d / "cpufreq/cpuinfo_max_freq").write_text(str((max_khz or {}).get(c, 5_000_000)))
    for name, cs in (pmus or {}).items():
        (root / f"devices/{name}").mkdir(parents=True)
        (root / f"devices/{name}/cpus").write_text(cs)
    return root


def test_core_types_hybrid_intel(tmp_path):
    # 8 P-cores with SMT (CPUs 0-15), 16 E-cores (16-31), like an i9-14900K.
    khz = {c: 6_000_000 if c < 16 else 4_400_000 for c in range(32)}
    root = fake_sys(tmp_path, list(range(32)), {"cpu_core": "0-15", "cpu_atom": "16-31"}, khz)
    kinds = machine.core_types(root)
    assert [(k["type"], k["cpus"], k["cores"], k["threads"], k["max_mhz"]) for k in kinds] == [
        ("performance", "0-15", 8, 16, 6000), ("efficiency", "16-31", 16, 16, 4400)]


def test_core_types_uniform(tmp_path):
    root = fake_sys(tmp_path, [0, 1, 2, 3])
    assert [(k["type"], k["threads"]) for k in machine.core_types(root)] == [("all", 4)]


def spec(**os):
    return {"system": {"product_name": "Z790"},
            "cpu": {"model": "Intel(R) Core(TM) i9-14900K", "architecture": "x86_64", "threads": 32, "core_types": []},
            "memory": {"total_bytes": 32 * 2**30}, "os": {"host": "Kubuntu 26.04", "kernel": "6.17.0", "virtualization": "none", **os}}


def test_fingerprint_ignores_kernel_and_build_but_not_virtualization():
    base = machine.fingerprint(spec())
    assert machine.fingerprint(spec(kernel="6.18.1")) == base
    assert machine.fingerprint(spec(host="Kubuntu 26.04 (build 2)")) == base
    assert machine.fingerprint(spec(virtualization="WSL2 (Hyper-V)")) != base


def test_label():
    assert machine.label(spec()) == "Intel Core i9-14900K, Kubuntu 26.04"
    assert machine.label(spec(host=None, virtualization="WSL2 (Hyper-V)")) == "Intel Core i9-14900K, WSL2 (Hyper-V)"


def test_names_have_nothing_personal(monkeypatch):
    s = {**spec(), "id": "c6eaafbc7109"}
    monkeypatch.delenv("BENCH_MACHINE", raising=False)
    monkeypatch.delenv("BENCH_GITHUB", raising=False)
    assert machine.name(s) == "intel-core-i9-14900k-c6eaaf"
    assert machine.github_user() == "anonymous"
    monkeypatch.setenv("BENCH_MACHINE", "My Desktop")
    monkeypatch.setenv("BENCH_GITHUB", "SomeOne")
    assert (machine.name(s), machine.github_user()) == ("my-desktop", "someone")
    assert "hostname" not in machine.collect(str(ROOT / "data"))


def test_older_runs_get_a_partial_spec():
    env = json.loads((ROOT / "results/jeroenjanssens/intel-core-i9-14900k-c6eaaf/20261203T080327Z/env.json").read_text())
    m = machine.from_env(env)
    assert m["partial"] and m["os"]["virtualization"] == "WSL2 (Hyper-V)"
    assert m["cpu"]["threads"] == 32 and m["memory"]["total_bytes"] == 32702152 * 1024
    assert m["label"] == "Intel Core i9-14900K, WSL2 (Hyper-V)"


def test_parse_lscpu_flattens_children():
    text = json.dumps({"lscpu": [{"field": "Architecture:", "data": "x86_64", "children": [
        {"field": "CPU op-mode(s):", "data": "32-bit, 64-bit"}]}, {"field": "L2 cache:", "data": "32 MiB (12 instances)"}]})
    assert machine.parse_lscpu(text) == {"Architecture": "x86_64", "CPU op-mode(s)": "32-bit, 64-bit",
                                         "L2 cache": "32 MiB (12 instances)"}


def test_collect_runs_here():
    m = machine.collect(str(ROOT / "data"))
    assert m["id"] and m["label"] and m["cpu"]["threads"]
