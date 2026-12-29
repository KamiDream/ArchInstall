"""磁盘安装步骤：安装模式、分区、格式化与挂载。"""
import os
import re
import shlex
import tempfile

from ..model import CANCELLED
from ..picker import Picker
from ..shell import Shell
from ..status import Status
from ..taskview import TaskView
from ..state import MNT, MIN_ROOT, InstallState, parse_gb, part_dev
from .common import confirm, fail, notice


def _q(text):
    return shlex.quote(str(text))


class DiskSteps:
    _last_mode_idx = 0
    _last_split_idx = 0

    @staticmethod
    def _ask_number(title, default, lo=None, hi=None, lo_inclusive=False,
                    hi_inclusive=False, subtitle=""):
        """弹出数值输入框并校验范围；返回 float，取消返回 None。"""
        initial = "" if default is None else f"{default:g}"
        hint = ""
        while True:
            value = Picker.prompt(title, initial=initial, subtitle=subtitle, notice=hint)
            if value is None:
                return None
            if value.strip() == "" and default is not None:
                num = float(default)
            else:
                num = parse_gb(value)
            ok = num is not None
            if ok and lo is not None:
                ok = num >= lo if lo_inclusive else num > lo
            if ok and hi is not None:
                ok = num <= hi if hi_inclusive else num < hi
            if ok:
                return num
            hint = f"⚠️  无效数值 / invalid value: {value!r}，请重新输入 / try again"
            initial = value

    @staticmethod
    def _sync_partitions(disk):
        Shell.quiet(f"partprobe {_q(disk)} 2>/dev/null || true; "
                    "udevadm settle 2>/dev/null || sleep 2")
        return True

    @classmethod
    def _ask_swap(cls):
        swap_gb = cls._ask_number(
            "Swap 大小 / Swap size", 1, lo=0, lo_inclusive=True,
            subtitle="单位 GiB（如 1、2；0 表示跳过）/ GiB (e.g. 1, 2; 0 to skip)")
        if swap_gb is None:
            return None
        return swap_gb, f"{swap_gb:g}G"

    @classmethod
    def run(cls):
        st = InstallState
        if not st.disk or not st.firmware or not st.bootloader:
            return fail("前置条件 / Prerequisite", [
                "请先执行「选择磁盘与引导」/ run Select Disk first"])
        disk = st.disk
        firmware = st.firmware
        bootloader = st.bootloader
        qdisk = _q(disk)

        mode_rows = [
            ("全新安装 / Clean install", "擦除全部数据，全新系统 / wipe everything, fresh system"),
            ("保留 /home 重装 / Reinstall", "仅重建 boot+swap+root / keep /home, recreate boot+swap+root"),
        ]
        midx = Picker.choose("选择安装模式 / Select installation mode", mode_rows,
                             initial=min(cls._last_mode_idx, 1),
                             subtitle=f"目标磁盘 / Target disk: {disk} · {firmware.upper()} · {bootloader}")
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
                    return fail("保留 /home 重装", [
                        f"无法解析 /home 分区号 / cannot parse partition number: {home_dev}"])
            else:
                listing = Shell.capture(
                    f"lsblk {qdisk} -o NAME,SIZE,FSTYPE,LABEL,MOUNTPOINT 2>/dev/null")
                notice("现有分区 / Existing partitions", [
                    "未能按 LABEL=HOME 自动识别 /home 分区。",
                    "请输入现有 /home 的分区号（如 4）。",
                    "",
                    *listing.splitlines(),
                ])
                hint = ""
                while True:
                    raw = Picker.prompt("输入 /home 分区号 / Enter /home partition number",
                                        initial="", notice=hint,
                                        subtitle=f"磁盘 / Disk: {disk}")
                    if raw is None:
                        return CANCELLED
                    raw = raw.strip()
                    if raw.isdigit() and os.path.exists(part_dev(disk, raw)):
                        home_num = raw
                        break
                    hint = f"⚠️  分区不存在 / partition does not exist: {part_dev(disk, raw)}"

        dest_desc = ("将擦除该磁盘全部数据 / ALL data will be DESTROYED"
                     if mode == "clean"
                     else "将重建 boot/swap/root，保留 /home / boot, swap, root recreated; /home preserved")
        if not confirm("确认执行破坏性操作？/ Proceed with destructive operations?",
                       f"目标磁盘 / Target disk: {disk} · {dest_desc}"):
            return CANCELLED

        label = Shell.capture(f"blkid -s PTTYPE -o value {qdisk} 2>/dev/null").strip()
        if label != "gpt":
            if mode == "reinstall":
                return fail("GPT 分区表 / GPT table", [
                    f"当前分区表 / current label: {label or '(none)'}",
                    "保留 /home 重装仅支持 GPT 分区表 / reinstall requires an existing GPT table"])
            ok, out = Shell.quiet(f"parted -s {qdisk} mklabel gpt")
            if not ok:
                return fail("GPT 分区表 / GPT table", [f"创建 GPT 失败 / failed: {Shell.brief(out)}"])

        st.boot_size = "3G"
        st.format_home = True
        st.swap_part = ""

        partition_cmds = []
        layout_lines = []

        if mode == "clean":
            ok, out = Shell.quiet(f"blockdev --getsize64 {qdisk}")
            if not ok or not out.strip().isdigit():
                return fail("磁盘信息 / Disk info", [f"无法读取磁盘大小 / cannot read size: {Shell.brief(out)}"])
            disk_gib = int(out.strip()) / 1073741824

            split_rows = [
                ("自动 2:7 比例 / Auto 2:7 ratio", "root:home = 2:7（默认 / default）"),
                ("半手动 / Semi-manual", "指定 root 大小，home 占剩余空间 / specify root, home takes rest"),
                ("全手动 / Fully manual", "分别指定 boot、swap、root、home 大小 / specify all sizes"),
            ]
            sidx = Picker.choose("分区大小策略 / Partition sizing", split_rows,
                                 initial=min(cls._last_split_idx, 2),
                                 subtitle=f"磁盘容量 / Disk size: {disk_gib:.2f} GiB")
            if not isinstance(sidx, int):
                return CANCELLED
            cls._last_split_idx = sidx
            split = sidx + 1  # 1=auto, 2=semi, 3=manual

            boot_gb = 3.0
            swap_gb = 0.0
            swap_size = ""
            root_gb = 0.0
            home_gb = 0.0

            if split != 3:
                answered = cls._ask_swap()
                if answered is None:
                    return CANCELLED
                swap_gb, swap_size = answered
                st.swap_gb = swap_gb
                st.swap_size = swap_size
                remain = disk_gib - boot_gb - swap_gb
                if remain <= 1:
                    return fail("磁盘空间不足 / Insufficient disk space", [
                        f"磁盘总容量 / Total: {disk_gib:.2f}G，剩余 / remaining: {remain:.2f}G"])

            if split == 3:
                boot_gb = cls._ask_number(
                    "Boot 分区大小 / Boot size", 3, lo=0.5, lo_inclusive=True,
                    subtitle="单位 GiB，默认 3，最小 0.5 / GiB, default 3, min 0.5")
                if boot_gb is None:
                    return CANCELLED
                answered = cls._ask_swap()
                if answered is None:
                    return CANCELLED
                swap_gb, swap_size = answered
                st.swap_gb = swap_gb
                st.swap_size = swap_size
                used = boot_gb + swap_gb
                remain_manual = disk_gib - used
                if remain_manual <= 1:
                    return fail("磁盘空间不足 / Insufficient disk space", [
                        f"root+home 剩余空间不足 / remaining: {remain_manual:.2f}G"])
                root_gb = cls._ask_number(
                    "Root 分区大小 / Root size", None, lo=0, hi=remain_manual,
                    subtitle=f"可用 / available: {remain_manual:.2f}G")
                if root_gb is None:
                    return CANCELLED
                home_gb = remain_manual - root_gb
                if home_gb <= 0:
                    return fail("磁盘空间不足 / Insufficient disk space", [
                        "没有剩余空间给 home / no space left for home"])
                st.boot_size = f"{boot_gb:g}G"
                st.swap_size = swap_size
            elif split == 2:
                root_gb = cls._ask_number(
                    "Root 分区大小 / Root size", None, lo=0, hi=remain,
                    subtitle=f"可用 / available: {remain:.2f}G")
                if root_gb is None:
                    return CANCELLED
                home_gb = remain - root_gb
            else:
                root_gb = remain * 2 / 9
                home_gb = remain * 7 / 9

            st.root_gb = root_gb
            st.home_gb = home_gb
            st.boot_gb = boot_gb

            layout_lines = [
                f"总容量 / Total: {disk_gib:.2f}G",
                f"Boot: {st.boot_size} · Swap: {st.swap_size or '0G'}",
                f"Root: {root_gb:.2f}G · Home: {home_gb:.2f}G",
                "",
                "⚠️  下一步将擦除并重新分区 / next the disk will be wiped and repartitioned",
            ]
            notice("分区方案 / Partition Layout", layout_lines)

            if root_gb < MIN_ROOT:
                return fail("Root 分区过小 / Root partition too small", [
                    f"Root: {root_gb:.2f}G < 最小 / minimum {MIN_ROOT:g}G",
                    "双内核 (zen+lts) + base-devel + 软件包 + pacman 缓存至少需要 10G。",
                    "Dual kernel (zen+lts) + base-devel + packages + pacman cache need at least 10G."])

            partition_cmds = [f"sgdisk -Z {qdisk}"]
            if firmware == "uefi":
                partition_cmds.append(
                    f"sgdisk -n 1:0:+{st.boot_size} -t 1:ef00 -c 1:\"EFI\" {qdisk}")
                idx = 1
            else:
                partition_cmds.append(
                    f"sgdisk -n 1:0:+2M -t 1:ef02 -c 1:\"BIOS_BOOT\" {qdisk}")
                partition_cmds.append(
                    f"sgdisk -n 2:0:+{st.boot_size} -t 2:8300 -c 2:\"BOOT\" {qdisk}")
                idx = 2
            idx += 1
            root_num = idx
            partition_cmds.append(
                f"sgdisk -n {idx}:0:+{root_gb:g}G -t {idx}:8300 -c {idx}:\"ROOT\" {qdisk}")
            idx += 1
            home_num_new = idx
            partition_cmds.append(
                f"sgdisk -n {idx}:0:+{home_gb:g}G -t {idx}:8300 -c {idx}:\"HOME\" {qdisk}")
            swap_num = None
            if swap_gb > 0:
                idx += 1
                swap_num = idx
                partition_cmds.append(
                    f"sgdisk -n {idx}:0:+{st.swap_size} -t {idx}:8200 -c {idx}:\"SWAP\" {qdisk}")

            ok = TaskView.run("磁盘安装 · 创建分区 / Create Partitions", [
                ("擦除并创建 GPT 分区 / wipe and create partitions",
                 lambda: Shell.quiet(" && ".join(partition_cmds))),
                ("同步分区表 / sync partitions", lambda: cls._sync_partitions(disk)),
            ])
            if not ok:
                Status.set("❌ 创建分区失败 / partition creation failed")
                return False

            st.boot_part = part_dev(disk, 1 if firmware == "uefi" else 2)
            st.root_part = part_dev(disk, root_num)
            st.home_part = part_dev(disk, home_num_new)
            st.swap_part = part_dev(disk, swap_num) if swap_num else ""
            st.home_num = str(home_num_new)
            st.format_home = True
        else:
            # ── Reinstall：保留 /home 扇区范围，重排 boot/swap/root ──
            answered = cls._ask_swap()
            if answered is None:
                return CANCELLED
            swap_gb, swap_size = answered
            st.swap_gb = swap_gb
            st.swap_size = swap_size
            boot_gb = parse_gb(st.boot_size) or 3.0

            info = Shell.capture(f"sgdisk -i {_q(home_num)} {qdisk} 2>/dev/null")
            m_start = re.search(r"^First sector:\s*(\d+)", info, re.MULTILINE)
            if not m_start:
                return fail("保留 /home 重装", [
                    f"无法读取 /home 分区 #{home_num} 的起始扇区 / cannot read first sector"])
            home_start = int(m_start.group(1))
            avail_gib = home_start * 512 / 1073741824
            max_root = avail_gib - boot_gb - swap_gb
            if max_root <= 1:
                return fail("空间不足 / Not enough space", [
                    f"/home 之前可用空间 / available before /home: {avail_gib:.2f}G"])

            root_rows = [
                (f"使用全部可用空间 / Use all available: {max_root:.2f}G",
                 "默认 / default"),
                ("手动 / Manual", "指定 root 大小 / specify root size"),
            ]
            ridx = Picker.choose("/home 前 Root 大小 / Root size (home is preserved)",
                                 root_rows, initial=0,
                                 subtitle=f"/home 前可用 / available before /home: {avail_gib:.2f}G")
            if not isinstance(ridx, int):
                return CANCELLED
            if ridx == 1:
                root_gb = cls._ask_number(
                    "Root 分区大小 / Root size", max_root, lo=0, hi=max_root,
                    hi_inclusive=True, subtitle=f"最大 / max: {max_root:.2f}G")
                if root_gb is None:
                    return CANCELLED
            else:
                root_gb = max_root
            if root_gb < MIN_ROOT:
                return fail("Root 分区过小 / Root partition too small", [
                    f"Root: {root_gb:.2f}G < 最小 / minimum {MIN_ROOT:g}G",
                    "双内核 (zen+lts) + base-devel + 软件包至少需要 10G。"])

            m_end = re.search(r"^Last sector:\s*(\d+)", info, re.MULTILINE)
            if not m_end:
                return fail("保留 /home 重装", [
                    f"无法读取 /home 分区 #{home_num} 的结束扇区 / cannot read last sector"])
            home_end = int(m_end.group(1))
            needed = boot_gb + swap_gb + root_gb
            if avail_gib < needed:
                return fail("空间不足 / Not enough space", [
                    f"需要 / Need {needed:.2f}G，可用 / available {avail_gib:.2f}G"])

            notice("分区方案 / Partition Layout", [
                f"/home 前可用 / Available before /home: {avail_gib:.2f}G",
                f"Boot: {st.boot_size} · Swap: {st.swap_size}",
                f"Root: {root_gb:.2f}G（{root_gb:.2f}G）· /home 保留 / preserved",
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

            ok = TaskView.run("磁盘安装 · 重分区 / Repartition (keep /home)", [
                ("擦除并重建 boot/swap/root / wipe and recreate boot/swap/root",
                 lambda: Shell.quiet(" && ".join(cmds))),
                ("同步分区表 / sync partitions", lambda: cls._sync_partitions(disk)),
            ])
            if not ok:
                Status.set("❌ 重分区失败 / repartition failed")
                return False

            st.boot_part = part_dev(disk, boot_num)
            st.swap_part = part_dev(disk, swap_num) if swap_num else ""
            st.root_part = part_dev(disk, root_num)
            st.home_part = part_dev(disk, home_num_new)
            st.home_num = str(home_num_new)
            st.format_home = False

        st.mode = mode

        # ── 展示分区布局 ──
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
        notice("分区布局 / Partition Layout", lines)

        # ── 格式化、创建子卷、挂载 ──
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
            ("格式化全部分区（并行）/ format partitions (parallel)", format_all),
            ("创建 btrfs 子卷（并行）/ create btrfs subvolumes", create_subvolumes),
            ("挂载 root (@) 到 /mnt / mount root", mount_root),
            ("挂载 boot 到 /mnt/boot / mount boot", mount_boot),
            ("挂载 home 到 /mnt/home / mount home", mount_home),
        ]
        if st.swap_part:
            tasks.append(("启用 swap / enable swap",
                          lambda: Shell.quiet(f"swapon {_q(st.swap_part)}")))

        ok = TaskView.run("磁盘安装 · 格式化与挂载 / Format & Mount", tasks)
        Status.set("✅ 分区、格式化并挂载完成 / partitions formatted and mounted" if ok
                   else "❌ 格式化或挂载失败 / format or mount failed")
        return ok
