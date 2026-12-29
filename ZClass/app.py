"""Application flow: splash screen, root/tool checks, risk acceptance and curses UI startup."""
import curses
import locale
import os
import time

from .catalog import Catalog
from .shell import Shell
from .ui import UI

REQUIRED_TOOLS = ("lsblk", "sgdisk", "mkfs.fat", "mkfs.btrfs", "mkswap", "parted", "bc", "btrfs")

RISK_LINES = [
    "⚠️  WARNING: DESTRUCTIVE OPERATIONS AHEAD",
    "",
    "This installer will erase partition tables, create new partitions",
    "and format disks. ALL existing data will be permanently lost.",
    "",
    "By pressing Enter you acknowledge that:",
    "  • you have backed up all important data",
    "  • you understand the risks and accept full responsibility",
    "  • the authors bear no liability whatsoever",
]


class App:
    @staticmethod
    def _missing_tools():
        for cmd in REQUIRED_TOOLS:
            if not Shell.which(cmd):
                return cmd
        return ""

    @staticmethod
    def _confirm_risk(ui, stdscr):
        """Show the risk warning on the splash screen; Enter accepts, q/Esc declines."""
        ui.draw_splash(lines=RISK_LINES,
                       hint="Enter accept the risk and continue · q/Esc quit")
        while True:
            try:
                ch = stdscr.get_wch()
            except curses.error:
                continue
            if isinstance(ch, int):
                if ch == curses.KEY_ENTER:
                    return True
                continue
            if ch in ("\n", "\r"):
                return True
            if ch in ("q", "Q", "\x1b"):
                return False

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
        if not self._confirm_risk(ui, stdscr):
            return 0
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
