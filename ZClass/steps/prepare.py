"""安装准备步骤：风险确认与依赖检查、选择磁盘与引导。"""
import os
import shutil

from ..model import CANCELLED
from ..picker import Picker
from ..shell import Shell
from ..status import Status
from ..state import InstallState
from .common import confirm, fail, notice

REQUIRED_TOOLS = ("lsblk", "sgdisk", "mkfs.fat", "mkfs.btrfs", "mkswap", "parted", "bc", "btrfs")


class PrepareSteps:
    _last_disk_idx = 0
    _last_bootloader_idx = 0

    @staticmethod
    def risk_and_prereqs():
        notice("风险声明 / Risk Disclaimer", [
            "⚠️  警告：即将执行破坏性操作 / WARNING: DESTRUCTIVE OPERATIONS AHEAD",
            "",
            "本程序会对磁盘执行不可逆操作，包括：",
            "  • 擦除分区表 / wiping partition tables",
            "  • 创建新分区 / creating new partitions",
            "  • 格式化分区（销毁所有现有数据）/ formatting partitions",
            "",
            "继续即表示您已：",
            "  • 备份所有重要数据 / backed up all important data",
            "  • 了解相关风险 / understood the risks",
            "  • 自行承担全部责任 / accept full responsibility",
            "  • 作者不承担任何责任 / authors bear no liability whatsoever",
        ])
        if not confirm("是否继续安装？/ Proceed with installation?",
                       "默认不继续，需明确选择「是」/ default is No"):
            return CANCELLED

        if os.geteuid() != 0:
            return fail("权限检查 / Permission check", [
                "必须以 root 身份运行 / must be run as root"])

        missing = [cmd for cmd in REQUIRED_TOOLS if not shutil.which(cmd)]
        if missing:
            return fail("依赖检查 / Prerequisites", [
                f"缺少必需命令 / missing required commands: {' '.join(missing)}",
                "请在 Arch Linux 安装环境中运行。"])

        Status.set("✅ 风险已确认，依赖检查通过 / risk acknowledged, prerequisites ok")
        return True

    @classmethod
    def select_disk(cls):
        out = Shell.capture("lsblk -d -n -o NAME,SIZE,MODEL 2>/dev/null")
        rows = []
        disks = []
        for line in out.splitlines():
            parts = line.split(None, 2)
            if not parts:
                continue
            name = parts[0]
            size = parts[1] if len(parts) > 1 else ""
            model = parts[2].strip() if len(parts) > 2 else ""
            disks.append(f"/dev/{name}")
            rows.append((f"{name}  {size}", model))

        if not rows:
            return fail("选择磁盘 / Select Disk", ["未找到任何磁盘 / no disks found"])

        idx = Picker.choose(
            "选择目标磁盘 / Select target disk", rows,
            initial=min(cls._last_disk_idx, len(rows) - 1),
            subtitle="↑/↓ 选择磁盘后按 Enter / choose the disk to install on")
        if not isinstance(idx, int):
            return CANCELLED
        cls._last_disk_idx = idx
        disk = disks[idx]

        firmware = "uefi" if os.path.isdir("/sys/firmware/efi") else "bios"
        if firmware == "uefi":
            boot_rows = [
                ("systemd-boot", "最小、快速，仅 UEFI（推荐）/ minimal, fast, UEFI only (recommended)"),
                ("GRUB", "功能丰富，支持快照、主题、LUKS / feature-rich, snapshots, themes, LUKS"),
            ]
            bidx = Picker.choose(
                "选择引导加载程序 / Select bootloader", boot_rows,
                initial=min(cls._last_bootloader_idx, len(boot_rows) - 1),
                subtitle=f"固件 / Firmware: {firmware.upper()} · 目标磁盘 / Disk: {disk}")
            if not isinstance(bidx, int):
                return CANCELLED
            cls._last_bootloader_idx = bidx
            bootloader = "systemd-boot" if bidx == 0 else "grub"
        else:
            bootloader = "grub"

        changed = InstallState.disk and InstallState.disk != disk
        InstallState.disk = disk
        InstallState.firmware = firmware
        InstallState.bootloader = bootloader
        if changed:
            InstallState.mode = ""
            InstallState.boot_part = ""
            InstallState.swap_part = ""
            InstallState.root_part = ""
            InstallState.home_part = ""

        Status.set(f"✅ 目标磁盘 / Disk: {disk} · {firmware.upper()} · {bootloader}")
        return True
