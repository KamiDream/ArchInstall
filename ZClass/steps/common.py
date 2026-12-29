"""Shared interactive helpers for installer steps."""
from ..picker import Picker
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
