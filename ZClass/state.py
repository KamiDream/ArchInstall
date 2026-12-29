"""Shared installer state and partition helpers."""

MNT = "/mnt"
MIN_ROOT = 10.0  # minimum root partition size in GiB


def part_dev(disk, num):
    """Build a partition device path: /dev/sda1, /dev/nvme0n1p1, etc."""
    disk = str(disk)
    if any(key in disk for key in ("nvme", "mmcblk", "nbd", "loop")):
        return f"{disk}p{num}"
    return f"{disk}{num}"


def parse_gb(text):
    """Parse '1G' / '1.5G' / '1' into GiB float; return None if invalid."""
    if text is None:
        return None
    s = str(text).strip().upper()
    if s.endswith("G"):
        s = s[:-1]
    if not s:
        return None
    try:
        value = float(s)
    except ValueError:
        return None
    return value if value >= 0 else None


class InstallState:
    """State shared between installer steps."""

    disk = ""
    firmware = ""
    bootloader = ""
    mode = ""                 # clean / reinstall
    home_num = ""

    boot_size = "3G"
    swap_size = ""
    swap_gb = 0.0
    boot_gb = 3.0
    root_gb = 0.0
    home_gb = 0.0

    boot_part = ""
    swap_part = ""
    root_part = ""
    home_part = ""
    format_home = True
