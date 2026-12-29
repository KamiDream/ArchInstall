"""用户设置步骤：root 密码、创建普通用户与完成重启。"""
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
    """两次输入密码（掩码）；返回密码字符串，取消返回 None。"""
    hint = ""
    while True:
        pw1 = Picker.secret(title, subtitle="密码不得为空 / password cannot be empty",
                            notice=hint)
        if pw1 is None:
            return None
        if pw1 == "":
            hint = "⚠️  密码不能为空 / password cannot be empty"
            continue
        pw2 = Picker.secret(title + " · 确认 / Confirm",
                            subtitle="再次输入以确认 / re-enter to confirm")
        if pw2 is None:
            return None
        if pw1 != pw2:
            hint = "⚠️  两次密码不一致 / passwords do not match"
            continue
        return pw1


class UserSteps:
    @staticmethod
    def root_password():
        if not Shell.ok(f"mountpoint -q {_q(MNT)}"):
            return fail("前置条件 / Prerequisite", [
                f"{MNT} 未挂载 / not mounted — 请先完成「安装基础系统」"])

        rows = [
            ("是 / Yes", "立即设置 root 密码 / set root password now"),
            ("否 / No（跳过 / skip）", "稍后手动设置 / set manually later"),
        ]
        idx = Picker.choose("设置 root 密码？/ Set root password now?", rows,
                            initial=0, show_filter=False)
        if not isinstance(idx, int):
            return CANCELLED
        if idx == 1:
            Status.set("⏭️  已跳过 root 密码 / skipped")
            return True

        password = _prompt_password("设置 root 密码 / Set root password")
        if password is None:
            return CANCELLED

        ok, out = Shell.run_input(["arch-chroot", MNT, "chpasswd"], f"root:{password}\n")
        if not ok:
            return fail("设置 root 密码 / Set root password", [
                f"chpasswd 失败 / failed: {Shell.brief(out)}"])
        Status.set("✅ root 密码已设置 / root password set")
        return True

    @staticmethod
    def create_user():
        st = InstallState
        if not Shell.ok(f"mountpoint -q {_q(MNT)}"):
            return fail("前置条件 / Prerequisite", [
                f"{MNT} 未挂载 / not mounted — 请先完成「安装基础系统」"])

        rows = [
            ("是 / Yes", "创建普通用户（wheel 组）/ create user in wheel group"),
            ("否 / No（跳过 / skip）", "不创建用户 / skip user creation"),
        ]
        idx = Picker.choose("创建普通用户？/ Create a new user?", rows,
                            initial=0, show_filter=False)
        if not isinstance(idx, int):
            return CANCELLED

        if idx == 0:
            username = Picker.prompt("输入用户名 / Enter username", initial="",
                                     subtitle="普通登录用户名 / login username")
            if username is None:
                return CANCELLED
            username = username.strip()
            if username:
                password = _prompt_password("设置用户密码 / Set user password")
                if password is None:
                    return CANCELLED
                ok = TaskView.run("用户设置 · 创建用户 / Create User", [
                    (f"useradd -m -G wheel -s /bin/bash {username}",
                     lambda: Shell.quiet(
                         f"arch-chroot {_q(MNT)} useradd -m -G wheel -s /bin/bash "
                         f"{_q(username)}")),
                    (f"设置 {username} 密码 / set password",
                     lambda: Shell.run_input(["arch-chroot", MNT, "chpasswd"],
                                             f"{username}:{password}\n")),
                ])
                if not ok:
                    Status.set("❌ 创建用户失败 / user creation failed")
                    return False
                Status.set(f"✅ 用户 {username} 已创建（wheel 组）/ created")
            else:
                Status.set("⏭️  用户名为空，已跳过 / empty username, skipped")

        notice("安装完成 / Installation Complete", [
            "✅ Arch Linux 安装已完成 / system installation completed!",
            "您可以在重启后进入新系统 / you can now reboot into your new system.",
            "",
            f"目标磁盘 / Target disk: {st.disk}",
            f"Root: {st.root_part} · Home: {st.home_part} · Boot: {st.boot_part}",
        ])

        reboot_rows = [
            ("否 / No", "稍后手动 reboot / reboot later"),
            ("是 / Yes", "立即重启 / reboot now"),
        ]
        ridx = Picker.choose("现在重启？/ Reboot now?", reboot_rows,
                             initial=0, show_filter=False)
        if isinstance(ridx, int) and ridx == 1:
            Status.set("🔄 3 秒后重启 … / rebooting in 3 seconds …")
            time.sleep(3)
            Shell.run("reboot")
        else:
            Status.set("✅ 安装完成，可稍后执行 reboot / installation complete")
        return True
