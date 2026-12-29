"""Data model for steps and categories."""


class _Cancelled:
    """Step cancelled by the user (not a failure): do not mark done or wait for a key."""

    def __bool__(self):
        return False

    def __repr__(self):
        return "CANCELLED"


CANCELLED = _Cancelled()


class Step:
    def __init__(self, title, func):
        self.title = title
        self.func = func


class Category:
    def __init__(self, title, steps, warning=None, dividers=None):
        self.title = title
        self.steps = steps
        self.warning = warning or []
        self.dividers = dividers or set()
        self.completed = [False] * len(steps)
        self.selected = 0  # remember last highlighted step in this category
