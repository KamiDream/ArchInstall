"""跨步骤共享的安装状态与分区辅助函数。"""

MNT = "/mnt"
MIN_ROOT = 10.0  # root 分区最小值（GiB）


def part_dev(disk, num):
    """构造分区设备路径：/dev/sda1、/dev/nvme0n1p1 等。"""
    disk = str(disk)
    if any(key in disk for key in ("nvme", "mmcblk", "nbd", "loop")):
        return f"{disk}p{num}"
    return f"{disk}{num}"


def parse_gb(text):
    """把 '1G' / '1.5G' / '1' 转成浮点 GiB；非法返回 None。"""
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
    """安装过程中各步骤共享的状态。"""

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
