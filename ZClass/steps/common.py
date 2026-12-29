"""Shared interactive helpers for installer steps."""
import re

from ..picker import Picker
from ..shell import Shell
from ..status import Status


def confirm(title, subtitle="", default_yes=False):
    """Yes/No confirmation; defaults to No."""
    rows = [
        ("No", "Cancel this operation"),
        ("Yes", "Confirm and proceed"),
    ]
    idx = Picker.choose(title, rows, initial=1 if default_yes else 0,
                        show_filter=False, subtitle=subtitle)
    return isinstance(idx, int) and idx == 1


def notice(title, lines):
    """Show an informational message box."""
    if isinstance(lines, str):
        lines = lines.splitlines()
    Picker.message(title, lines)


def fail(title, lines, status=None):
    """Show a failure notice, set the status line and return False."""
    notice(title, lines)
    if status:
        Status.set(status)
    return False


def cancelled(title):
    """Set a cancelled status and return the CANCELLED marker."""
    from ..model import CANCELLED

    Status.set(f"↩️  Cancelled: {title}")
    return CANCELLED


def configure_mkinitcpio_btrfs(mnt):
    """Ensure the target mkinitcpio.conf loads btrfs, removing duplicate MODULES lines."""
    path = mnt + "/etc/mkinitcpio.conf"
    content = Shell.read_file(path)
    if not content:
        return False, "mkinitcpio.conf not found"
    lines = content.splitlines()
    output = []
    found = False
    for line in lines:
        match = re.match(r"^MODULES=\((.*)\)\s*$", line)
        if match:
            if found:
                continue
            found = True
            modules = match.group(1).split()
            if "btrfs" not in modules:
                modules.insert(0, "btrfs")
            output.append(f"MODULES=({' '.join(modules)})")
        else:
            output.append(line)
    if not found:
        output.append("MODULES=(btrfs)")
    try:
        Shell.write_file(path, "\n".join(output) + "\n")
    except OSError as exc:
        return False, str(exc)[:60]
    check = Shell.read_file(path)
    modules_lines = re.findall(r"^MODULES=\(.*\)\s*$", check, re.MULTILINE)
    if len(modules_lines) != 1 or "btrfs" not in modules_lines[0]:
        return False, "failed to configure MODULES=(btrfs)"
    return True
