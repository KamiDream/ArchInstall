"""User setup steps: root password, regular user creation and finishing."""
import shlex
import time

from ..model import CANCELLED
from ..picker import Picker
from ..shell import Shell
from ..status import Status
from ..taskview import TaskView
from ..state import MNT, InstallState
from .common import fail, notice


def _q(text):
    return shlex.quote(str(text))


def _prompt_password(title):
    """Prompt for a password twice (masked); return password or None on cancel."""
    hint = ""
    while True:
        pw1 = Picker.secret(title, subtitle="Password cannot be empty", notice=hint)
        if pw1 is None:
            return None
        if pw1 == "":
            hint = "⚠️  Password cannot be empty"
            continue
        pw2 = Picker.secret(title + " · Confirm",
                            subtitle="Re-enter to confirm")
        if pw2 is None:
            return None
        if pw1 != pw2:
            hint = "⚠️  Passwords do not match"
            continue
        return pw1


class UserSteps:
    @staticmethod
    def root_password():
        if not Shell.ok(f"mountpoint -q {_q(MNT)}"):
            return fail("Prerequisite", [
                f"{MNT} is not mounted — install the base system first"])

        rows = [
            ("Yes", "Set root password now"),
            ("No (skip)", "Set it manually later"),
        ]
        idx = Picker.choose("Set root password now?", rows,
                            initial=0, show_filter=False)
        if not isinstance(idx, int):
            return CANCELLED
        if idx == 1:
            Status.set("⏭️  Root password skipped")
            return True

        password = _prompt_password("Set root password")
        if password is None:
            return CANCELLED

        ok, out = Shell.run_input(["arch-chroot", MNT, "chpasswd"], f"root:{password}\n")
        if not ok:
            return fail("Set Root Password", [
                f"chpasswd failed: {Shell.brief(out)}"])
        Status.set("✅ Root password set")
        return True

    @staticmethod
    def create_user():
        st = InstallState
        if not Shell.ok(f"mountpoint -q {_q(MNT)}"):
            return fail("Prerequisite", [
                f"{MNT} is not mounted — install the base system first"])

        rows = [
            ("Yes", "Create a regular user in the wheel group"),
            ("No (skip)", "Skip user creation"),
        ]
        idx = Picker.choose("Create a new user?", rows,
                            initial=0, show_filter=False)
        if not isinstance(idx, int):
            return CANCELLED

        if idx == 0:
            username = Picker.prompt("Enter username", initial="",
                                     subtitle="Regular login username")
            if username is None:
                return CANCELLED
            username = username.strip()
            if username:
                password = _prompt_password("Set user password")
                if password is None:
                    return CANCELLED
                ok = TaskView.run("User Setup · Create User", [
                    (f"useradd -m -G wheel -s /bin/bash {username}",
                     lambda: Shell.quiet(
                         f"arch-chroot {_q(MNT)} useradd -m -G wheel -s /bin/bash "
                         f"{_q(username)}")),
                    (f"Set password for {username}",
                     lambda: Shell.run_input(["arch-chroot", MNT, "chpasswd"],
                                             f"{username}:{password}\n")),
                ])
                if not ok:
                    Status.set("❌ User creation failed")
                    return False
                Status.set(f"✅ User {username} created (wheel group)")
            else:
                Status.set("⏭️  Empty username, skipped")

        notice("Installation Complete", [
            "✅ Arch Linux installation completed!",
            "You can now reboot into your new system.",
            "",
            f"Target disk: {st.disk}",
            f"Root: {st.root_part} · Home: {st.home_part} · Boot: {st.boot_part}",
        ])

        reboot_rows = [
            ("No", "Reboot manually later"),
            ("Yes", "Reboot now"),
        ]
        ridx = Picker.choose("Reboot now?", reboot_rows,
                             initial=0, show_filter=False)
        if isinstance(ridx, int) and ridx == 1:
            Status.set("🔄 Rebooting in 3 seconds …")
            time.sleep(3)
            Shell.run("reboot")
        else:
            Status.set("✅ Installation complete — run reboot when ready")
        return True
