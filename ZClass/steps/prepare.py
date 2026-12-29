"""Preparation steps: risk disclaimer, prerequisites, disk and bootloader selection."""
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
        notice("Risk Disclaimer", [
            "⚠️  WARNING: DESTRUCTIVE OPERATIONS AHEAD",
            "",
            "This installer performs IRREVERSIBLE operations on your disk, including:",
            "  • wiping partition tables",
            "  • creating new partitions",
            "  • formatting partitions (destroying all existing data)",
            "",
            "By proceeding, you acknowledge that:",
            "  • you have BACKED UP all important data",
            "  • you understand the risks involved",
            "  • you accept FULL RESPONSIBILITY for any data loss or damage",
            "  • THE AUTHOR(S) BEAR NO LIABILITY WHATSOEVER",
        ])
        if not confirm("Proceed with installation?", "Defaults to No — choose Yes to continue"):
            return CANCELLED

        if os.geteuid() != 0:
            return fail("Permission Check", ["This installer must be run as root"])

        missing = [cmd for cmd in REQUIRED_TOOLS if not shutil.which(cmd)]
        if missing:
            return fail("Prerequisites", [
                f"Missing required commands: {' '.join(missing)}",
                "Please run inside an Arch Linux install environment."])

        Status.set("✅ Risk acknowledged, prerequisites OK")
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
            return fail("Select Disk", ["No disks found"])

        idx = Picker.choose(
            "Select target disk", rows,
            initial=min(cls._last_disk_idx, len(rows) - 1),
            subtitle="Use ↑/↓ to choose a disk, Enter to confirm")
        if not isinstance(idx, int):
            return CANCELLED
        cls._last_disk_idx = idx
        disk = disks[idx]

        firmware = "uefi" if os.path.isdir("/sys/firmware/efi") else "bios"
        if firmware == "uefi":
            boot_rows = [
                ("systemd-boot", "Minimal, fast, UEFI only (recommended)"),
                ("GRUB", "Feature-rich: snapshots, themes, LUKS support"),
            ]
            bidx = Picker.choose(
                "Select bootloader", boot_rows,
                initial=min(cls._last_bootloader_idx, len(boot_rows) - 1),
                subtitle=f"Firmware: {firmware.upper()} · Disk: {disk}")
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

        Status.set(f"✅ Disk: {disk} · {firmware.upper()} · {bootloader}")
        return True
