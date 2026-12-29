"""Auxiliary tools: boot repair and password change for an installed system at /mnt."""
import os
import re
import shlex

from ..model import CANCELLED
from ..picker import Picker
from ..shell import Shell
from ..status import Status
from ..taskview import TaskView
from ..state import MNT
from .common import configure_mkinitcpio_btrfs, fail
from .user import _prompt_password


def _q(text):
    return shlex.quote(str(text))


class AuxiliarySteps:
    # ── Target system mount helpers ──
    @staticmethod
    def _mounted(path):
        return Shell.ok(f"mountpoint -q {_q(path)}")

    @staticmethod
    def _mount_source(path):
        source = Shell.capture(f"findmnt -no SOURCE --target {_q(path)} 2>/dev/null").strip()
        return source.split("[")[0] if source else ""

    @classmethod
    def _target_ready(cls):
        return cls._mounted(MNT) and Shell.ok(f"test -f {_q(MNT + '/etc/passwd')}")

    @staticmethod
    def _find_partition(label, fstypes):
        """Find a partition by label, otherwise ask the user to select one."""
        if label:
            dev = Shell.capture(f"blkid -L {_q(label)} 2>/dev/null").strip()
            if dev and Shell.ok(f"test -b {_q(dev)}"):
                return dev
        out = Shell.capture("lsblk -pP -o NAME,FSTYPE,SIZE,LABEL 2>/dev/null")
        rows = []
        devs = []
        for line in out.splitlines():
            fields = dict(re.findall(r'([A-Z]+)="([^"]*)"', line))
            dev = fields.get("NAME", "")
            fstype = fields.get("FSTYPE", "")
            if not dev or fstype not in fstypes:
                continue
            devs.append(dev)
            size = fields.get("SIZE", "")
            part_label = fields.get("LABEL", "")
            rows.append((f"{dev}  {size}", f"{fstype} {part_label}".strip()))
        if not rows:
            fail("Select Partition", [
                f"No {'/'.join(fstypes)} partition found for {label or 'target'}"])
            return None
        idx = Picker.choose(
            f"Select {label or 'target'} partition", rows,
            subtitle="Choose the partition for the installed system")
        if not isinstance(idx, int):
            return None
        return devs[idx]

    @classmethod
    def _prepare_root(cls):
        """Make sure the installed root filesystem is mounted at /mnt."""
        if cls._target_ready():
            return True
        if cls._mounted(MNT):
            return fail("Mount Target Root", [
                f"{MNT} is mounted but does not look like an Arch root filesystem",
                "Unmount it first, then retry"])
        dev = cls._find_partition("ROOT", ("btrfs",))
        if dev is None:
            return CANCELLED
        ok, out = Shell.quiet(f"mount -o subvol=@ {_q(dev)} {_q(MNT)}")
        if not ok:
            ok, out = Shell.quiet(f"mount {_q(dev)} {_q(MNT)}")
        if not ok or not cls._target_ready():
            return fail("Mount Target Root", [
                f"Failed to mount {dev} at {MNT}: {Shell.brief(out)}"])
        Status.set(f"Target root mounted: {dev}")
        return True

    @classmethod
    def _prepare_boot(cls):
        """Make sure the target boot partition is mounted at /mnt/boot."""
        boot_mnt = MNT + "/boot"
        if cls._mounted(boot_mnt):
            return True
        dev = cls._find_partition("EFI", ("vfat",))
        if dev is None:
            return CANCELLED
        try:
            os.makedirs(boot_mnt, exist_ok=True)
        except OSError as exc:
            return fail("Mount Boot Partition", [str(exc)])
        ok, out = Shell.quiet(f"mount {_q(dev)} {_q(boot_mnt)}")
        if not ok:
            return fail("Mount Boot Partition", [
                f"Failed to mount {dev} at {boot_mnt}: {Shell.brief(out)}"])
        return True

    # ── Kernel / bootloader helpers ──
    @staticmethod
    def _installed_kernels():
        kernels = []
        boot = MNT + "/boot"
        if os.path.isdir(boot):
            for name in os.listdir(boot):
                if name.startswith("vmlinuz-linux"):
                    kernels.append(name[len("vmlinuz-"):])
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

    @staticmethod
    def _detect_bootloader():
        if os.path.exists(MNT + "/boot/loader/loader.conf") or os.path.isdir(
                MNT + "/boot/loader/entries"):
            return "systemd-boot"
        if os.path.exists(MNT + "/boot/grub/grub.cfg") or os.path.exists(
                MNT + "/etc/default/grub"):
            return "grub"
        return ""

    @staticmethod
    def _configure_mkinitcpio():
        return configure_mkinitcpio_btrfs(MNT)

    @staticmethod
    def _verify_boot_files():
        kernels = AuxiliarySteps._installed_kernels()
        if not kernels:
            return False, "no vmlinuz kernels found in /boot"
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

    # ── Boot repair ──
    @staticmethod
    def repair_boot():
        prepared = AuxiliarySteps._prepare_root()
        if prepared is CANCELLED:
            return CANCELLED
        if not prepared:
            return False
        prepared = AuxiliarySteps._prepare_boot()
        if prepared is CANCELLED:
            return CANCELLED
        if not prepared:
            return False

        root_dev = AuxiliarySteps._mount_source(MNT)
        if not root_dev:
            return fail("Boot Repair", ["Cannot determine the root partition device"])
        root_uuid = Shell.capture(
            f"blkid -s UUID -o value {_q(root_dev)} 2>/dev/null").strip()
        if not root_uuid:
            return fail("Boot Repair", [f"Cannot read filesystem UUID of {root_dev}"])

        firmware = ("uefi" if os.path.isdir("/sys/firmware/efi")
                    or os.path.isdir(MNT + "/boot/EFI") else "bios")
        bootloader = AuxiliarySteps._detect_bootloader()
        if not bootloader:
            rows = [
                ("systemd-boot", "UEFI only"),
                ("GRUB", "UEFI and BIOS"),
            ]
            idx = Picker.choose(
                "Select bootloader to repair", rows, initial=0, show_filter=False,
                subtitle=f"Root: {root_dev} · Firmware: {firmware.upper()}")
            if not isinstance(idx, int):
                return CANCELLED
            bootloader = "systemd-boot" if idx == 0 else "grub"
        if bootloader == "systemd-boot" and firmware == "bios":
            return fail("Boot Repair", [
                "systemd-boot requires UEFI firmware; use GRUB for BIOS boot"])

        def ensure_packages():
            if bootloader == "grub":
                packages = ["grub"] + (["efibootmgr"] if firmware == "uefi" else [])
            else:
                packages = ["efibootmgr"]
            missing = [pkg for pkg in packages
                       if not Shell.ok(f"arch-chroot {_q(MNT)} pacman -Q {_q(pkg)} "
                                       ">/dev/null 2>&1")]
            if not missing:
                return True
            return Shell.quiet(
                f"arch-chroot {_q(MNT)} pacman -S --needed --noconfirm {' '.join(missing)}")

        def write_systemd_entries():
            kernels = AuxiliarySteps._installed_kernels()
            if not kernels:
                return False, "no kernels found in /boot"
            entries = MNT + "/boot/loader/entries"
            options = (f"root=UUID={root_uuid} rw "
                       "rootfstype=btrfs rootflags=subvol=@")
            default_entry = ""
            try:
                for kernel in kernels:
                    entry = AuxiliarySteps._entry_name(kernel)
                    filename = entry + ".conf"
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

        def verify_systemd_entries():
            entries = MNT + "/boot/loader/entries"
            kernels = AuxiliarySteps._installed_kernels()
            if not kernels:
                return False, "no kernels found in /boot"
            for kernel in kernels:
                path = os.path.join(entries, AuxiliarySteps._entry_name(kernel) + ".conf")
                content = Shell.read_file(path)
                if "root=UUID=" not in content or "subvol=@" not in content:
                    return False, f"invalid entry: {os.path.basename(path)}"
            return True

        def configure_grub():
            path = MNT + "/etc/default/grub"
            content = Shell.read_file(path) or ""
            line = 'GRUB_CMDLINE_LINUX="rootfstype=btrfs rootflags=subvol=@"'
            if re.search(r"^GRUB_CMDLINE_LINUX=", content, re.MULTILINE):
                content = re.sub(r"^GRUB_CMDLINE_LINUX=.*$", line, content,
                                 flags=re.MULTILINE)
            else:
                content = content.rstrip("\n") + ("\n" if content else "") + line + "\n"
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

        if any(key in root_dev for key in ("nvme", "mmcblk", "nbd", "loop")):
            disk_dev = re.sub(r"p\d+$", "", root_dev)
        else:
            disk_dev = re.sub(r"\d+$", "", root_dev)

        tasks = [
            ("Ensure bootloader packages", ensure_packages),
            ("Configure mkinitcpio (btrfs)", AuxiliarySteps._configure_mkinitcpio),
            ("Regenerate initramfs (mkinitcpio -P)",
             lambda: Shell.quiet(f"arch-chroot {_q(MNT)} mkinitcpio -P")),
            ("Verify kernel and initramfs files", AuxiliarySteps._verify_boot_files),
        ]
        def bootctl_install():
            ok_install, out = Shell.quiet(f"arch-chroot {_q(MNT)} bootctl install")
            if ok_install:
                return True
            return Shell.quiet(f"arch-chroot {_q(MNT)} bootctl update")

        if bootloader == "systemd-boot":
            tasks.extend([
                ("bootctl install/update", bootctl_install),
                ("Write systemd-boot loader entries", write_systemd_entries),
                ("Verify systemd-boot entries", verify_systemd_entries),
            ])
            title = "Boot Repair · systemd-boot"
        else:
            if firmware == "uefi":
                install_cmd = (f"arch-chroot {_q(MNT)} grub-install --target=x86_64-efi "
                               "--efi-directory=/boot --bootloader-id=GRUB")
            else:
                install_cmd = (f"arch-chroot {_q(MNT)} grub-install --target=i386-pc "
                               f"{_q(disk_dev)}")
            tasks.extend([
                ("Configure GRUB cmdline (btrfs subvol=@)", configure_grub),
                ("grub-install", lambda: Shell.quiet(install_cmd)),
                ("grub-mkconfig",
                 lambda: Shell.quiet(
                     f"arch-chroot {_q(MNT)} grub-mkconfig -o /boot/grub/grub.cfg")),
                ("Verify grub.cfg", verify_grub_cfg),
            ])
            title = "Boot Repair · GRUB"

        ok = TaskView.run(title, tasks)
        Status.set(f"✅ Boot repair completed ({bootloader})" if ok
                   else "❌ Boot repair failed")
        return ok

    # ── Password change ──
    @staticmethod
    def _list_users():
        users = []
        content = Shell.read_file(MNT + "/etc/passwd")
        for line in content.splitlines():
            parts = line.split(":")
            if len(parts) < 7:
                continue
            name, _pw, uid, _gid, _gecos, home, shell = parts[:7]
            if name == "root":
                continue
            if uid.isdigit() and 1000 <= int(uid) < 65534:
                users.append((name, f"uid={uid} · {home} · {shell}"))
        return users

    @staticmethod
    def change_password():
        prepared = AuxiliarySteps._prepare_root()
        if prepared is CANCELLED:
            return CANCELLED
        if not prepared:
            return False

        rows = [("root", "root account")] + AuxiliarySteps._list_users()
        idx = Picker.choose(
            "Select user to change password", rows,
            subtitle=f"Target system: {MNT}")
        if not isinstance(idx, int):
            return CANCELLED
        username = rows[idx][0]

        password = _prompt_password(f"Set new password for {username}")
        if password is None:
            return CANCELLED

        ok, out = Shell.run_input(
            ["arch-chroot", MNT, "chpasswd"], f"{username}:{password}\n")
        if not ok:
            return fail("Change Password", [
                f"chpasswd failed: {Shell.brief(out)}"])
        Status.set(f"✅ Password changed for {username}")
        return True
