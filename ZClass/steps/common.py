"""安装步骤公共交互组件。"""
from ..picker import Picker
from ..status import Status


def confirm(title, subtitle="", default_yes=False):
    """是/否二次确认；默认选中「否 / No」。"""
    rows = [
        ("否 / No", "取消操作"),
        ("是 / Yes", "确认执行"),
    ]
    idx = Picker.choose(title, rows, initial=1 if default_yes else 0,
                        show_filter=False, subtitle=subtitle)
    return isinstance(idx, int) and idx == 1


def notice(title, lines):
    """弹出信息提示框。"""
    if isinstance(lines, str):
        lines = lines.splitlines()
    Picker.message(title, lines)


def fail(title, lines, status=None):
    """显示失败提示并设置底部状态，返回 False。"""
    notice(title, lines)
    if status:
        Status.set(status)
    return False


def cancelled(title):
    """仅设置取消状态并返回 CANCELLED 标记（由调用方直接返回）。"""
    from ..model import CANCELLED

    Status.set(f"↩️  已取消 / Cancelled: {title}")
    return CANCELLED
