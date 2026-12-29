"""Application flow: splash screen, root/tool checks, and curses UI startup."""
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
            ui.draw_splash("❌ Please run as root", error=True)
            stdscr.getch()
            return 1

        ui.draw_splash("🔐 Checking environment …")
        missing = self._missing_tools()
        if missing:
            ui.draw_splash(
                f"❌ Tool not found: {missing} — run inside an Arch Linux install environment",
                error=True)
            stdscr.getch()
            return 1

        ui.draw_splash("✅ Environment ready")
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
            # execute_step already called endwin(); wrapper calling it again returns ERR — expected
            code = 0
        print()
        print("Exited.")
        return code
