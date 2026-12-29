"""Single-line status message at the bottom of the main UI."""


class Status:
    message = ""

    @classmethod
    def set(cls, msg):
        cls.message = msg

    @classmethod
    def clear(cls):
        cls.message = ""
