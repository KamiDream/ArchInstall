"""System setup steps: base install, hostname, bootloader and services."""
import os
import re
import shlex

from ..model import CANCELLED
from ..picker import Picker
from ..shell import Shell
from ..status import Status
from ..taskview import TaskView
from ..state import MNT, InstallState
from .common import configure_mkinitcpio_btrfs, fail

MIRRORS = """## China Arch Linux Mirrors (direct write, no network request)
## pacman will try servers in order; failed ones are skipped automatically

Server = https://mirrors.tuna.tsinghua.edu.cn/archlinux/$repo/os/$arch
Server = https://mirrors.ustc.edu.cn/archlinux/$repo/os/$arch
Server = https://mirrors.aliyun.com/archlinux/$repo/os/$arch
Server = https://mirrors.163.com/archlinux/$repo/os/$arch
Server = https://mirrors.zju.edu.cn/archlinux/$repo/os/$arch
Server = https://mirrors.sjtug.sjtu.edu.cn/archlinux/$repo/os/$arch
Server = https://mirrors.nju.edu.cn/archlinux/$repo/os/$arch
Server = https://mirrors.hit.edu.cn/archlinux/$repo/os/$arch
Server = https://mirrors.bfsu.edu.cn/archlinux/$repo/os/$arch
Server = https://mirrors.neusoft.edu.cn/archlinux/$repo/os/$arch
Server = https://mirrors.cqu.edu.cn/archlinux/$repo/os/$arch
Server = https://mirrors.xjtu.edu.cn/archlinux/$repo/os/$arch
"""


def _q(text):
    return shlex.quote(str(text))


def _enable_parallel_downloads(conf):
    cmd = (f"if grep -q '^ParallelDownloads' {_q(conf)} 2>/dev/null; then "
           f"sed -i 's/^ParallelDownloads.*/ParallelDownloads = 5/' {_q(conf)}; "
           f"else sed -i '/^\\[options\\]/a ParallelDownloads = 5' {_q(conf)}; fi")
    return Shell.quiet(cmd)


def _uuid(dev, tag="UUID"):
    return Shell.capture(f"blkid -s {tag} -o value {_q(dev)} 2>/dev/null").strip()


class SystemSteps:
    KERNEL_OPTIONS = [
        ("linux", "Mainline kernel"),
        ("linux-zen", "Zen kernel"),
        ("linux-lts", "LTS kernel"),
        ("linux-hardened", "Hardened kernel"),
    ]

    @staticmethod
    def select_kernels():
        st = InstallState
        current = list(st.kernels or ("linux-zen", "linux-lts"))
        preselected = {i for i, (name, _desc) in enumerate(SystemSteps.KERNEL_OPTIONS)
                       if name in current}
        result = Picker.choose(
            "Select kernel(s) to install", SystemSteps.KERNEL_OPTIONS,
            subtitle="Space toggle · Enter confirm · at least one kernel",
            multi=True, preselected=preselected)
        if not isinstance(result, list):
            return CANCELLED
        chosen = [SystemSteps.KERNEL_OPTIONS[i][0] for i in result]
        if not chosen:
            return CANCELLED
        st.kernels = chosen
        Status.set(f"✅ Kernels selected: {', '.join(chosen)}")
        return True

    @staticmethod
    def _kernel_list():
        kernels = []
        boot = MNT + "/boot"
        if os.path.isdir(boot):
            for name in os.listdir(boot):
                if name.startswith("vmlinuz-linux"):
                    kernels.append(name[len("vmlinuz-"):])
        if not kernels:
            kernels = list(InstallState.kernels or ("linux-zen", "linux-lts"))
        order = {"linux-zen": 0, "linux-lts": 1, "linux": 2}
        kernels.sort(key=lambda k: (order.get(k, 99), k))
        return kernels

    @staticmethod
    def _entry_name(kernel):
        if kernel == "linux-zen":
            return "arch-zen"
        if kernel == "linux-lts":
            return "arch-lts"
        if kernel == "linux":
            return "arch"
        return "arch-" + kernel.removeprefix("linux-")

    @classmethod
    def _verify_boot_files(cls):
        kernels = cls._kernel_list()
        if not kernels:
            return False, "no kernels found in /boot"
        missing = []
        for kernel in kernels:
            for name in (f"vmlinuz-{kernel}", f"initramfs-{kernel}.img"):
                if not os.path.exists(f"{MNT}/boot/{name}"):
                    missing.append(name)
        if missing:
            return False, "missing: " + ", ".join(missing)
        for kernel in kernels:
            image = f"/boot/initramfs-{kernel}.img"
            if not Shell.ok(
                    f"arch-chroot {_q(MNT)} lsinitcpio {_q(image)} 2>/dev/null "
                    "| grep -q btrfs"):
                return False, f"initramfs-{kernel}.img lacks btrfs module"
        return True

    @staticmethod
    def base_install():
        st = InstallState
        if not st.root_part or not st.boot_part or not st.home_part:
            return fail("Prerequisite", ["Run 'Install & Partition' first"])
        if not Shell.ok(f"mountpoint -q {_q(MNT)}"):
            return fail("Prerequisite", [
                f"{MNT} is not mounted — complete 'Install & Partition' first"])

        bootloader = st.bootloader
        firmware = st.firmware
        kernels = list(st.kernels or ("linux-zen", "linux-lts"))
        kernel_packages = []
        for kernel in kernels:
            kernel_packages.extend([kernel, f"{kernel}-headers"])
        pkg_base = ("base base-devel " + " ".join(kernel_packages) +
                    " linux-firmware dosfstools btrfs-progs")
        pkg_extra = ("networkmanager bluez bluez-utils cups cups-filters cups-pk-helper "
                     "ghostscript pipewire pipewire-pulse wireplumber alsa-utils")
        if bootloader == "grub":
            pkg_boot = "grub efibootmgr" if firmware == "uefi" else "grub"
        else:
            pkg_boot = "efibootmgr"
        packages = f"{pkg_base} {pkg_extra} {pkg_boot}"

        def write_mirrors():
            try:
                Shell.write_file("/etc/pacman.d/mirrorlist", MIRRORS)
                return True
            except OSError as exc:
                return False, str(exc)[:60]

        def check_space():
            raw = Shell.capture(f"df --output=avail {_q(MNT)} 2>/dev/null | tail -1").strip()
            if raw.isdigit() and int(raw) < 10000000:
                return False, "less than 10GB free on root"
            return True

        def pacstrap():
            return Shell.quiet(f"pacstrap -K {_q(MNT)} {packages}")

        def copy_mirrors():
            Shell.quiet(f"cp /etc/pacman.d/mirrorlist {_q(MNT + '/etc/pacman.d/mirrorlist')} "
                        "2>/dev/null || true")
            return True

        def parallel_target():
            return _enable_parallel_downloads(MNT + "/etc/pacman.conf")

        def write_fstab():
            root_uuid = _uuid(st.root_part)
            home_uuid = _uuid(st.home_part)
            boot_uuid = _uuid(st.boot_part)
            swap_uuid = _uuid(st.swap_part) if st.swap_part else ""
            if not root_uuid or not home_uuid or not boot_uuid:
                return False, "cannot read partition UUID"
            if st.swap_part and not swap_uuid:
                return False, "cannot read swap UUID"
            lines = [
                "# /etc/fstab: static file system information",
                "# Generated by archinstall.py",
                "",
                f"UUID={root_uuid}  /        btrfs  rw,noatime,subvol=@      0 0",
                f"UUID={home_uuid}  /home    btrfs  rw,noatime,subvol=@home  0 0",
                "UUID={}  /boot    vfat   rw,noatime,fmask=0022,dmask=0022       0 2".format(boot_uuid),
            ]
            if st.swap_part:
                lines.append(
                    f"UUID={swap_uuid}  swap     swap   defaults                               0 0")
            try:
                Shell.write_file(MNT + "/etc/fstab", "\n".join(lines) + "\n")
                return True
            except OSError as exc:
                return False, str(exc)[:60]

        def write_vconsole():
            try:
                Shell.write_file(MNT + "/etc/vconsole.conf", "KEYMAP=us\n")
                return True
            except OSError as exc:
                return False, str(exc)[:60]

        def set_timezone():
            return Shell.quiet(
                f"arch-chroot {_q(MNT)} ln -sf /usr/share/zoneinfo/Asia/Shanghai /etc/localtime "
                f"&& arch-chroot {_q(MNT)} hwclock --systohc")

        def set_locale():
            cmd = (f"sed -i 's/^#en_US.UTF-8/en_US.UTF-8/' {_q(MNT + '/etc/locale.gen')} "
                   f"&& arch-chroot {_q(MNT)} locale-gen")
            ok, out = Shell.quiet(cmd)
            if not ok:
                return False, Shell.brief(out)
            try:
                Shell.write_file(MNT + "/etc/locale.conf", "LANG=en_US.UTF-8\n")
                return True
            except OSError as exc:
                return False, str(exc)[:60]

        def configure_mkinitcpio():
            return configure_mkinitcpio_btrfs(MNT)

        def regenerate_initramfs():
            return Shell.quiet(f"arch-chroot {_q(MNT)} mkinitcpio -P")

        def verify_boot_files():
            return SystemSteps._verify_boot_files()

        ok = TaskView.run("System Setup · Install Base System", [
            ("Write domestic mirrors (12)", write_mirrors),
            ("Enable ParallelDownloads = 5",
             lambda: _enable_parallel_downloads("/etc/pacman.conf")),
            ("Check free disk space", check_space),
            (f"pacstrap base system ({bootloader})", pacstrap),
            ("Copy mirrorlist to target", copy_mirrors),
            ("Enable ParallelDownloads in target", parallel_target),
            ("Configure mkinitcpio (btrfs)", configure_mkinitcpio),
            ("Regenerate initramfs (mkinitcpio -P)", regenerate_initramfs),
            ("Verify kernel, initramfs and btrfs module", verify_boot_files),
            ("Generate fstab", write_fstab),
            ("Write vconsole.conf keymap", write_vconsole),
            ("Set timezone Asia/Shanghai", set_timezone),
            ("Configure locale en_US.UTF-8", set_locale),
        ])
        Status.set("✅ Base system installed" if ok
                   else "❌ Base system installation failed")
        return ok

    @staticmethod
    def hostname():
        if not Shell.ok(f"mountpoint -q {_q(MNT)}"):
            return fail("Prerequisite", [
                f"{MNT} is not mounted — complete 'Install & Partition' first"])
        value = Picker.prompt("Configure Hostname", initial="archlinux",
                              subtitle="Leave empty to use the default archlinux")
        if value is None:
            return CANCELLED
        host = value.strip() or "archlinux"
        try:
            Shell.write_file(MNT + "/etc/hostname", host + "\n")
            Shell.write_file(MNT + "/etc/hosts", (
                "127.0.0.1   localhost\n"
                "::1         localhost\n"
                f"127.0.1.1   {host}.localdomain {host}\n"))
        except OSError as exc:
            return fail("Configure Hostname", [str(exc)])
        Status.set(f"✅ Hostname set: {host}")
        return True

    @staticmethod
    def bootloader():
        st = InstallState
        if not st.root_part or not st.disk:
            return fail("Prerequisite", ["Run 'Install & Partition' first"])
        if not Shell.ok(f"mountpoint -q {_q(MNT)}"):
            return fail("Prerequisite", [
                f"{MNT} is not mounted — complete 'Install & Partition' first"])

        root_uuid = _uuid(st.root_part)
        if not root_uuid:
            return fail("Bootloader", ["Cannot read root partition UUID"])

        if st.bootloader == "systemd-boot":
            def write_entries():
                kernels = SystemSteps._kernel_list()
                if not kernels:
                    return False, "no kernels found in /boot"
                try:
                    entries = MNT + "/boot/loader/entries"
                    options = (f"root=UUID={root_uuid} rw "
                               "rootfstype=btrfs rootflags=subvol=@")
                    default_entry = ""
                    for kernel in kernels:
                        filename = SystemSteps._entry_name(kernel) + ".conf"
                        Shell.write_file(
                            os.path.join(entries, filename),
                            f"title   Arch Linux ({kernel})\n"
                            f"linux   /vmlinuz-{kernel}\n"
                            f"initrd  /initramfs-{kernel}.img\n"
                            f"options {options}\n")
                        if not default_entry:
                            default_entry = filename
                    Shell.write_file(
                        MNT + "/boot/loader/loader.conf",
                        f"default {default_entry}\ntimeout 5\n")
                    return True
                except OSError as exc:
                    return False, str(exc)[:60]

            ok = TaskView.run("System Setup · Install systemd-boot", [
                ("bootctl install", lambda: Shell.quiet(f"arch-chroot {_q(MNT)} bootctl install")),
                ("Write loader entries (Zen/LTS/custom kernels)", write_entries),
            ])
            Status.set("✅ systemd-boot installed" if ok
                       else "❌ systemd-boot installation failed")
            return ok

        # GRUB
        if any(key in st.disk for key in ("nvme", "mmcblk", "nbd", "loop")):
            disk_dev = re.sub(r"p\d+$", "", st.disk)
        else:
            disk_dev = re.sub(r"\d+$", "", st.disk)
        if st.firmware == "uefi":
            install_cmd = (f"arch-chroot {_q(MNT)} grub-install --target=x86_64-efi "
                           "--efi-directory=/boot --bootloader-id=GRUB")
        else:
            install_cmd = (f"arch-chroot {_q(MNT)} grub-install --target=i386-pc "
                           f"{_q(disk_dev)}")

        def configure_grub():
            path = MNT + "/etc/default/grub"
            content = Shell.read_file(path)
            if not content:
                return False, "/etc/default/grub not found"
            line = 'GRUB_CMDLINE_LINUX="rootfstype=btrfs rootflags=subvol=@"'
            if re.search(r"^GRUB_CMDLINE_LINUX=", content, re.MULTILINE):
                content = re.sub(r"^GRUB_CMDLINE_LINUX=.*$", line, content,
                                 flags=re.MULTILINE)
            else:
                content = content.rstrip("\n") + "\n" + line + "\n"
            try:
                Shell.write_file(path, content)
            except OSError as exc:
                return False, str(exc)[:60]
            return True

        def verify_grub_cfg():
            content = Shell.read_file(MNT + "/boot/grub/grub.cfg")
            if "root=" not in content:
                return False, "grub.cfg missing root= kernel option"
            if "subvol=@" not in content:
                return False, "grub.cfg missing rootflags=subvol=@"
            return True

        ok = TaskView.run("System Setup · Install GRUB", [
            ("grub-install", lambda: Shell.quiet(install_cmd)),
            ("Configure GRUB cmdline (btrfs subvol=@)", configure_grub),
            ("grub-mkconfig", lambda: Shell.quiet(
                f"arch-chroot {_q(MNT)} grub-mkconfig -o /boot/grub/grub.cfg")),
            ("Verify grub.cfg", verify_grub_cfg),
        ])
        Status.set("✅ GRUB installed" if ok else "❌ GRUB installation failed")
        return ok

    @staticmethod
    def services():
        st = InstallState
        if not Shell.ok(f"mountpoint -q {_q(MNT)}"):
            return fail("Prerequisite", [
                f"{MNT} is not mounted — complete 'Install & Partition' first"])
        if not st.bootloader:
            return fail("Prerequisite", ["Run 'Select Disk, Firmware & Bootloader' first"])

        def initramfs():
            return Shell.quiet(f"arch-chroot {_q(MNT)} mkinitcpio -P")

        def configure_mkinitcpio():
            return configure_mkinitcpio_btrfs(MNT)

        def verify_boot_files():
            return SystemSteps._verify_boot_files()

        ok = TaskView.run("System Setup · Enable Services", [
            ("Enable NetworkManager",
             lambda: Shell.quiet(f"arch-chroot {_q(MNT)} systemctl enable NetworkManager")),
            ("Enable Bluetooth",
             lambda: Shell.quiet(f"arch-chroot {_q(MNT)} systemctl enable bluetooth")),
            ("Enable printing (cups)",
             lambda: Shell.quiet(f"arch-chroot {_q(MNT)} systemctl enable cups")),
            ("Enable audio (PipeWire)",
             lambda: Shell.quiet(
                 f"arch-chroot {_q(MNT)} systemctl --global enable pipewire "
                 "pipewire-pulse wireplumber 2>/dev/null || true")),
            ("Configure mkinitcpio (btrfs)", configure_mkinitcpio),
            ("Regenerate initramfs (mkinitcpio -P)", initramfs),
            ("Verify kernel, initramfs and btrfs module", verify_boot_files),
            ("Enable sudo for wheel group",
             lambda: Shell.quiet(
                 f"arch-chroot {_q(MNT)} sed -i "
                 "'s/^# %wheel ALL=(ALL:ALL) ALL/%wheel ALL=(ALL:ALL) ALL/' /etc/sudoers")),
        ])
        Status.set("✅ Services enabled, initramfs rebuilt" if ok
                   else "❌ Service configuration failed")
        return ok

    @staticmethod
    def health_check():
        if not Shell.ok(f"mountpoint -q {_q(MNT)}"):
            return fail("Prerequisite", [
                f"{MNT} is not mounted — complete 'Install & Partition' first"])

        def check_mounts():
            if not Shell.ok(f"mountpoint -q {_q(MNT + '/boot')}"):
                return False, f"{MNT}/boot is not mounted"
            return True

        def check_fstab():
            content = Shell.read_file(MNT + "/etc/fstab")
            if not content:
                return False, "/etc/fstab is missing or empty"
            for item in ("subvol=@", "subvol=@home"):
                if item not in content:
                    return False, f"fstab missing {item}"
            root_dev = InstallState.root_part
            if not root_dev or not Shell.ok(f"test -b {_q(root_dev)}"):
                source = Shell.capture(
                    f"findmnt -no SOURCE --target {_q(MNT)} 2>/dev/null").strip()
                root_dev = source.split("[")[0] if source else ""
            root_uuid = _uuid(root_dev) if root_dev else ""
            if root_uuid and f"UUID={root_uuid}" not in content:
                return False, "fstab root UUID does not match mounted root"
            return True

        def check_kernels_and_initramfs():
            return SystemSteps._verify_boot_files()

        def check_bootloader():
            entries = MNT + "/boot/loader/entries"
            if os.path.isdir(entries):
                confs = [name for name in os.listdir(entries) if name.endswith(".conf")]
                if confs:
                    for name in sorted(confs):
                        content = Shell.read_file(os.path.join(entries, name))
                        if "root=" not in content or "subvol=@" not in content:
                            return False, f"invalid loader entry: {name}"
                    return True
            grub_cfg = MNT + "/boot/grub/grub.cfg"
            if os.path.exists(grub_cfg):
                content = Shell.read_file(grub_cfg)
                if "root=" not in content:
                    return False, "grub.cfg missing root= kernel option"
                if "subvol=@" not in content:
                    return False, "grub.cfg missing rootflags=subvol=@"
                return True
            return False, "no bootloader configuration found"

        ok = TaskView.run("System Setup · Post-Install Health Check", [
            ("Check /mnt and /mnt/boot mounts", check_mounts),
            ("Check fstab (UUID + btrfs subvolumes)", check_fstab),
            ("Check kernel, initramfs and btrfs module", check_kernels_and_initramfs),
            ("Check bootloader configuration", check_bootloader),
        ])
        Status.set("✅ Post-install health check passed" if ok
                   else "❌ Post-install health check found problems")
        return ok
