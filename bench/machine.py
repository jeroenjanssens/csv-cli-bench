"""Record the machine a run ran on: hardware, operating system and settings.

Every run writes the result to machine.json, next to its results, so others
can see what produced the numbers (and try to reproduce them). Inside the
container, the kernel, the CPUs, the memory and /sys are the host's; what
only the host knows (its OS, model, memory on macOS, the container runtime)
comes from BENCH_HOST_* variables, which the justfile sets.

Everything is best effort: a value that can't be read is null, never a guess.
`id` is a fingerprint of the hardware and the OS (not of the kernel version
or settings), so runs on the same machine can be grouped. Nothing personal is
recorded: no hostname, user name or serial number. Results go to
results/<github user>/<machine name>/: see `name()` and `github_user()`.

Usage: python -m bench.machine   (prints machine.json for this machine)
"""

from __future__ import annotations

import glob
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
from pathlib import Path

SCHEMA = 1
SYS = Path("/sys")
# CPU flags that matter for these tools (SIMD parsers, hashing).
FLAGS = ["sse4_2", "avx", "avx2", "avx512f", "avx512bw", "avx512vl", "avx_vnni", "bmi2", "sha_ni", "aes",
         "asimd", "sve", "sve2"]


def known(s: str | None) -> str | None:
    """lscpu says '-' for what it doesn't know."""
    return None if s in (None, "", "-") else s


def read(path: str | Path) -> str | None:
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None


def run(*argv: str) -> str | None:
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout.strip() if p.returncode == 0 else None


def as_int(s: str | None) -> int | None:
    try:
        return int(s) if s is not None else None
    except ValueError:
        return None


def cpu_list(s: str | None) -> list[int]:
    """'0-3,8,10-11' -> [0, 1, 2, 3, 8, 10, 11]"""
    out: list[int] = []
    for part in (s or "").split(","):
        if "-" in part:
            a, b = part.split("-")
            out.extend(range(int(a), int(b) + 1))
        elif part.strip():
            out.append(int(part))
    return out


def cpu_ranges(cpus: list[int]) -> str:
    """[0, 1, 2, 3, 8] -> '0-3,8'"""
    out, cpus = [], sorted(cpus)
    i = 0
    while i < len(cpus):
        j = i
        while j + 1 < len(cpus) and cpus[j + 1] == cpus[j] + 1:
            j += 1
        out.append(f"{cpus[i]}-{cpus[j]}" if j > i else f"{cpus[i]}")
        i = j + 1
    return ",".join(out)


def parse_cpuinfo(text: str) -> dict:
    """The first processor's fields from /proc/cpuinfo."""
    info: dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip():
            if info:
                break
            continue
        k, _, v = line.partition(":")
        info.setdefault(k.strip(), v.strip())
    return info


def parse_lscpu(text: str | None) -> dict[str, str]:
    """`lscpu --json` -> {field: value}, flattened."""
    out: dict[str, str] = {}

    def walk(items):
        for it in items or []:
            out[it["field"].rstrip(":")] = it.get("data")
            walk(it.get("children"))

    if text:
        try:
            walk(json.loads(text).get("lscpu"))
        except (ValueError, AttributeError):
            pass
    return out


def core_types(sys_root: Path = SYS) -> list[dict]:
    """The kinds of cores: Intel's P- and E-cores from the kernel, else CPUs grouped by top frequency."""
    online = cpu_list(read(sys_root / "devices/system/cpu/online"))
    max_khz = {c: as_int(read(sys_root / f"devices/system/cpu/cpu{c}/cpufreq/cpuinfo_max_freq")) for c in online}
    cores = {c: read(sys_root / f"devices/system/cpu/cpu{c}/topology/core_cpus_list") for c in online}

    def kind(name: str, cpus: list[int]) -> dict:
        freqs = [max_khz[c] for c in cpus if max_khz.get(c)]
        return {"type": name, "cpus": cpu_ranges(cpus), "threads": len(cpus),
                "cores": len({cores[c] for c in cpus if cores.get(c)}) or None,
                "max_mhz": max(freqs) // 1000 if freqs else None}

    hybrid = [(name, cpu_list(read(sys_root / f"devices/{pmu}/cpus")))
              for name, pmu in (("performance", "cpu_core"), ("efficiency", "cpu_atom"))]
    hybrid = [(n, cs) for n, cs in hybrid if cs]
    if len(hybrid) > 1:
        return [kind(n, cs) for n, cs in hybrid]
    by_freq: dict[int | None, list[int]] = {}
    for c in online:
        by_freq.setdefault(max_khz.get(c), []).append(c)
    if len(by_freq) > 1:  # e.g. Arm big.LITTLE: fastest first
        groups = sorted(by_freq.items(), key=lambda kv: -(kv[0] or 0))
        return [kind(f"{(f or 0) // 1000} MHz", cs) for f, cs in groups]
    return [kind("all", online)] if online else []


def virtualization(kernel: str, cpuinfo_flags: set[str], dmi: dict) -> str:
    if "microsoft" in kernel.lower() or "wsl" in kernel.lower():
        return "WSL2 (Hyper-V)"
    vendor = f"{dmi.get('sys_vendor') or ''} {dmi.get('product_name') or ''}".lower()
    for needle, name in (("qemu", "QEMU"), ("kvm", "KVM"), ("vmware", "VMware"), ("virtualbox", "VirtualBox"),
                         ("microsoft corporation virtual", "Hyper-V"), ("apple virtualization", "Apple Virtualization"),
                         ("amazon ec2", "Amazon EC2"), ("google compute", "Google Compute Engine")):
        if needle in vendor:
            return name
    if "hypervisor" in cpuinfo_flags:
        return "virtual machine"
    return "none"


def in_container() -> str | None:
    if Path("/run/.containerenv").exists():
        return "podman"
    if Path("/.dockerenv").exists():
        return "docker"
    cg = read("/proc/1/cgroup") or ""
    return "container" if re.search(r"docker|containerd|libpod|kubepods", cg) else None


def os_release(path: str = "/etc/os-release") -> dict[str, str]:
    out = {}
    for line in (read(path) or "").splitlines():
        k, _, v = line.partition("=")
        if k:
            out[k] = v.strip().strip('"')
    return out


def mount_of(path: str, mountinfo: str | None = None) -> dict | None:
    """The mount holding path, from /proc/self/mountinfo (findmnt can't resolve it in a container)."""
    real = os.path.realpath(path)
    best = None
    for line in (mountinfo if mountinfo is not None else read("/proc/self/mountinfo") or "").splitlines():
        left, _, right = line.partition(" - ")
        f, r = left.split(), right.split()
        if len(f) < 6 or len(r) < 2:
            continue
        point = f[4].replace("\\040", " ")
        if (real == point or real.startswith(point.rstrip("/") + "/")) and (best is None or len(point) > len(best["mount"])):
            best = {"mount": point, "fstype": r[0], "source": r[1], "options": f[5] + ("," + r[2] if len(r) > 2 else "")}
    return best


def block_device(source: str, sys_root: Path = SYS) -> dict | None:
    """The disk under a mount's source, through device-mapper (LUKS, LVM) and partitions."""
    name = os.path.basename(source or "")
    layers = []
    for dm in glob.glob(str(sys_root / "block/dm-*")):
        if read(Path(dm) / "dm/name") == name:
            uuid = read(Path(dm) / "dm/uuid") or ""
            kind = "LUKS2" if uuid.startswith("CRYPT-LUKS2") else "LUKS1" if uuid.startswith("CRYPT-LUKS1") \
                else "dm-crypt" if uuid.startswith("CRYPT-") else "LVM" if uuid.startswith("LVM-") else "device-mapper"
            layers.append(kind)
            slaves = sorted(os.listdir(Path(dm) / "slaves")) if (Path(dm) / "slaves").is_dir() else []
            name = slaves[0] if slaves else name
            break
    part = sys_root / "class/block" / name
    disk = name
    if (part / "partition").exists():
        disk = Path(os.path.realpath(part)).parent.name
    block = sys_root / "block" / disk
    if not block.exists():
        return {"layers": layers} if layers else None
    return {"name": disk, "partition": name if name != disk else None, "layers": layers,
            "model": (read(block / "device/model") or "").strip() or None,
            "size_bytes": (as_int(read(block / "size")) or 0) * 512 or None,
            "rotational": read(block / "queue/rotational") == "1",
            "scheduler": read(block / "queue/scheduler")}


def storage(path: str) -> dict:
    """The file system and the disk that hold `path` (the data), and what is between them (encryption)."""
    out: dict = {"path": path}
    m = mount_of(path)
    if m:
        out.update(m)
        dev = block_device(m["source"])
        if dev:
            out["device"] = dev
    return out


def collect(data_path: str = "data") -> dict:
    env = os.environ
    kernel = platform.release()
    cpuinfo = parse_cpuinfo(read("/proc/cpuinfo") or "")
    flags = set((cpuinfo.get("flags") or cpuinfo.get("Features") or "").split())
    lscpu = parse_lscpu(run("lscpu", "--json"))
    dmi = {k: read(SYS / "class/dmi/id" / k) for k in
           ("sys_vendor", "product_name", "product_version", "board_vendor", "board_name", "bios_vendor",
            "bios_version", "bios_date")}
    online = cpu_list(read(SYS / "devices/system/cpu/online"))
    threads_per_core = as_int(lscpu.get("Thread(s) per core"))
    meminfo = dict(re.findall(r"^(\w+):\s+(\d+) kB", read("/proc/meminfo") or "", re.M))
    cpufreq = SYS / "devices/system/cpu/cpufreq"
    governors = sorted({read(p) for p in glob.glob(str(SYS / "devices/system/cpu/cpu*/cpufreq/scaling_governor"))} - {None})
    epp = sorted({read(p) for p in glob.glob(str(SYS / "devices/system/cpu/cpu*/cpufreq/energy_performance_preference"))} - {None})
    no_turbo, boost = read(SYS / "devices/system/cpu/intel_pstate/no_turbo"), read(cpufreq / "boost")
    turbo = {"0": "on", "1": "off"}.get(no_turbo) if no_turbo is not None else {"1": "on", "0": "off"}.get(boost)
    container = in_container()
    image_os = os_release()
    host_os = env.get("BENCH_HOST_OS") or (None if container else image_os.get("PRETTY_NAME"))
    vulns = {Path(p).name: read(p) for p in sorted(glob.glob(str(SYS / "devices/system/cpu/vulnerabilities/*")))}

    spec = {
        "schema": SCHEMA,
        "system": {**dmi, "host_model": env.get("BENCH_HOST_MODEL") or None},
        "cpu": {
            "model": cpuinfo.get("model name") or known(lscpu.get("Model name")),
            "host_model": env.get("BENCH_HOST_CPU") or None,  # what the host says; a VM may hide it
            "vendor": cpuinfo.get("vendor_id") or lscpu.get("Vendor ID"),
            "architecture": platform.machine(),
            "sockets": as_int(lscpu.get("Socket(s)")),
            "threads": len(online) or os.cpu_count(),
            "threads_per_core": threads_per_core,
            "core_types": core_types(),
            "caches": {k: lscpu.get(f"{k} cache") for k in ("L1d", "L1i", "L2", "L3") if lscpu.get(f"{k} cache")},
            "max_mhz": lscpu.get("CPU max MHz"), "min_mhz": lscpu.get("CPU min MHz"),
            "microcode": cpuinfo.get("microcode"),
            "flags": [f for f in FLAGS if f in flags],
        },
        "memory": {
            "total_bytes": as_int(meminfo.get("MemTotal")) * 1024 if meminfo.get("MemTotal") else None,
            "host_total_bytes": as_int(env.get("BENCH_HOST_MEMORY")),
            "swap_bytes": as_int(meminfo.get("SwapTotal")) * 1024 if meminfo.get("SwapTotal") else None,
            "numa_nodes": len(glob.glob(str(SYS / "devices/system/node/node[0-9]*"))) or None,
            "transparent_hugepages": read(SYS / "kernel/mm/transparent_hugepage/enabled"),
        },
        "settings": {
            "scaling_driver": read(SYS / "devices/system/cpu/cpu0/cpufreq/scaling_driver"),
            "governors": governors, "energy_performance_preference": epp, "turbo": turbo,
            "smt": read(SYS / "devices/system/cpu/smt/control"),
            "kernel_cmdline": read("/proc/cmdline"),
        },
        "os": {
            "host": host_os,
            "kernel": kernel, "kernel_version": platform.version(),
            "virtualization": virtualization(kernel, flags, dmi),
            "container": {"runtime": env.get("BENCH_RUNTIME") or container, "image_os": image_os.get("PRETTY_NAME"),
                          "glibc": platform.libc_ver()[1] or None} if container else None,
        },
        "storage": storage(data_path),
        "vulnerabilities": vulns,
        "raw": {"lscpu": run("lscpu"), "lscpu_extended": run("lscpu", "--extended")},
    }
    spec["id"] = fingerprint(spec)
    spec["label"] = label(spec)
    return spec


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def name(spec: dict) -> str:
    """The machine's folder name: BENCH_MACHINE, or its CPU and the start of its ID ('intel-core-i9-14900k-c6eaaf')."""
    if os.environ.get("BENCH_MACHINE"):
        return slug(os.environ["BENCH_MACHINE"])
    cpu = spec.get("cpu", {})
    model = cpu.get("host_model") or cpu.get("model")
    return f"{slug(short_cpu(model)) if model else slug(cpu.get('architecture') or 'unknown')}-{spec['id'][:6]}"


def github_user() -> str:
    """Who ran it: BENCH_GITHUB (the justfile sets it from `gh api user`), or 'anonymous'."""
    return slug(os.environ.get("BENCH_GITHUB") or "") or "anonymous"


def fingerprint(spec: dict) -> str:
    """Hardware and OS, not the kernel version or settings: the same machine keeps its ID."""
    cpu, mem, osd, system = spec.get("cpu", {}), spec.get("memory", {}), spec.get("os", {}), spec.get("system", {})
    gib = lambda b: round(b / 2**30) if b else None  # noqa: E731
    key = {
        "cpu": cpu.get("host_model") or cpu.get("model"), "arch": cpu.get("architecture"), "threads": cpu.get("threads"),
        "core_types": [(k.get("type"), k.get("threads")) for k in cpu.get("core_types") or []],
        "memory_gib": gib(mem.get("host_total_bytes") or mem.get("total_bytes")),
        "system": [system.get(k) for k in ("sys_vendor", "product_name", "board_vendor", "board_name", "host_model")],
        "os": re.sub(r"\s*\(.*\)$", "", osd.get("host") or ""),  # not the build number
        "virtualization": osd.get("virtualization"),
    }
    return hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()[:12]


def short_cpu(model: str | None) -> str:
    s = re.sub(r"\((R|TM|tm|r)\)|\bCPU\b|\bProcessor\b|@.*$|\d+-Core", "", model or "unknown CPU")
    return re.sub(r"\s+", " ", s).strip()


def label(spec: dict) -> str:
    """'Intel Core i9-14900K, Kubuntu 26.04'"""
    cpu, osd = spec.get("cpu", {}), spec.get("os", {})
    os_name = re.sub(r"\s*\(.*\)$", "", osd.get("host") or "")
    virt = osd.get("virtualization")
    if virt and virt not in ("none", "unknown"):
        os_name = f"{os_name} in {virt}" if os_name else virt
    parts = [short_cpu(cpu.get("host_model") or cpu.get("model")), os_name or None]
    return ", ".join(p for p in parts if p)


def from_env(env: dict) -> dict:
    """A partial spec for runs recorded before machine.json existed, from what env.json has."""
    kernel = env.get("kernel") or ""
    spec = {
        "schema": SCHEMA, "partial": True,
        "system": {},
        "cpu": {"model": known(env.get("cpu_model")), "host_model": env.get("host_cpu") or None,
                "architecture": env.get("machine"), "threads": env.get("cpus")},
        "memory": {"total_bytes": as_int((env.get("memory_total") or "").split()[0] or None) * 1024
                   if env.get("memory_total") else None},
        "settings": {"governors": [env["scaling_governor"]] if env.get("scaling_governor") else []},
        "os": {"host": None, "kernel": kernel or None,
               "virtualization": virtualization(kernel, set(), {}) if kernel else None,
               "container": {"image_os": None, "glibc": (re.search(r"glibc([\d.]+)", env.get("platform") or "") or [None, None])[1]}},
    }
    spec["id"] = fingerprint(spec)
    spec["label"] = label(spec)
    return spec


def main() -> int:
    print(json.dumps(collect(sys.argv[1] if len(sys.argv) > 1 else "data"), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
