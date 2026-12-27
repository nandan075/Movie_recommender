"""Sample host memory on Windows or the Compose cgroups in Ubuntu WSL2."""

import argparse
import json
import subprocess
import time
from pathlib import Path


def fields(path):
    return {k: int(v) for k, v, *_ in map(str.split, Path(path).read_text().splitlines())}


def linux(project):
    root = Path("/sys/fs/cgroup/system.slice")
    groups = {}

    def refresh():
        rows = subprocess.check_output(
            [
                "docker",
                "ps",
                "--no-trunc",
                "--filter",
                "label=com.docker.compose.project=" + project,
                "--format",
                '{{.ID}} {{.Label "com.docker.compose.service"}}',
            ],
            text=True,
        )
        groups.clear()
        for line in rows.splitlines():
            cid, name = line.split()
            groups[name] = root / ("docker-" + cid + ".scope")

    count = 0
    while True:
        if count % 5 == 0 or any(not p.exists() for p in groups.values()):
            refresh()
        count += 1
        mem = fields("/proc/meminfo")
        vm = fields("/proc/vmstat")
        row = {
            "used": (mem["MemTotal:"] - mem["MemAvailable:"]) / 1024,
            "swap": (mem["SwapTotal:"] - mem["SwapFree:"]) / 1024,
            "in": vm["pswpin"],
            "out": vm["pswpout"],
            "oom": vm.get("oom_kill", 0),
        }
        for service, path in {
            "docker": root / "docker.service",
            "containerd": root / "containerd.service",
            **groups,
        }.items():
            try:
                stat = fields(path / "memory.stat")
                row[service] = round(
                    (int((path / "memory.current").read_text()) - stat["inactive_file"]) / 2**20, 2
                )
                row[service + "_cpu"] = fields(path / "cpu.stat")["usage_usec"] / 1e6
                row[service + "_swap"] = int((path / "memory.swap.current").read_text()) / 2**20
                row[service + "_oom"] = fields(path / "memory.events")["oom_kill"]
            except FileNotFoundError:
                continue
        yield row


def windows():
    import psutil

    while True:
        mem = psutil.virtual_memory()
        row = {
            "used": (mem.total - mem.available) / 2**20,
            "cpu": psutil.cpu_percent(),
            "pagefile": psutil.swap_memory().used / 2**20,
        }
        for p in psutil.process_iter(["name", "memory_info"]):
            try:
                name = (p.info["name"] or "").lower()
                key = None
                if name.startswith("vmmem"):
                    key = "wsl"
                elif name == "postgres.exe" and "phase1-pg" in p.exe():
                    key = "db"
                elif name in ("node.exe", "python.exe"):
                    cmd = " ".join(p.cmdline())
                    if "uvicorn app.main:app" in cmd:
                        key = "ml"
                    elif "dist/main.js" in cmd:
                        key = "backend"
                    elif "vite.js preview" in cmd:
                        key = "frontend"
                if key and p.info["memory_info"]:
                    row[key] = row.get(key, 0) + p.info["memory_info"].rss / 2**20
            except (psutil.Error, OSError):
                continue
        yield row


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--project", help="Compose project on systemd cgroup v2 Linux. Omit on Windows."
    )
    parser.add_argument("--seconds", type=int, default=1800)
    args = parser.parse_args()
    start = time.monotonic()
    with args.output.open("x", encoding="utf8") as f:
        for row in linux(args.project) if args.project else windows():
            print(json.dumps(dict(t=time.time(), **row)), file=f, flush=True)
            if (
                time.monotonic() - start >= args.seconds
                or args.output.with_suffix(".stop").exists()
            ):
                break
            time.sleep(1)
