from collections import namedtuple

import pytest

from scripts.cloud_preflight import GIB, native_platform, validate

Disk = namedtuple("Disk", "total free")


@pytest.mark.parametrize("machine, expected", [("x86_64", "amd64"), ("aarch64", "arm64")])
def test_platform_normalization(machine, expected):
    assert native_platform("Linux", machine) == f"linux/{expected}"


def test_non_linux_platform_rejected():
    with pytest.raises(ValueError, match="native"):
        native_platform("Darwin", "arm64")


def test_native_arm64_candidate():
    arm = "linux/arm64"
    validate(arm, arm, arm, 2, 12 * GIB, Disk(60 * GIB, 26 * GIB), 20)


@pytest.mark.parametrize(
    "host,daemon,cpus,gib,free,error",
    [
        ("linux/amd64", "linux/arm64", 2, 12, 40, "platform"),
        ("linux/arm64", "linux/amd64", 2, 12, 40, "platform"),
        ("linux/arm64", "linux/arm64", 1, 12, 40, "two visible CPUs"),
        ("linux/arm64", "linux/arm64", 2, 8, 40, "OS RAM"),
        ("linux/arm64", "linux/arm64", 2, 12, 16, "GiB free"),
    ],
)
def test_refuses_unsupported_hardware(host, daemon, cpus, gib, free, error):
    with pytest.raises(ValueError, match=error):
        validate("linux/arm64", host, daemon, cpus, gib * GIB, Disk(60 * GIB, free * GIB), 20)
