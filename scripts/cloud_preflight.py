"""Gate a private deployment pilot on native Linux architecture and headroom."""

import argparse
import os
import platform
import shutil
from pathlib import Path

GIB = 2**30


def native_platform(system, machine):
    architecture = {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64"}
    if system != "Linux" or machine.lower() not in architecture:
        raise ValueError("A native amd64 or arm64 Linux host is required")
    return "linux/" + architecture[machine.lower()]


def validate(requested, host, daemon, cpus, memory, disk, minimum_free):
    if requested != host or requested != daemon:
        raise ValueError("Requested platform must match both native Linux and Docker Engine")
    if cpus < 2 or memory < 11 * GIB:
        raise ValueError("Pilot requires at least two visible CPUs and 11 GiB OS RAM")
    if disk.total < 45 * GIB or disk.free < minimum_free * GIB:
        raise ValueError(
            f"Pilot requires a persistent disk of at least 45 GiB and {minimum_free} GiB free"
        )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("architecture", choices=["linux/amd64", "linux/arm64"])
    cli.add_argument("docker_os")
    cli.add_argument("docker_machine")
    cli.add_argument("cache", type=Path)
    cli.add_argument("--min-free", choices=[8, 20], default=20, type=int)
    args = cli.parse_args()
    try:
        host = native_platform(platform.system(), platform.machine())
        daemon = native_platform(args.docker_os.capitalize(), args.docker_machine)
        cpus = len(os.sched_getaffinity(0))
        memory = next(
            int(line.split()[1]) * 1024
            for line in Path("/proc/meminfo").read_text().splitlines()
            if line.startswith("MemTotal:")
        )
        disk = shutil.disk_usage(args.cache)
        validate(args.architecture, host, daemon, cpus, memory, disk, args.min_free)
        print(f"{host}, {cpus} CPUs, {memory / GIB:.2f} GiB RAM, {disk.free / GIB:.2f} GiB free")
    except (OSError, ValueError) as error:
        cli.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
