"""Generic scrollable list widget (curses) for interactive steps."""
import curses
import unicodedata
from typing import ClassVar


def _trunc(s, cells):
    """Truncate by display width; return (truncated text, used cells)."""
    used = 0
    out = []
    for ch in s:
        cw = 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
        if used + cw > cells:
            break
        out.append(ch)
        used += cw
    return "".join(out), used


class FreeText(str):
    """Special value returned when the user wants the typed text used as a command (Tab or Enter with no match)."""


class TextPrompt:
    """Single-line text input (Enter confirms, Esc cancels).

    Uses the same shared-window mechanism as Picker to avoid nested initscr/endwin.
    Returns the entered string (may be empty); returns None on cancel.
    """

    SEQ: ClassVar = {
        "[A": "up", "OA": "up", "[B": "down", "OB": "down",
        "[C": "right", "OC": "right", "[D": "left", "OD": "left",
        "[H": "home", "OH": "home", "[1~": "home", "[7~": "home",
        "[F": "end", "OF": "end", "[4~": "end", "[8~": "end",
        "[3~": "delete",
    }

    def __init__(self, stdscr, title, initial="", subtitle="", notice="", secret=False, back=False):
        self.stdscr = stdscr
        self.title = title
        self.subtitle = subtitle
        self.notice = notice
        self.secret = secret
        self.back = back
        self.text = initial
        self.pos = len(initial)
        self.offset = 0          # text scroll offset (in characters)
        self.attr_warn = curses.A_BOLD

    # ── Drawing ──
    def _put(self, y, x, text, attr=0, maxcells=None, fill=False):
        s = self.stdscr
        h, w = s.getmaxyx()
        if y < 0 or y >= h or x >= w - 1:
            return
        avail = w - 1 - x
        if maxcells is not None:
            avail = min(avail, maxcells)
        if avail <= 0:
            return
        text, used = _trunc(text, avail)
        if fill and used < avail:
            text += " " * (avail - used)
        try:
            s.addstr(y, x, text, attr)
        except curses.error:
            pass

    def _draw(self):
        s = self.stdscr
        s.erase()
        h, w = s.getmaxyx()
        if h < 6 or w < 30:
            self._put(0, 0, "Terminal too small (need >= 30x6)", curses.A_BOLD)
            s.refresh()
            return

        y = 0
        self._put(y, 1, self.title, curses.A_BOLD)
        y += 1
        if self.subtitle:
            self._put(y, 1, self.subtitle)
            y += 1
        if self.notice:
            self._put(y, 1, self.notice, self.attr_warn)
            y += 1
        y += 1

        label = "Password >> " if self.secret else "Input >> "
        self._put(y, 1, label, curses.A_BOLD)
        # label may contain non-ASCII: column position must use display width, not char count
        label_w = _trunc(label, 1 << 20)[1]

        # scroll by display width to keep the cursor visible; mask in password mode
        shown = "•" * len(self.text) if self.secret else self.text
        avail = max(4, w - 3 - label_w)
        while (self.offset < self.pos
               and _trunc(shown[self.offset:self.pos], avail)[1] >= avail - 1):
            self.offset += 1
        self._put(y, 1 + label_w, shown[self.offset:] + "  ")

        cursor_x = 1 + label_w + _trunc(shown[self.offset:self.pos], avail)[1]
        try:
            s.move(y, min(cursor_x, w - 2))
            curses.curs_set(1)
        except curses.error:
            pass

        self._put(h - 2, 0, "═" * (w - 1))
        if self.back:
            hint = "Enter save  •  ←/→ move  •  Backspace delete  •  Esc back"
        else:
            hint = "Enter save  •  ←/→ move  •  Backspace delete  •  Esc cancel"
        self._put(h - 1, 1, hint)
        s.refresh()

    # ── Arrow key parsing ──
    def _read_escape(self):
        self.stdscr.timeout(15)
        seq = ""
        try:
            while len(seq) < 4:
                try:
                    nxt = self.stdscr.get_wch()
                except curses.error:
                    break
                if isinstance(nxt, int):
                    return {curses.KEY_LEFT: "left", curses.KEY_RIGHT: "right",
                            curses.KEY_HOME: "home", curses.KEY_END: "end",
                            curses.KEY_DC: "delete", curses.KEY_BACKSPACE: "back"}.get(nxt)
                seq += nxt
                if seq in self.SEQ:
                    break
        finally:
            self.stdscr.timeout(40)
        if not seq:
            return "esc"
        return self.SEQ.get(seq)

    def run(self):
        self.stdscr.keypad(True)
        try:
            curses.set_escdelay(25)
        except (AttributeError, curses.error):
            pass
        self.stdscr.timeout(40)
        try:
            while True:
                self._draw()
                try:
                    ch = self.stdscr.get_wch()
                except curses.error:
                    continue

                if isinstance(ch, int):
                    action = {curses.KEY_ENTER: "enter", curses.KEY_BACKSPACE: "back",
                              curses.KEY_DC: "delete", curses.KEY_LEFT: "left",
                              curses.KEY_RIGHT: "right", curses.KEY_HOME: "home",
                              curses.KEY_END: "end"}.get(ch)
                elif ch == "\x1b":
                    action = self._read_escape()
                elif ch in ("\n", "\r"):
                    action = "enter"
                elif ch in ("\x7f", "\x08"):
                    action = "back"
                elif ch == "\x15":          # Ctrl-U clear
                    self.text, self.pos, self.offset = "", 0, 0
                    continue
                elif ch.isprintable():
                    self.text = self.text[:self.pos] + ch + self.text[self.pos:]
                    self.pos += 1
                    self.notice = ""
                    continue
                else:
                    action = None

                if action == "enter":
                    return self.text
                if action == "esc":
                    return None
                if action == "back" and self.pos > 0:
                    self.text = self.text[:self.pos - 1] + self.text[self.pos:]
                    self.pos -= 1
                elif action == "delete" and self.pos < len(self.text):
                    self.text = self.text[:self.pos] + self.text[self.pos + 1:]
                elif action == "left":
                    self.pos = max(0, self.pos - 1)
                elif action == "right":
                    self.pos = min(len(self.text), self.pos + 1)
                if action == "home":
                    self.pos = 0
                elif action == "end":
                    self.pos = len(self.text)
                self.offset = min(self.offset, self.pos)
        finally:
            try:
                curses.curs_set(0)
                self.stdscr.timeout(-1)
            except curses.error:
                pass


def _wrap(s, cells):
    """Wrap by display width while preserving content; return list of lines."""
    lines = []
    cur = []
    used = 0
    for ch in s:
        cw = 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
        if used + cw > cells and cur:
            lines.append("".join(cur))
            cur = []
            used = 0
        cur.append(ch)
        used += cw
    lines.append("".join(cur))
    return lines or [""]


class Notice:
    """Simple message box: title + multi-line message + back button (same theme as Picker)."""

    PAIR = 20
    PAIR_WARN = 21

    def __init__(self, stdscr, title, lines, button="Back"):
        self.stdscr = stdscr
        self.title = title
        self.lines = lines
        self.button = button

    def _init_colors(self):
        if not curses.has_colors():
            return
        try:
            curses.init_pair(self.PAIR, curses.COLOR_CYAN, -1)
            curses.init_pair(self.PAIR_WARN, curses.COLOR_YELLOW, -1)
            self.attr_sel = curses.color_pair(self.PAIR) | curses.A_REVERSE
            self.attr_warn = curses.color_pair(self.PAIR_WARN) | curses.A_BOLD
        except curses.error:
            self.attr_sel = curses.A_REVERSE
            self.attr_warn = curses.A_BOLD

    def _attr_sel(self):
        return getattr(self, "attr_sel", curses.A_REVERSE)

    def _put(self, y, x, text, attr=0, maxcells=None, fill=False):
        s = self.stdscr
        h, w = s.getmaxyx()
        if y < 0 or y >= h or x >= w - 1:
            return
        avail = w - 1 - x
        if maxcells is not None:
            avail = min(avail, maxcells)
        if avail <= 0:
            return
        text, used = _trunc(text, avail)
        if fill and used < avail:
            text += " " * (avail - used)
        try:
            s.addstr(y, x, text, attr)
        except curses.error:
            pass

    def _draw(self):
        s = self.stdscr
        s.erase()
        h, w = s.getmaxyx()
        if h < 6 or w < 30:
            self._put(0, 0, "Terminal too small (need >= 30x6)", curses.A_BOLD)
            s.refresh()
            return
        y = 0
        if self.title:
            self._put(y, 1, self.title, curses.A_BOLD)
            y += 1
        for x in range(w - 1):
            self._put(y, x, "─")
        y += 1
        for raw in self.lines:
            for line in _wrap(raw, max(10, w - 4)):
                self._put(y, 1, line)
                y += 1
        y += 1
        self._put(y, 0, f" ▸ {self.button}", self._attr_sel(), maxcells=w - 1, fill=True)
        footer_y = h - 2
        self._put(footer_y, 0, "═" * (w - 1))
        self._put(footer_y + 1, 1, "Enter back  •  Esc back")
        s.refresh()

    def run(self):
        self.stdscr.keypad(True)
        try:
            curses.set_escdelay(25)
        except (AttributeError, curses.error):
            pass
        self._init_colors()
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        self.stdscr.timeout(-1)
        try:
            while True:
                self._draw()
                try:
                    ch = self.stdscr.get_wch()
                except curses.error:
                    continue
                if isinstance(ch, int):
                    if ch == curses.KEY_ENTER:
                        return True
                    continue
                if ch in ("\n", "\r", "\x1b", " ", "q", "Q"):
                    return True
        except (KeyboardInterrupt, curses.error):
            return False


class Picker:
    PAIR = 20  # separate from main UI color pairs
    PAIR_WARN = 21
    last_query = ""  # last filter query (remembered by callers)
    _shared_stdscr = None  # reused by pickers after the main UI calls bind()

    def __init__(self, stdscr, title, items, initial=0, query="", allow_free=False,
                 subtitle="", notice="", show_filter=True, multi=False, preselected=None):
        self.stdscr = stdscr
        self.title = title
        self.items = items  # [(primary text, secondary text), ...]
        self.query = query
        self.sel = 0
        self.offset = 0
        self.want = initial  # initial item index; re-located after filtering
        self.allow_free = allow_free  # allow typed text to be used as an out-of-list command
        self.subtitle = subtitle  # one-line description under the title
        self.notice = notice  # yellow notice line (e.g. "command not found")
        self.show_filter = show_filter  # False hides the filter line and ignores text input
        self.multi = multi  # True: Space toggles checks; Enter returns checked indexes
        self.checked: set[int] = set(preselected or ())

    # ── Colors ──
    def _init_colors(self):
        if not curses.has_colors():
            return
        try:
            curses.start_color()
            curses.init_pair(self.PAIR, curses.COLOR_CYAN, -1)
            curses.init_pair(self.PAIR_WARN, curses.COLOR_YELLOW, -1)
            self.attr_sel = curses.color_pair(self.PAIR) | curses.A_REVERSE
            self.attr_warn = curses.color_pair(self.PAIR_WARN) | curses.A_BOLD
        except curses.error:
            self.attr_sel = curses.A_REVERSE
            self.attr_warn = curses.A_BOLD

    def _attr_sel(self):
        return getattr(self, "attr_sel", curses.A_REVERSE)

    def _attr_warn(self):
        return getattr(self, "attr_warn", curses.A_BOLD)

    # ── Filtering ──
    def _matches(self):
        q = self.query.lower()
        if not q:
            return list(range(len(self.items)))
        out = []
        for i, (label, sub) in enumerate(self.items):
            if q in label.lower() or q in (sub or "").lower():
                out.append(i)
        return out

    # ── Drawing ──
    def _draw(self, matches):
        s = self.stdscr
        s.erase()
        h, w = s.getmaxyx()
        if h < 8 or w < 30:
            self._put(0, 0, "Terminal too small (need >= 30x8)", curses.A_BOLD)
            s.refresh()
            return

        y = 0
        self._put(y, 1, self.title, curses.A_BOLD)
        y += 1
        if self.subtitle:
            self._put(y, 1, self.subtitle)
            y += 1
        if self.show_filter:
            prompt = "Filter: "
            self._put(y, 1, prompt + self.query + "_")
            count = f"{len(matches)}/{len(self.items)}"
            self._put(y, max(1, w - 2 - len(count)), count)
            y += 1
        for x in range(w - 1):
            self._put(y, x, "─")
        y += 1
        if self.notice:
            self._put(y, 1, self.notice, self._attr_warn())
            y += 1

        body_top = y
        footer_y = h - 2
        body_h = max(0, footer_y - body_top)

        if matches and body_h > 0:
            if self.sel < self.offset:
                self.offset = self.sel
            elif self.sel >= self.offset + body_h:
                self.offset = self.sel - body_h + 1
            self.offset = max(0, min(self.offset, max(0, len(matches) - body_h)))
            for row in range(body_h):
                fi = self.offset + row
                if fi >= len(matches):
                    break
                label, sub = self.items[matches[fi]]
                attr = self._attr_sel() if fi == self.sel else 0
                prefix = ""
                if self.multi:
                    prefix = "[x] " if matches[fi] in self.checked else "[ ] "
                text = f" {prefix}{label}"
                if sub:
                    text += f"  ({sub})"
                self._put(body_top + row, 0, text, attr, maxcells=w - 1,
                          fill=(fi == self.sel))
        elif body_h > 0 and not self.notice:
            if self.allow_free and self.query.strip():
                self._put(body_top, 1, f"No match — Enter/Tab uses “{self.query.strip()}”",
                          curses.A_BOLD)
                self._put(body_top + 1, 1, "A full path (e.g. /usr/bin/xxx) works too")
            else:
                self._put(body_top, 1, "No match", curses.A_BOLD)

        if self.offset > 0:
            self._put(body_top, max(0, w - 2), "↑")
        if self.offset + body_h < len(matches):
            self._put(footer_y - 1, max(0, w - 2), "↓")

        self._put(footer_y, 0, "═" * (w - 1))
        if self.multi:
            hint = "↑/↓ select  •  Space check/uncheck  •  Enter confirm  •  Esc cancel"
            if self.show_filter:
                hint = "↑/↓ select  •  type to filter  •  Space check/uncheck  •  Enter confirm  •  Esc cancel"
        elif self.allow_free:
            hint = "↑/↓ select  •  type to filter  •  Tab use as command  •  Enter ok  •  Esc cancel"
        elif self.show_filter:
            hint = "↑/↓ select  •  type to filter  •  Enter ok  •  Esc cancel"
        else:
            hint = "↑/↓ select  •  Enter ok  •  Esc cancel"
        self._put(footer_y + 1, 1, hint)
        s.refresh()

    def _put(self, y, x, text, attr=0, maxcells=None, fill=False):
        s = self.stdscr
        h, w = s.getmaxyx()
        if y < 0 or y >= h or x >= w - 1:
            return
        avail = w - 1 - x
        if maxcells is not None:
            avail = min(avail, maxcells)
        if avail <= 0:
            return
        text, used = _trunc(text, avail)
        if fill and used < avail:
            text += " " * (avail - used)
        try:
            s.addstr(y, x, text, attr)
        except curses.error:
            pass

    # ── Key parsing (does not depend on terminfo arrow-key translation) ──
    SEQ: ClassVar[dict] = {
        "[A": "up", "OA": "up",
        "[B": "down", "OB": "down",
        "[5~": "pgup", "[6~": "pgdn",
        "[H": "home", "OH": "home", "[1~": "home", "[7~": "home",
        "[F": "end", "OF": "end", "[4~": "end", "[8~": "end",
    }

    def _read_escape(self):
        """Read and parse an arrow-key sequence after ESC; return action, or 'esc' for a lone ESC."""
        self.stdscr.timeout(15)
        seq = ""
        try:
            while len(seq) < 4:
                try:
                    nxt = self.stdscr.get_wch()
                except curses.error:
                    break
                if isinstance(nxt, int):
                    return {curses.KEY_UP: "up", curses.KEY_DOWN: "down",
                            curses.KEY_PPAGE: "pgup", curses.KEY_NPAGE: "pgdn",
                            curses.KEY_HOME: "home", curses.KEY_END: "end"}.get(nxt)
                seq += nxt
                if seq in self.SEQ:
                    break
        finally:
            self.stdscr.timeout(40)
        if not seq:
            return "esc"
        return self.SEQ.get(seq)

    # ── Main loop ──
    def run(self):
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        self.stdscr.keypad(True)
        try:
            curses.set_escdelay(25)
        except (AttributeError, curses.error):
            pass
        self._init_colors()
        self.stdscr.timeout(40)

        while True:
            matches = self._matches()
            n = len(matches)
            if self.want is not None:
                # First draw: map the previous selection to the current (possibly filtered) list
                self.sel = matches.index(self.want) if self.want in matches else 0
                self.want = None
            if n:
                self.sel = max(0, min(self.sel, n - 1))
            else:
                self.sel = 0
            self._draw(matches)

            try:
                ch = self.stdscr.get_wch()
            except curses.error:
                continue

            if isinstance(ch, int):
                action = {curses.KEY_UP: "up", curses.KEY_DOWN: "down",
                          curses.KEY_PPAGE: "pgup", curses.KEY_NPAGE: "pgdn",
                          curses.KEY_HOME: "home", curses.KEY_END: "end",
                          curses.KEY_ENTER: "enter", curses.KEY_BACKSPACE: "back",
                          curses.KEY_DC: "back", curses.KEY_RESIZE: "resize",
                          curses.KEY_BTAB: "free"}.get(ch)
            elif ch == "\x1b":
                action = self._read_escape()
            elif ch == "\t":
                action = "free"
            elif ch in ("\n", "\r"):
                action = "enter"
            elif ch in ("\x7f", "\x08"):
                action = "back"
            elif ch == " " and self.multi:
                action = "toggle"
            elif ch.isprintable():
                if self.show_filter:
                    self.query += ch
                    self.notice = ""
                continue
            else:
                action = None

            if action == "up":
                self.sel -= 1
            elif action == "down":
                self.sel += 1
            elif action == "pgup":
                self.sel -= 10
            elif action == "pgdn":
                self.sel += 10
            elif action == "home":
                self.sel = 0
            elif action == "end":
                self.sel = n - 1 if n else 0
            elif action == "back":
                if self.show_filter:
                    self.query = self.query[:-1]
                    self.notice = ""
            elif action == "toggle":
                if self.multi and n:
                    item = matches[self.sel]
                    if item in self.checked:
                        self.checked.discard(item)
                    else:
                        self.checked.add(item)
                    self.notice = ""
            elif action == "resize":
                self.offset = 0
            elif action == "enter":
                if self.multi:
                    if self.checked:
                        return sorted(self.checked)
                    self.notice = "Check at least one item (Esc to cancel)"
                elif n:
                    return matches[self.sel]
                elif self.allow_free and self.query.strip():
                    return FreeText(self.query)
            elif action == "free":
                if self.allow_free and self.query.strip():
                    return FreeText(self.query)
            elif action == "esc":
                return None

    # ── Public API ──
    @classmethod
    def bind(cls, stdscr):
        """Called by the main UI: let pickers reuse the main window to avoid nested initscr/endwin."""
        cls._shared_stdscr = stdscr

    @classmethod
    def choose(cls, title, items, initial=0, query="", allow_free=False,
               subtitle="", notice="", show_filter=True, multi=False, preselected=None):
        """Show a scrollable list; return selected index, FreeText (typed text as command), or None (cancel).

        initial:     initially highlighted item index (remembers the last selection)
        query:      initial filter text (also remembered)
        allow_free: allow Tab (or Enter with no match) to use typed text as an out-of-list command
        subtitle:   description line under the title (shown inside the UI)
        notice:     yellow notice line (e.g. "command not found"); cleared when the query changes
        multi:      True shows checkboxes; Space toggles; Enter returns checked indexes
        preselected: initial checked indexes when multi=True
        After the call, Picker.last_query holds the filter text.
        """
        if cls._shared_stdscr is not None:
            return cls._choose_shared(cls._shared_stdscr, title, items, initial, query,
                                      allow_free, subtitle, notice, show_filter, multi,
                                      preselected)
        return cls._choose_standalone(title, items, initial, query, allow_free,
                                      subtitle, notice, show_filter, multi, preselected)

    @classmethod
    def message(cls, title, lines, button="Back"):
        """Show a simple message box (no filter bar); Enter/Esc/q returns."""
        if isinstance(lines, str):
            lines = lines.splitlines()
        if cls._shared_stdscr is not None:
            stdscr = cls._shared_stdscr
            try:
                curses.reset_prog_mode()
                stdscr.clear()
                stdscr.refresh()
            except curses.error:
                pass
            try:
                return Notice(stdscr, title, lines, button).run()
            except (KeyboardInterrupt, curses.error):
                return False
            finally:
                try:
                    stdscr.timeout(-1)
                    curses.endwin()
                except curses.error:
                    pass

        def main(stdscr):
            return Notice(stdscr, title, lines, button).run()

        try:
            return curses.wrapper(main)
        except (KeyboardInterrupt, curses.error):
            return False

    @classmethod
    def prompt(cls, title, initial="", subtitle="", notice="", secret=False, back=False):
        """Show a single-line input box; return the text (may be empty), or None on cancel."""
        if cls._shared_stdscr is not None:
            stdscr = cls._shared_stdscr
            try:
                curses.reset_prog_mode()
                stdscr.clear()
                stdscr.refresh()
            except curses.error:
                pass
            tp = TextPrompt(stdscr, title, initial, subtitle, notice, secret=secret, back=back)
            try:
                return tp.run()
            except (KeyboardInterrupt, curses.error):
                return None
            finally:
                try:
                    stdscr.timeout(-1)
                    curses.endwin()
                except curses.error:
                    pass
        holder = {}

        def main(stdscr):
            tp = TextPrompt(stdscr, title, initial, subtitle, notice, secret=secret, back=back)
            holder["p"] = tp
            return tp.run()

        try:
            return curses.wrapper(main)
        except (KeyboardInterrupt, curses.error):
            return None

    @classmethod
    def secret(cls, title, subtitle="", notice=""):
        """Show a password input box (masked); return the password, or None on cancel."""
        return cls.prompt(title, initial="", subtitle=subtitle, notice=notice, secret=True)

    @classmethod
    def _choose_shared(cls, stdscr, title, items, initial, query, allow_free, subtitle, notice,
                       show_filter=True, multi=False, preselected=None):
        """Reuse the main window: steps already called endwin(), so reset then endwin again."""
        try:
            curses.reset_prog_mode()
            stdscr.clear()
            stdscr.refresh()
        except curses.error:
            pass
        p = Picker(stdscr, title, items, initial, query, allow_free, subtitle, notice,
                   show_filter, multi, preselected)
        result = None
        try:
            result = p.run()
        except (KeyboardInterrupt, curses.error):
            result = None
        finally:
            cls.last_query = p.query
            try:
                stdscr.timeout(-1)
                curses.endwin()
            except curses.error:
                pass
        return result

    @classmethod
    def _choose_standalone(cls, title, items, initial, query, allow_free, subtitle, notice,
                           show_filter=True, multi=False, preselected=None):
        """No main UI: open a screen of our own (scripts/tests)."""
        holder = {}

        def main(stdscr):
            p = Picker(stdscr, title, items, initial, query, allow_free, subtitle, notice,
                       show_filter, multi, preselected)
            holder["p"] = p
            return p.run()

        try:
            result = curses.wrapper(main)
        except (KeyboardInterrupt, curses.error):
            result = None
        p = holder.get("p")
        cls.last_query = p.query if p is not None else query
        return result
