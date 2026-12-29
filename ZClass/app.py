"""应用编排：启动页、root 检查与依赖检查、进入 curses 界面。"""
import curses
import locale
import os
import time

from .catalog import Catalog
from .shell import Shell
from .ui import UI

REQUIRED_TOOLS = ("lsblk", "sgdisk", "mkfs.fat", "mkfs.btrfs", "mkswap", "parted", "bc", "btrfs")


class App:
    @staticmethod
    def _missing_tools():
        for cmd in REQUIRED_TOOLS:
            if not Shell.which(cmd):
                return cmd
        return ""

    def _curses_main(self, stdscr):
        curses.curs_set(0)
        try:
            curses.set_escdelay(25)
        except (AttributeError, curses.error):
            pass

        categories = Catalog.build()
        ui = UI(stdscr, categories)
        ui.init_colors()

        if os.geteuid() != 0:
            ui.draw_splash("❌ 请以 root 身份运行 / please run as root", error=True)
            stdscr.getch()
            return 1

        ui.draw_splash("🔐 正在检查运行环境 … / checking environment")
        missing = self._missing_tools()
        if missing:
            ui.draw_splash(
                f"❌ 未找到 {missing}，请在 Arch Linux 安装环境中运行 / tool not found, run on Arch Linux",
                error=True)
            stdscr.getch()
            return 1

        ui.draw_splash("✅ 运行环境已就绪 / environment ready")
        time.sleep(0.6)

        try:
            stdscr.keypad(True)
            stdscr.timeout(-1)
        except curses.error:
            pass
        ui.run()
        return 0

    def run(self):
        try:
            locale.setlocale(locale.LC_ALL, "")
        except locale.Error:
            pass

        code = 1
        try:
            code = curses.wrapper(self._curses_main)
        except KeyboardInterrupt:
            code = 0
        except curses.error:
            # execute_step 已手动 endwin()，wrapper 末尾再调用会返回 ERR —— 正常情况
            code = 0
        print()
        print("已退出 / Exited.")
        return code
