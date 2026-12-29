"""Run a list of tasks inside the TUI and show progress (output stays off the terminal)."""
import contextlib
import curses
import threading
import time
import unicodedata
from collections import deque
from typing import ClassVar

from .config import BRAND_LEFT as _BRAND_LEFT
from .config import BRAND_PREFIX as _BRAND_PREFIX
from .config import BRAND_RIGHT as _BRAND_RIGHT


def _trunc(s, cells):
    used = 0
    out = []
    for ch in s:
        cw = 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
        if used + cw > cells:
            break
        out.append(ch)
        used += cw
    return "".join(out), used


def _ok(res):
    if isinstance(res, tuple):
        return bool(res[0])
    return bool(res)


class TaskView:
    """Run tasks one by one in a themed panel: ⏳ running / ✅ success / ❌ failed.

    Commands run via Shell.quiet() also report their last output line to the
    progress area at the bottom of the panel (with spinner and elapsed time).
    """

    BRAND_PREFIX = _BRAND_PREFIX
    BRAND_LEFT = _BRAND_LEFT
    BRAND_RIGHT = _BRAND_RIGHT
    _shared_stdscr = None  # reused after the main UI calls bind()

    SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
    LOG_LINES = 5          # max lines kept in the progress area (different packages/phases)
    _log: ClassVar[deque] = deque(maxlen=LOG_LINES)
    _suspended = False     # pause drawing while the terminal is handed to an external program

    @classmethod
    def clear_log(cls):
        cls._log.clear()

    @staticmethod
    def _item_key(line):
        """Return an identifier for "the same package/phase".

        pacman's progress-bar width ([####] -> [#####]) and percentage change, so
        they cannot serve as the key; otherwise the same package would be treated
        as a new line repeatedly and the progress area would jump around.
        """
        words = line.split()
        if not words:
            return ""
        if len(words) > 1 and not words[1].startswith("["):
            return f"{words[0]} {words[1]}"
        return words[0]

    @classmethod
    def progress(cls, text):
        """Called from tasks (usually Shell's output callback) to update the progress area.

        A refreshed progress line for the same package/phase (pacman redraws in place
        with \\r) replaces the last line; different packages append upward so several
        downloads are visible at once.
        """
        line = " ".join((text or "").split())
        if not line:
            return
        # pacman summary/phase lines are not progress; they would only shuffle other lines
        low = line.lower()
        if low.startswith(("total", "packages (", ":: ")):
            return
        if cls._log and cls._item_key(cls._log[-1]) == cls._item_key(line):
            cls._log[-1] = line
            return
        # Same item already exists (parallel downloads may interleave): update in place
        key = cls._item_key(line)
        for i in range(len(cls._log) - 1, -1, -1):
            if cls._item_key(cls._log[i]) == key:
                cls._log[i] = line
                return
        cls._log.append(line)

    def __init__(self, stdscr, title, items, hold):
        self.stdscr = stdscr
        self.title = title
        self.items = items          # [(label, callable), ...]
        self.hold = hold
        self.results = []
        self.current = None
        self.started = 0.0          # current task start time
        self.total_start = 0.0      # whole panel start time
        self.stopping = False       # during teardown, prevent the background thread from drawing "running"
        self.lock = threading.Lock()
        self.attr_ok = curses.A_BOLD
        self.attr_err = curses.A_BOLD
        self.attr_sel = curses.A_BOLD
        self.attr_brand_l = curses.A_BOLD
        self.attr_brand_r = curses.A_BOLD

    # ── Colors ──
    def _init_colors(self):
        if not curses.has_colors():
            return
        try:
            curses.start_color()
            curses.init_pair(22, curses.COLOR_GREEN, -1)
            curses.init_pair(23, curses.COLOR_RED, -1)
            curses.init_pair(24, curses.COLOR_YELLOW, -1)
            self.attr_ok = curses.color_pair(22) | curses.A_BOLD
            self.attr_err = curses.color_pair(23) | curses.A_BOLD
            self.attr_sel = curses.color_pair(24) | curses.A_BOLD
        except curses.error:
            pass
        if curses.COLORS >= 256:
            try:
                curses.init_pair(25, 12, -1)
                curses.init_pair(26, 13, -1)
                self.attr_brand_l = curses.color_pair(25)
                self.attr_brand_r = curses.color_pair(26)
            except curses.error:
                pass

    # ── Drawing ──
    def _put(self, y, x, text, attr=0):
        h, w = self.stdscr.getmaxyx()
        if y < 0 or y >= h or x >= w - 1:
            return
        text, _ = _trunc(text, max(0, w - 1 - x))
        try:
            self.stdscr.addstr(y, x, text, attr)
        except curses.error:
            pass

    def _draw(self, state, detail=""):
        """Redraw the panel (locked so the spinner thread and main thread do not draw at once)."""
        if TaskView._suspended:
            return
        with self.lock:
            try:
                self._draw_impl(state, detail)
            except curses.error:
                pass

    def _draw_impl(self, state, detail=""):
        s = self.stdscr
        s.erase()
        h, w = s.getmaxyx()
        if h < 8 or w < 40:
            self._put(0, 0, self.title, curses.A_BOLD)
            s.refresh()
            return

        self._put(0, 0, "=" * (w - 1))
        prefix = self.BRAND_PREFIX
        self._put(1, 2, prefix, curses.A_BOLD)
        px = 2 + _trunc(prefix, 10 ** 6)[1]
        self._put(1, px, self.BRAND_LEFT, self.attr_brand_l)
        px += _trunc(self.BRAND_LEFT, 10 ** 6)[1]
        self._put(1, px, self.BRAND_RIGHT, self.attr_brand_r)
        self._put(2, 0, "=" * (w - 1))
        self._put(3, 2, self.title, self.attr_sel)

        y = 5
        # Window tasks around the current one and reserve lines for the progress area
        reserve = min(TaskView.LOG_LINES, 4)
        avail = max(1, (h - 3) - y - reserve)
        if len(self.items) > avail:
            focus = self.current if self.current is not None else max(0, len(self.results) - 1)
            start_i = max(0, min(focus - avail // 2, len(self.items) - avail))
            window = list(enumerate(self.items))[start_i:start_i + avail]
        else:
            window = list(enumerate(self.items))

        for i, (label, _func) in window:
            if y >= h - 3:
                break
            if i < len(self.results):
                ok, note = self.results[i]
                mark, attr = ("✅", self.attr_ok) if ok else ("❌", self.attr_err)
                self._put(y, 2, f" {mark} {label}", attr)
                if not ok and note:
                    self._put(y, 2 + _trunc(f" {mark} {label}", 10 ** 6)[1] + 2, f"({note})",
                              self.attr_err)
            elif i == self.current:
                self._put(y, 2, f" ⏳ {label}", self.attr_sel)
            else:
                self._put(y, 2, f" ⬜ {label}")
            y += 1

        if detail and y < h - 3:
            self._put(y + 1, 4, detail, self.attr_err)

        # Progress area: most recent output lines (same package refreshes in place)
        if state == "running" and self.current is not None:
            lines = list(TaskView._log)
            if not lines:
                lines = ["Starting …"]
            room = (h - 3) - (y + 1)
            if room > 0:
                show = lines[-room:]
                start = (h - 3) - len(show)
                for idx, text in enumerate(show):
                    self._put(start + idx, 4, text)

        self._put(h - 2, 0, "═" * (w - 1))
        footer = {
            "running": "Running …",
            "done": "✅ Done",
            "failed": "❌ Failed · press any key",
        }[state]
        self._put(h - 1, 2, footer)

        # Bottom-right (below the double rule): spinner + elapsed / total time
        if state == "running" and self.current is not None:
            spin = self.SPINNER[int(time.time() * 8) % len(self.SPINNER)]
            elapsed = int(time.time() - self.started) if self.started else 0
            tail = f"{spin} {elapsed}s "
            self._put(h - 1, max(0, w - len(tail) - 1), tail, self.attr_sel)
        elif state == "done" and self.total_start:
            total = int(time.time() - self.total_start)
            tail = f"✅ {total}s "
            self._put(h - 1, max(0, w - len(tail) - 1), tail, self.attr_ok)
        s.refresh()

    # ── Execution ──
    def _tick(self, stop):
        """Periodic background redraw to keep spinner / progress / elapsed time updated."""
        with contextlib.suppress(Exception):
            while not stop.wait(0.2):
                if self.current is None or self.stopping:
                    continue
                self._draw("running")

    def _run(self):
        from .shell import Shell

        self._init_colors()
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        self.results = []
        self.total_start = time.time()
        Shell.progress_hook = self.progress
        try:
            for i, (_label, func) in enumerate(self.items):
                self.current = i
                self.clear_log()
                self.started = time.time()
                self._draw("running")
                stop = threading.Event()
                ticker = threading.Thread(target=self._tick, args=(stop,), daemon=True)
                ticker.start()
                try:
                    res = func()
                except Exception as e:  # noqa: BLE001
                    res = (False, str(e)[:60])
                finally:
                    stop.set()
                    ticker.join(timeout=0.6)
                ok = _ok(res)
                note = res[1] if isinstance(res, tuple) and len(res) > 1 else ""
                self.results.append((ok, note))
                if not ok:
                    break
        finally:
            Shell.progress_hook = None
        self.stopping = True    # stop the background thread before drawing the final frame
        self.current = None
        ok = bool(self.results) and all(r[0] for r in self.results)
        self._draw("done" if ok else "failed")
        if ok:
            if self.hold:
                time.sleep(self.hold)
        else:
            try:
                self.stdscr.getch()
            except curses.error:
                pass
        return ok

    # ── Public API ──
    @classmethod
    def bind(cls, stdscr):
        cls._shared_stdscr = stdscr

    @classmethod
    @contextlib.contextmanager
    def terminal(cls):
        """Temporarily hand the terminal to an external program and come back to the panel.

        Drawing must be suspended; otherwise the spinner thread would paint over
        the other program's UI.
        """
        TaskView._suspended = True
        try:
            curses.endwin()
        except curses.error:
            pass
        try:
            yield
        finally:
            try:
                curses.reset_prog_mode()
                if cls._shared_stdscr is not None:
                    cls._shared_stdscr.clear()
                    cls._shared_stdscr.refresh()
            except curses.error:
                pass
            TaskView._suspended = False

    @classmethod
    def run(cls, title, items, hold=0.6):
        """Run items ([(label, callable)]) one by one; return whether all succeeded.

        A callable returns True/False, or (bool, failure note).
        Without a bound main window (scripts/tests) run sequentially with no UI.
        """
        stdscr = cls._shared_stdscr
        if stdscr is None:
            ok = True
            for _label, func in items:
                res = func()
                if not _ok(res):
                    ok = False
                    break
            return ok

        try:
            curses.reset_prog_mode()
            stdscr.clear()
            stdscr.refresh()
        except curses.error:
            pass
        try:
            return cls(stdscr, title, items, hold)._run()
        finally:
            try:
                stdscr.timeout(-1)
                curses.endwin()
            except curses.error:
                pass
