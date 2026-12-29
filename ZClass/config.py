"""Project paths, brand constants and global environment settings."""
import os

# Project root directory (parent of ZClass/)
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Brand: ArchInstall_KamiDream (Kami light blue / Dream light magenta)
BRAND_PREFIX = "ArchInstall_"
BRAND_LEFT = "Kami"
BRAND_RIGHT = "Dream"

# Reduce ESC lag: ncurses waits 1000ms by default to detect escape sequences.
# Must be set before curses is initialized.
os.environ.setdefault("ESCDELAY", "25")
