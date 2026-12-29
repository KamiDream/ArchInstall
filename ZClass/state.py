"""Shared installer state and partition helpers."""
import re

MNT = "/mnt"
MIN_ROOT = 10.0  # minimum root partition size in GiB

_SIZE_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*([A-Za-z]*)\s*$")
_UNITS_GIB = {
    "": 1.0,
    "b": 1 / 1073741824,
    "k": 1 / 1048576,
    "kb": 1 / 1048576,
    "kib": 1 / 1048576,
    "m": 1 / 1024,
    "mb": 1 / 1024,
    "mib": 1 / 1024,
    "g": 1.0,
    "gb": 1.0,
    "gib": 1.0,
    "t": 1024.0,
    "tb": 1024.0,
    "tib": 1024.0,
}


def part_dev(disk, num):
    """Build a partition device path: /dev/sda1, /dev/nvme0n1p1, etc."""
    disk = str(disk)
    if any(key in disk for key in ("nvme", "mmcblk", "nbd", "loop")):
        return f"{disk}p{num}"
    return f"{disk}{num}"


def parse_size(text):
    """Parse a size string into GiB; a plain number means GiB.

    Supported suffixes (case-insensitive): B, K/KB/KiB, M/MB/MiB, G/GB/GiB, T/TB/TiB.
    Returns None if invalid.
    """
    if text is None:
        return None
    m = _SIZE_RE.match(str(text))
    if not m:
        return None
    value = float(m.group(1))
    unit = m.group(2).lower()
    if unit not in _UNITS_GIB:
        return None
    return value * _UNITS_GIB[unit]


def format_size(gib):
    """Format a GiB value using a human-friendly unit (MiB/GiB/TiB)."""
    if gib <= 0:
        return "0"
    if gib < 1:
        mib = gib * 1024
        if abs(mib - round(mib)) < 1e-6:
            return f"{int(round(mib))} MiB"
        return f"{mib:.1f} MiB"
    if gib >= 1024:
        return f"{gib / 1024:g} TiB"
    if abs(gib - round(gib)) < 1e-6:
        return f"{int(round(gib))} GiB"
    value = f"{gib:.2f}".rstrip("0").rstrip(".")
    return f"{value} GiB"


def sgdisk_size(gib):
    """Convert GiB to an sgdisk-safe integer MiB size string (floored)."""
    mib = int(gib * 1024 + 1e-6)
    return f"{max(1, mib)}M"


class InstallState:
    """State shared between installer steps."""

    disk = ""
    firmware = ""
    bootloader = ""
    mode = ""                 # clean / reinstall
    home_num = ""
    kernels = ["linux-zen", "linux-lts"]

    swap_gb = 0.0
    boot_gb = 1.0
    root_gb = 0.0
    home_gb = 0.0

    boot_part = ""
    swap_part = ""
    root_part = ""
    home_part = ""
    format_home = True
