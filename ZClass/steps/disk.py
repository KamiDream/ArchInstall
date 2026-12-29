"""Disk setup step: install mode, partitioning, formatting and mounting."""
import os
import re
import shlex
import tempfile

from ..model import CANCELLED
from ..picker import Picker
from ..shell import Shell
from ..status import Status
from ..taskview import TaskView
from ..state import MNT, MIN_ROOT, InstallState, format_size, parse_size, part_dev, sgdisk_size
from .common import confirm, fail, notice


def _q(text):
    return shlex.quote(str(text))

# Reserve space for GPT headers, alignment and the backup table so partition
# sizes never consume the full disk (plus 2 MiB BIOS boot and alignment).
PARTITION_RESERVE_GIB = 8 / 1024


class DiskSteps:
    _last_disk_idx = 0
    _last_bootloader_idx = 0
    _last_mode_idx = 0
    _last_split_idx = 0

    @staticmethod
    def _progress(total_gib, used_gib):
        total = max(0.0, total_gib)
        used = max(0.0, min(used_gib, total)) if total > 0 else 0.0
        free = max(0.0, total - used)
        pct = (used / total * 100) if total > 0 else 0.0
        filled = int(round(pct / 10))
        bar = "#" * filled + "-" * (10 - filled)
        return bar, pct, free, total

    @classmethod
    def _progress_summary(cls, total_gib, used_gib):
        """Progress bar with free/total space (no aggregated used size)."""
        bar, pct, free, total = cls._progress(total_gib, used_gib)
        return (f"[{bar}] {pct:3.0f}% · Free {format_size(free)} · "
                f"Total {format_size(total)}")

    @classmethod
    def _parts_summary(cls, total_gib, parts):
        """Progress bar with each allocated partition shown separately."""
        used = sum(max(0.0, value) for _name, value in parts)
        bar, pct, free, total = cls._progress(total_gib, used)
        segments = " · ".join(f"{name} {format_size(value)}" for name, value in parts)
        if segments:
            return (f"[{bar}] {pct:3.0f}% · {segments} · Free {format_size(free)} · "
                    f"Total {format_size(total)}")
        return f"[{bar}] {pct:3.0f}% · Free {format_size(free)} · Total {format_size(total)}"

    @staticmethod
    def _ask_number(title, default, lo=None, hi=None, lo_inclusive=False,
                    hi_inclusive=False, subtitle="", back=False):
        """Prompt for a size and validate its range; return GiB float or None on cancel/back."""
        initial = "" if default is None else format_size(default)
        hint = ""
        while True:
            value = Picker.prompt(title, initial=initial, subtitle=subtitle,
                                  notice=hint, back=back)
            if value is None:
                return None
            if value.strip() == "" and default is not None:
                num = float(default)
            else:
                num = parse_size(value)
            ok = num is not None
            if ok and lo is not None:
                ok = num >= lo if lo_inclusive else num > lo
            if ok and hi is not None:
                ok = num <= hi if hi_inclusive else num < hi
            if ok:
                return num
            hint = f"⚠️  Invalid value: {value!r} — try e.g. 512MiB or 2GiB"
            initial = value

    @staticmethod
    def _sync_partitions(disk):
        Shell.quiet(f"partprobe {_q(disk)} 2>/dev/null || true; "
                    "udevadm settle 2>/dev/null || sleep 2")
        return True

    @classmethod
    def _ask_swap(cls, total_gib=None, used_parts=None, step_prefix="", hi=None,
                  hi_inclusive=False, default=1.0, back=False):
        if hi is not None:
            default = min(default, max(0.0, hi))
        if total_gib is not None:
            summary = cls._parts_summary(total_gib, used_parts or [])
            subtitle = f"{step_prefix}{summary} · 0 to skip · MiB/GiB/TiB"
        else:
            subtitle = f"{step_prefix}Units: KiB/MiB/GiB/TiB (plain = GiB); 0 to skip"
        if hi is not None:
            subtitle += f" · Max {format_size(hi)}"
        return cls._ask_number(
            "Swap size (MiB/GiB/TiB)", default, lo=0, lo_inclusive=True,
            hi=hi, hi_inclusive=hi_inclusive, subtitle=subtitle, back=back)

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

    @classmethod
    def run(cls):
        st = InstallState
        if not st.disk or not st.firmware or not st.bootloader:
            return fail("Prerequisite", ["Run 'Select Disk, Firmware & Bootloader' first"])
        disk = st.disk
        firmware = st.firmware
        bootloader = st.bootloader
        qdisk = _q(disk)

        mode_rows = [
            ("Clean install", "Wipe everything and install a fresh system"),
            ("Reinstall (keep /home)", "Keep /home; recreate boot, swap and root"),
        ]
        midx = Picker.choose("Select installation mode", mode_rows,
                             initial=min(cls._last_mode_idx, 1),
                             subtitle=f"Target disk: {disk} · {firmware.upper()} · {bootloader}")
        if not isinstance(midx, int):
            return CANCELLED
        cls._last_mode_idx = midx
        mode = "clean" if midx == 0 else "reinstall"

        home_num = ""
        if mode == "reinstall":
            home_dev = Shell.capture('blkid -L "HOME" 2>/dev/null').strip()
            if home_dev:
                m = re.search(r"(\d+)$", home_dev)
                home_num = m.group(1) if m else ""
                if not home_num:
                    return fail("Reinstall (keep /home)", [
                        f"Cannot parse /home partition number: {home_dev}"])
            else:
                listing = Shell.capture(
                    f"lsblk {qdisk} -o NAME,SIZE,FSTYPE,LABEL,MOUNTPOINT 2>/dev/null")
                notice("Existing Partitions", [
                    "Could not auto-detect the /home partition via LABEL=HOME.",
                    "Enter the partition number of your existing /home (e.g. 4).",
                    "",
                    *listing.splitlines(),
                ])
                hint = ""
                while True:
                    raw = Picker.prompt("Enter /home partition number",
                                        initial="", notice=hint,
                                        subtitle=f"Disk: {disk}")
                    if raw is None:
                        return CANCELLED
                    raw = raw.strip()
                    if raw.isdigit() and os.path.exists(part_dev(disk, raw)):
                        home_num = raw
                        break
                    hint = f"⚠️  Partition does not exist: {part_dev(disk, raw)}"

        dest_desc = ("ALL data on this disk will be DESTROYED"
                     if mode == "clean"
                     else "boot, swap and root will be recreated; /home will be preserved")
        if not confirm("Proceed with destructive operations?",
                       f"Target disk: {disk} · {dest_desc}"):
            return CANCELLED

        label = Shell.capture(f"blkid -s PTTYPE -o value {qdisk} 2>/dev/null").strip()
        if label != "gpt":
            if mode == "reinstall":
                return fail("GPT Partition Table", [
                    f"Current label: {label or '(none)'}",
                    "Reinstall (keep /home) requires an existing GPT table"])
            ok, out = Shell.quiet(f"parted -s {qdisk} mklabel gpt")
            if not ok:
                return fail("GPT Partition Table", [f"Failed to create GPT: {Shell.brief(out)}"])

        st.boot_gb = 1.0
        st.swap_gb = 0.0
        st.format_home = True
        st.swap_part = ""

        partition_cmds = []

        if mode == "clean":
            ok, out = Shell.quiet(f"blockdev --getsize64 {qdisk}")
            if not ok or not out.strip().isdigit():
                return fail("Disk Info", [f"Cannot read disk size: {Shell.brief(out)}"])
            disk_gib = int(out.strip()) / 1073741824
            usable_gib = max(0.0, disk_gib - PARTITION_RESERVE_GIB)

            split_rows = [
                ("Auto 2:7 ratio", "root:home = 2:7 (default)"),
                ("Semi-manual", "Specify root and swap; home takes the rest"),
                ("Fully manual", "Specify boot, root, home and swap sizes"),
            ]
            sidx = Picker.choose("Partition sizing", split_rows,
                                 initial=min(cls._last_split_idx, 2),
                                 subtitle=f"Disk size: {format_size(disk_gib)} · usable: {format_size(usable_gib)}")
            if not isinstance(sidx, int):
                return CANCELLED
            cls._last_split_idx = sidx
            split = sidx + 1  # 1=auto, 2=semi, 3=manual

            boot_gb = 1.0
            swap_gb = 0.0
            root_gb = 0.0
            home_gb = 0.0
            remain = 0.0

            if split == 1:
                swap_gb = cls._ask_swap(total_gib=disk_gib,
                                        used_parts=[("Boot", boot_gb)])
                if swap_gb is None:
                    return CANCELLED
                st.swap_gb = swap_gb
                remain = usable_gib - boot_gb - swap_gb
                if remain <= 1:
                    return fail("Insufficient Disk Space", [
                        f"Total: {format_size(disk_gib)}, remaining: {format_size(remain)}"])
                root_gb = remain * 2 / 9
                home_gb = remain * 7 / 9
            elif split == 2:
                root_gb = None
                swap_gb = None
                step = 0
                while step < 2:
                    if step == 0:
                        root_max = usable_gib - boot_gb
                        default = root_gb if root_gb is not None and 0 < root_gb < root_max else None
                        value = cls._ask_number(
                            "Root partition size (MiB/GiB/TiB)", default, lo=0, hi=root_max,
                            subtitle=(f"Step 1/2 · {cls._parts_summary(disk_gib, [('Boot', boot_gb)])}"))
                        if value is None:
                            return CANCELLED
                        root_gb = value
                        step = 1
                    else:
                        after_root = usable_gib - boot_gb - root_gb
                        if swap_gb is not None and 0 <= swap_gb < after_root:
                            default_swap = swap_gb
                        else:
                            default_swap = min(1.0, after_root / 2)
                        value = cls._ask_swap(
                            total_gib=disk_gib,
                            used_parts=[("Boot", boot_gb), ("Root", root_gb)],
                            step_prefix="Step 2/2 · ", hi=after_root,
                            hi_inclusive=False, default=default_swap, back=True)
                        if value is None:
                            step = 0
                            continue
                        swap_gb = value
                        home_gb = after_root - swap_gb
                        st.swap_gb = swap_gb
                        step = 2
            else:
                boot_gb = 1.0
                root_gb = None
                home_gb = None
                swap_gb = None
                step = 0
                while step < 4:
                    if step == 0:
                        value = cls._ask_number(
                            "Boot partition size (MiB/GiB/TiB)", boot_gb,
                            lo=0.5, lo_inclusive=True, hi=usable_gib,
                            subtitle=(f"Step 1/4 · {cls._parts_summary(disk_gib, [])} "
                                      "· min 512 MiB"))
                        if value is None:
                            return CANCELLED
                        boot_gb = value
                        step = 1
                    elif step == 1:
                        remain1 = usable_gib - boot_gb
                        default = root_gb if root_gb is not None and 0 < root_gb < remain1 else None
                        value = cls._ask_number(
                            "Root partition size (MiB/GiB/TiB)", default,
                            lo=0, hi=remain1, back=True,
                            subtitle=(f"Step 2/4 · {cls._parts_summary(disk_gib, [('Boot', boot_gb)])}"))
                        if value is None:
                            step = 0
                            continue
                        root_gb = value
                        step = 2
                    elif step == 2:
                        remain2 = usable_gib - boot_gb - root_gb
                        default = home_gb if home_gb is not None and 0 < home_gb < remain2 else None
                        value = cls._ask_number(
                            "Home partition size (MiB/GiB/TiB)", default,
                            lo=0, hi=remain2, back=True,
                            subtitle=(f"Step 3/4 · {cls._parts_summary(disk_gib, [('Boot', boot_gb), ('Root', root_gb)])}"))
                        if value is None:
                            step = 1
                            continue
                        home_gb = value
                        step = 3
                    else:
                        remain3 = usable_gib - boot_gb - root_gb - home_gb
                        if swap_gb is not None and 0 <= swap_gb <= remain3:
                            default_swap = swap_gb
                        else:
                            default_swap = min(1.0, remain3)
                        value = cls._ask_swap(
                            total_gib=disk_gib,
                            used_parts=[("Boot", boot_gb), ("Root", root_gb),
                                        ("Home", home_gb)],
                            step_prefix="Step 4/4 · ", hi=remain3, hi_inclusive=True,
                            default=default_swap, back=True)
                        if value is None:
                            step = 2
                            continue
                        swap_gb = value
                        st.swap_gb = swap_gb
                        step = 4

            st.root_gb = root_gb
            st.home_gb = home_gb
            st.boot_gb = boot_gb

            allocated = boot_gb + swap_gb + root_gb + home_gb
            notice("Partition Layout", [
                f"Total: {format_size(disk_gib)}",
                f"Boot: {format_size(boot_gb)} · Root: {format_size(root_gb)}",
                f"Home: {format_size(home_gb)} · Swap: {format_size(swap_gb)}",
                cls._progress_summary(disk_gib, allocated),
                "",
                "⚠️  Next the disk will be wiped and repartitioned",
            ])

            if root_gb < MIN_ROOT:
                return fail("Root Partition Too Small", [
                    f"Root: {format_size(root_gb)} < minimum {format_size(MIN_ROOT)}",
                    "Dual kernels (zen+lts) + base-devel + packages + pacman cache need at least 10 GiB."])

            partition_cmds = [f"sgdisk -Z {qdisk}"]
            if firmware == "uefi":
                partition_cmds.append(
                    f"sgdisk -n 1:0:+{sgdisk_size(boot_gb)} -t 1:ef00 -c 1:\"EFI\" {qdisk}")
                idx = 1
            else:
                partition_cmds.append(
                    f"sgdisk -n 1:0:+2M -t 1:ef02 -c 1:\"BIOS_BOOT\" {qdisk}")
                partition_cmds.append(
                    f"sgdisk -n 2:0:+{sgdisk_size(boot_gb)} -t 2:8300 -c 2:\"BOOT\" {qdisk}")
                idx = 2
            idx += 1
            root_num = idx
            partition_cmds.append(
                f"sgdisk -n {idx}:0:+{sgdisk_size(root_gb)} -t {idx}:8300 -c {idx}:\"ROOT\" {qdisk}")
            idx += 1
            home_num_new = idx
            partition_cmds.append(
                f"sgdisk -n {idx}:0:+{sgdisk_size(home_gb)} -t {idx}:8300 -c {idx}:\"HOME\" {qdisk}")
            swap_num = None
            if swap_gb > 0:
                idx += 1
                swap_num = idx
                partition_cmds.append(
                    f"sgdisk -n {idx}:0:+{sgdisk_size(swap_gb)} -t {idx}:8200 -c {idx}:\"SWAP\" {qdisk}")

            ok = TaskView.run("Disk Setup · Create Partitions", [
                ("Wipe disk and create GPT partitions",
                 lambda: Shell.quiet(" && ".join(partition_cmds))),
                ("Sync partitions", lambda: cls._sync_partitions(disk)),
            ])
            if not ok:
                Status.set("❌ Partition creation failed")
                return False

            st.boot_part = part_dev(disk, 1 if firmware == "uefi" else 2)
            st.root_part = part_dev(disk, root_num)
            st.home_part = part_dev(disk, home_num_new)
            st.swap_part = part_dev(disk, swap_num) if swap_num else ""
            st.home_num = str(home_num_new)
            st.format_home = True
        else:
            # ── Reinstall: preserve /home sector range, recreate boot/swap/root ──
            boot_gb = st.boot_gb or 1.0

            info = Shell.capture(f"sgdisk -i {_q(home_num)} {qdisk} 2>/dev/null")
            m_start = re.search(r"^First sector:\s*(\d+)", info, re.MULTILINE)
            if not m_start:
                return fail("Reinstall (keep /home)", [
                    f"Cannot read first sector of /home partition #{home_num}"])
            home_start = int(m_start.group(1))
            avail_gib = home_start * 512 / 1073741824

            swap_gb = None
            root_gb = None
            step = 0
            while step < 2:
                if step == 0:
                    default_swap = swap_gb if swap_gb is not None else 1.0
                    value = cls._ask_swap(
                        total_gib=avail_gib, used_parts=[("Boot", boot_gb)],
                        step_prefix="Step 1/2 · ", default=default_swap)
                    if value is None:
                        return CANCELLED
                    swap_gb = value
                    st.swap_gb = swap_gb
                    max_root = avail_gib - boot_gb - swap_gb
                    if max_root <= 1:
                        return fail("Not Enough Space", [
                            f"Available before /home: {format_size(avail_gib)}"])
                    step = 1
                else:
                    root_rows = [
                        (f"Use all available: {format_size(max_root)}", "default"),
                        ("Manual", "Specify root size"),
                    ]
                    parts_summary = cls._parts_summary(
                        avail_gib, [("Boot", boot_gb), ("Swap", swap_gb)])
                    ridx = Picker.choose(
                        "Root size (home is preserved)", root_rows, initial=0,
                        subtitle=f"Step 2/2 · {parts_summary}")
                    if not isinstance(ridx, int):
                        step = 0
                        continue
                    if ridx == 1:
                        default_root = root_gb if root_gb is not None and 0 < root_gb <= max_root else max_root
                        value = cls._ask_number(
                            "Root partition size (MiB/GiB/TiB)", default_root,
                            lo=0, hi=max_root, hi_inclusive=True, back=True,
                            subtitle=f"Step 2/2 · {parts_summary}")
                        if value is None:
                            continue
                        root_gb = value
                    else:
                        root_gb = max_root
                    if root_gb < MIN_ROOT:
                        return fail("Root Partition Too Small", [
                            f"Root: {format_size(root_gb)} < minimum {format_size(MIN_ROOT)}",
                            "Dual kernels (zen+lts) + base-devel + packages need at least 10 GiB."])
                    step = 2

            m_end = re.search(r"^Last sector:\s*(\d+)", info, re.MULTILINE)
            if not m_end:
                return fail("Reinstall (keep /home)", [
                    f"Cannot read last sector of /home partition #{home_num}"])
            home_end = int(m_end.group(1))
            needed = boot_gb + swap_gb + root_gb
            if avail_gib < needed:
                return fail("Not Enough Space", [
                    f"Need {format_size(needed)}, available {format_size(avail_gib)}"])

            notice("Partition Layout", [
                f"Available before /home: {format_size(avail_gib)}",
                f"Boot: {format_size(boot_gb)} · Root: {format_size(root_gb)}",
                f"/home preserved · Swap: {format_size(swap_gb)}",
                cls._progress_summary(avail_gib, needed),
            ])

            st.root_gb = root_gb
            st.boot_gb = boot_gb

            def sectors(gib):
                return int(gib * 1024 ** 3 // 512)

            cmds = [f"sgdisk -Z {qdisk}"]
            cur = 2048
            part_num = 0
            boot_sec = sectors(boot_gb)
            boot_end = cur + boot_sec - 1
            if firmware == "uefi":
                part_num = 1
                cmds.append(f"sgdisk -n {part_num}:{cur}:{boot_end} -t {part_num}:ef00 "
                            f"-c {part_num}:\"EFI\" {qdisk}")
                boot_num = part_num
            else:
                bios_end = cur + 4096 - 1
                cmds.append(f"sgdisk -n 1:{cur}:{bios_end} -t 1:ef02 -c 1:\"BIOS_BOOT\" {qdisk}")
                cur = bios_end + 1
                boot_sec = sectors(boot_gb)
                boot_end = cur + boot_sec - 1
                cmds.append(f"sgdisk -n 2:{cur}:{boot_end} -t 2:8300 -c 2:\"BOOT\" {qdisk}")
                part_num = 2
                boot_num = 2

            cur = boot_end + 1
            swap_num = None
            if swap_gb > 0:
                swap_sec = sectors(swap_gb)
                swap_end = cur + swap_sec - 1
                part_num += 1
                cmds.append(f"sgdisk -n {part_num}:{cur}:{swap_end} -t {part_num}:8200 "
                            f"-c {part_num}:\"SWAP\" {qdisk}")
                swap_num = part_num
                cur = swap_end + 1

            part_num += 1
            root_num = part_num
            root_end = home_start - 1
            cmds.append(f"sgdisk -n {part_num}:{cur}:{root_end} -t {part_num}:8300 "
                        f"-c {part_num}:\"ROOT\" {qdisk}")

            part_num += 1
            cmds.append(f"sgdisk -n {part_num}:{home_start}:{home_end} -t {part_num}:8300 "
                        f"-c {part_num}:\"HOME\" {qdisk}")
            home_num_new = part_num

            ok = TaskView.run("Disk Setup · Repartition (keep /home)", [
                ("Wipe and recreate boot/swap/root",
                 lambda: Shell.quiet(" && ".join(cmds))),
                ("Sync partitions", lambda: cls._sync_partitions(disk)),
            ])
            if not ok:
                Status.set("❌ Repartition failed")
                return False

            st.boot_part = part_dev(disk, boot_num)
            st.swap_part = part_dev(disk, swap_num) if swap_num else ""
            st.root_part = part_dev(disk, root_num)
            st.home_part = part_dev(disk, home_num_new)
            st.home_num = str(home_num_new)
            st.format_home = False

        st.mode = mode

        # ── Show partition layout ──
        lines = ["Device       Size        FS          Subvol     Mount",
                 "──────────── ─────────── ─────────── ────────── ─────────────"]
        rows = [
            (st.boot_part, "FAT32", "—", "/mnt/boot"),
            (st.root_part, "btrfs", "@", "/mnt"),
            (st.home_part, "btrfs", "@home", "/mnt/home"),
        ]
        if st.swap_part:
            rows.append((st.swap_part, "swap", "—", "[SWAP]"))
        for dev, fs, subvol, mnt in rows:
            size = Shell.capture(f"lsblk -ndo SIZE {_q(dev)} 2>/dev/null").strip()
            lines.append(f"{dev:<12} {size:<11} {fs:<11} {subvol:<10} {mnt}")
        notice("Partition Layout", lines)

        # ── Format, create subvolumes and mount ──
        def format_all():
            tasks = []
            tasks.append(("boot (FAT32)", f"mkfs.fat -F32 -n EFI {_q(st.boot_part)}"))
            if st.swap_part:
                tasks.append(("swap", f"mkswap -L SWAP {_q(st.swap_part)}"))
            tasks.append(("root (btrfs)", f"mkfs.btrfs -f -L ROOT {_q(st.root_part)}"))
            if st.format_home:
                tasks.append(("home (btrfs)", f"mkfs.btrfs -f -L HOME {_q(st.home_part)}"))
            if len(tasks) > 1:
                return Shell.parallel(tasks)
            return Shell.quiet(tasks[0][1])

        def create_subvolumes():
            cmds = [
                "mnt_tmp=$(mktemp -d); "
                f"mount {_q(st.root_part)} \"$mnt_tmp\" && "
                "{ btrfs subvolume create \"$mnt_tmp/@\" 2>/dev/null || true; "
                "umount \"$mnt_tmp\"; }; rmdir \"$mnt_tmp\" 2>/dev/null || true"
            ]
            if st.format_home:
                cmds.append(
                    "mnt_tmp=$(mktemp -d); "
                    f"mount {_q(st.home_part)} \"$mnt_tmp\" && "
                    "{ btrfs subvolume create \"$mnt_tmp/@home\" 2>/dev/null || true; "
                    "umount \"$mnt_tmp\"; }; rmdir \"$mnt_tmp\" 2>/dev/null || true")
            if len(cmds) > 1:
                return Shell.parallel([(str(i), c) for i, c in enumerate(cmds)])
            return Shell.quiet(cmds[0])

        def mount_root():
            ok_m, out = Shell.quiet(f"mount -o subvol=@ {_q(st.root_part)} {_q(MNT)}")
            if not ok_m:
                Shell.quiet(
                    "mnt_tmp=$(mktemp -d); "
                    f"mount {_q(st.root_part)} \"$mnt_tmp\" && "
                    "{ btrfs subvolume create \"$mnt_tmp/@\" 2>/dev/null || true; "
                    "umount \"$mnt_tmp\"; }; rmdir \"$mnt_tmp\" 2>/dev/null || true")
                ok_m, out = Shell.quiet(
                    f"mount -o subvol=@ {_q(st.root_part)} {_q(MNT)}")
            if not ok_m:
                return False, Shell.brief(out)
            Shell.quiet(f"mkdir -p {_q(MNT + '/boot')} {_q(MNT + '/home')}")
            return True

        def mount_boot():
            return Shell.quiet(f"mount {_q(st.boot_part)} {_q(MNT + '/boot')}")

        def mount_home():
            tmp = tempfile.mkdtemp(prefix="archinstall-home-")
            try:
                ok_tmp, _ = Shell.quiet(f"mount {_q(st.home_part)} {_q(tmp)}")
                if ok_tmp:
                    listing = Shell.capture(f"btrfs subvolume list {_q(tmp)} 2>/dev/null")
                    if "@home" in listing:
                        ok_h, out = Shell.quiet(
                            f"mount -o subvol=@home {_q(st.home_part)} {_q(MNT + '/home')}")
                    else:
                        ok_h, out = Shell.quiet(
                            f"mount {_q(st.home_part)} {_q(MNT + '/home')}")
                    Shell.quiet(f"umount {_q(tmp)}")
                else:
                    ok_h, out = Shell.quiet(
                        f"mount {_q(st.home_part)} {_q(MNT + '/home')}")
                return ok_h, Shell.brief(out)
            finally:
                os.rmdir(tmp)

        tasks = [
            ("Format all partitions (parallel)", format_all),
            ("Create btrfs subvolumes (parallel)", create_subvolumes),
            ("Mount root (@) at /mnt", mount_root),
            ("Mount boot at /mnt/boot", mount_boot),
            ("Mount home at /mnt/home", mount_home),
        ]
        if st.swap_part:
            tasks.append(("Enable swap",
                          lambda: Shell.quiet(f"swapon {_q(st.swap_part)}")))

        ok = TaskView.run("Disk Setup · Format & Mount", tasks)
        Status.set("✅ Partitions formatted and mounted" if ok
                   else "❌ Format or mount failed")
        return ok
