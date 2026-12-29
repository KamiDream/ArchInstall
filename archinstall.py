#!/usr/bin/env python3
# ArchInstall — interactive Arch Linux installer (Python / curses)
#
# Code is split into classes under the ZClass package:
#   ZClass/config.py      paths, brand constants, ESCDELAY
#   ZClass/style.py       Style (ANSI colors)
#   ZClass/shell.py       Shell (command execution / file IO / parallel)
#   ZClass/model.py       Step, Category, CANCELLED
#   ZClass/state.py       InstallState (shared state across steps)
#   ZClass/picker.py      Picker / TextPrompt / Notice (interactive widgets)
#   ZClass/taskview.py    TaskView (task panel and progress)
#   ZClass/ui.py          UI (two-pane curses interface)
#   ZClass/catalog.py     Catalog (build categories)
#   ZClass/app.py         App (splash, root check, UI startup)
#   ZClass/steps/*.py     step implementations per category
#
# Run: python3 archinstall.py (inside an Arch Linux ISO as root)
# Keys: Up/Down select, Enter run, q / Esc go back.

import sys

from ZClass.app import App

if __name__ == "__main__":
    sys.exit(App().run())
