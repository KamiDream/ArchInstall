"""Shell command execution and file I/O helpers."""
import os
import pty
import re
import select
import shlex
import shutil
import struct
import subprocess
import sys
import termios
import tty
from collections.abc import Callable
from typing import ClassVar

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
PTY_COLS = 120


class Shell:
    # Set by TaskView when a task panel is active, to stream output lines as progress
    progress_hook: ClassVar[Callable[[str], None] | None] = None

    @staticmethod
    def run(cmd):
        """Run a shell command in the current terminal (after curses exited), inheriting stdio."""
        return subprocess.run(cmd, shell=True, executable="/bin/bash", check=False).returncode

    @staticmethod
    def run_input(cmd_list, data):
        """Run a command with data on stdin (e.g. chpasswd in arch-chroot); return (ok, output)."""
        try:
            r = subprocess.run(cmd_list, input=data, text=True, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, check=False)
            return r.returncode == 0, (r.stdout or "").strip()
        except OSError as exc:
            return False, str(exc)

    @staticmethod
    def parallel(tasks):
        """Run [(name, command)] concurrently and wait for all; return (all_ok, failure note)."""
        procs = []
        for name, cmd in tasks:
            proc = subprocess.Popen(
                cmd, shell=True, executable="/bin/bash",
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
            )
            procs.append((name, proc))
        failed = []
        for name, proc in procs:
            out, _ = proc.communicate()
            if proc.returncode != 0:
                failed.append(f"{name}: {Shell.brief(out or '')}")
        if failed:
            return False, "; ".join(failed)[:120]
        return True

    @staticmethod
    def ok(cmd):
        """Run a command and return only whether it succeeded (silent)."""
        return subprocess.run(
            cmd, shell=True, executable="/bin/bash",
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
        ).returncode == 0

    @staticmethod
    def capture(cmd):
        """Run a command and capture stdout."""
        return subprocess.run(
            cmd, shell=True, executable="/bin/bash",
            capture_output=True, text=True, check=False,
        ).stdout

    @staticmethod
    def capture_all(cmd):
        """Run a command and capture stdout+stderr; return (returncode, text)."""
        r = subprocess.run(
            cmd, shell=True, executable="/bin/bash",
            capture_output=True, text=True, errors="replace", check=False,
        )
        return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()

    @staticmethod
    def _feed(buf, chunk, on_line):
        """Append chunk to buf and split lines on \\r / \\n, invoking on_line; return (rest, last line)."""
        buf += chunk
        tail = ""
        while True:
            cuts = [i for i in (buf.find(b"\n"), buf.find(b"\r")) if i >= 0]
            if not cuts:
                break
            idx = min(cuts)
            line = ANSI.sub("", buf[:idx].decode("utf-8", "replace")).strip()
            buf = buf[idx + 1:]
            if line:
                tail = line
                if on_line:
                    on_line(line)
        return buf, tail

    @classmethod
    def _stream_pipe(cls, cmd, on_line=None):
        """Read a pipe (no tty) line by line; return (ok, last line)."""
        proc = subprocess.Popen(
            cmd, shell=True, executable="/bin/bash", stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0,
        )
        buf = b""
        tail = ""
        if proc.stdout is not None:
            while True:
                chunk = proc.stdout.read(8192)
                if not chunk:
                    break
                buf, new_tail = cls._feed(buf, chunk, on_line)
                tail = new_tail or tail
        if buf.strip():
            line = ANSI.sub("", buf.decode("utf-8", "replace")).strip()
            if line:
                tail = line
                if on_line:
                    on_line(line)
        proc.wait()
        return proc.returncode == 0, tail

    @staticmethod
    def stream(cmd, on_line=None):
        """Read command output line by line (not written to terminal); return (ok, last line).

        The command runs on a temporary pty: pacman and git only print progress
        bars with percentage, size and speed when isatty() is true. Give them a
        fake terminal and split lines on \\r / \\n ourselves.
        """
        master, slave = pty.openpty()
        try:
            # Give the pty a sensible width; otherwise pacman thinks it is 0 wide and skips the bar
            try:
                import fcntl
                fcntl.ioctl(slave, termios.TIOCSWINSZ,
                            struct.pack("HHHH", 24, PTY_COLS, 0, 0))
            except OSError:
                pass
            proc = subprocess.Popen(
                cmd, shell=True, executable="/bin/bash",
                stdin=subprocess.DEVNULL, stdout=slave, stderr=slave,
                close_fds=True, start_new_session=True,
            )
            os.close(slave)
            slave = -1
            tail = ""
            buf = b""
            while True:
                try:
                    ready, _, _ = select.select([master], [], [], 0.2)
                    if not ready:
                        if proc.poll() is not None:
                            break
                        continue
                    chunk = os.read(master, 8192)
                except OSError:   # EIO: child exited, pty closed
                    break
                if not chunk:
                    break
                buf, new_tail = Shell._feed(buf, chunk, on_line)
                tail = new_tail or tail
            if buf.strip():
                line = ANSI.sub("", buf.decode("utf-8", "replace")).strip()
                if line:
                    tail = line
                    if on_line:
                        on_line(line)
            proc.wait()
            return proc.returncode == 0, tail
        finally:
            if slave >= 0:
                os.close(slave)
            os.close(master)

    @classmethod
    def quiet(cls, cmd):
        """Run a command and return (ok, tail output); stream progress when a task panel is active.

        Uses a pty so commands show progress bars (only for commands that do not
        invoke sudo themselves, such as git).
        """
        hook = cls.progress_hook
        if hook is not None:
            return cls.stream(cmd, hook)
        rc, out = cls.capture_all(cmd)
        return rc == 0, out

    @classmethod
    def quiet_user(cls, cmd):
        """Run as the current user **without allocating a tty** (e.g. yay / paru).

        AUR helpers call sudo internally; wrapping them in a pty would make sudo use
        a new tty ticket and ask for a password again. Keeping no tty reuses the
        ticket established at startup.
        """
        cls.clear_stale_pacman_lock()
        hook = cls.progress_hook
        if hook is not None:
            return cls._stream_pipe(cmd, hook)
        rc, out = cls.capture_all(cmd)
        return rc == 0, out

    @classmethod
    def run_in_tty(cls, cmd):
        """Run a command in its own pty (guaranteed controlling terminal / /dev/tty)
        and connect its I/O back to the current terminal.

        Useful for interactive install scripts that open /dev/tty themselves.
        """
        stdin_fd = sys.stdin.fileno()
        stdout_fd = sys.stdout.fileno()

        pid, master = pty.fork()
        if pid == 0:  # child: pty is its controlling terminal
            os.execvp("/bin/bash", ["/bin/bash", "-c", cmd])
            os._exit(127)

        # Sync the current terminal size to the pty
        try:
            import fcntl
            winsize = fcntl.ioctl(stdin_fd, termios.TIOCGWINSZ, b"\x00" * 8)
            fcntl.ioctl(master, termios.TIOCSWINSZ, winsize)
        except (OSError, termios.error, ValueError):
            pass

        old = None
        try:
            old = termios.tcgetattr(stdin_fd)
            tty.setraw(stdin_fd)   # forward keys one by one; Ctrl-C goes to the child
        except (OSError, termios.error, ValueError):
            old = None

        try:
            while True:
                try:
                    ready, _, _ = select.select([master, stdin_fd], [], [], 0.2)
                except OSError:
                    break
                if master in ready:
                    try:
                        data = os.read(master, 4096)
                    except OSError:   # EIO: child exited
                        break
                    if not data:
                        break
                    os.write(stdout_fd, data)
                if stdin_fd in ready:
                    try:
                        data = os.read(stdin_fd, 1024)
                    except OSError:
                        data = b""
                    if data:
                        try:
                            os.write(master, data)
                        except OSError:
                            break
        finally:
            if old is not None:
                try:
                    termios.tcsetattr(stdin_fd, termios.TCSADRAIN, old)
                except (OSError, termios.error):
                    pass
            os.close(master)

        try:
            _, status = os.waitpid(pid, 0)
            return os.waitstatus_to_exitcode(status) == 0
        except ChildProcessError:
            return False

    @staticmethod
    def brief(text, limit=60):
        """Compress command output into a one-line failure reason."""
        if "password is required" in text or "askpass" in text:
            return "sudo expired"
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        return lines[-1][:limit] if lines else ""

    @classmethod
    def sudo(cls, cmd):
        """Run as root (non-interactive); return (ok, output).

        Note: when a task panel is active, "output" is only the **last line**
        (used as the progress line); use sudo_capture() for full output.

        sudo tickets are per tty; a new pty (/dev/pts/N) would trigger a password
        prompt each time. Keep the outer context **without a tty** (same ticket as
        sudo -S -v at startup) and wrap the inner command with script for a pty, so
        we get progress bars without password prompts.
        """
        if shutil.which("script"):
            full = f"sudo -n script -qec {shlex.quote(cmd)} /dev/null"
        else:
            full = f"sudo -n {cmd}"
        hook = cls.progress_hook
        if hook is not None:
            return cls._stream_pipe(full, hook)
        rc, out = cls.capture_all(full)
        return rc == 0, out

    @classmethod
    def sudo_capture(cls, cmd):
        """Run as root and return **full output** (unaffected by the task progress hook).

        Shell.sudo() uses _stream_pipe when a task panel is active and returns only
        the last line for progress; use this when output is data to inspect.
        """
        if shutil.which("script"):
            full = f"sudo -n script -qec {shlex.quote(cmd)} /dev/null"
        else:
            full = f"sudo -n {cmd}"
        rc, out = cls.capture_all(full)
        return rc == 0, out

    @classmethod
    def clear_stale_pacman_lock(cls):
        """Remove an unowned /var/lib/pacman/db.lck.

        Timeshift snapshots are created during pacman PreTransaction and therefore
        include db.lck; restoring a snapshot brings the lock back and blocks the
        next pacman run. Delete it only when no pacman/yay/paru process is running,
        to avoid disrupting an active installation.
        """
        lock = "/var/lib/pacman/db.lck"
        if not cls.ok(f"test -e {shlex.quote(lock)}"):
            return False
        if cls.ok("pgrep -x pacman >/dev/null 2>&1 || "
                  "pgrep -x yay >/dev/null 2>&1 || "
                  "pgrep -x paru >/dev/null 2>&1"):
            return False
        if cls.which("fuser") and cls.ok(f"fuser {shlex.quote(lock)} >/dev/null 2>&1"):
            return False
        ok, _ = cls.sudo(f"rm -f {shlex.quote(lock)}")
        return ok

    @classmethod
    def pacman(cls, pkgs, action="-S --needed --noconfirm"):
        """Run a pacman operation (silent); return (ok, output)."""
        cls.clear_stale_pacman_lock()
        return cls.sudo(f"pacman {action} {pkgs}")

    @staticmethod
    def which(name):
        return shutil.which(name) is not None

    @classmethod
    def installed(cls, pkg):
        return cls.ok(f"pacman -Q {pkg} >/dev/null 2>&1")

    @staticmethod
    def wait_key(msg="Press Enter to continue"):
        """Wait for a single key: Enter continues (True); q or ESC returns (False). ESC is immediate."""
        label = f"  [{msg}]  Enter continue · q/ESC back  "
        fd = -1
        old = None
        try:
            fd = sys.stdin.fileno()
            if not os.isatty(fd):
                raise OSError("stdin is not a tty")
            old = termios.tcgetattr(fd)
            tty.setcbreak(fd)
            mode = termios.tcgetattr(fd)
            mode[3] &= ~termios.ECHO  # do not echo keys (Ctrl-C still interrupts)
            termios.tcsetattr(fd, termios.TCSADRAIN, mode)
        except (OSError, ValueError, termios.error):
            try:
                input(label)
            except EOFError:
                pass
            return True
        try:
            sys.stdout.write(label)
            sys.stdout.flush()
            while True:
                ch = sys.stdin.read(1)
                if ch in ("", "\n", "\r"):
                    return True
                if ch in ("q", "Q", "\x1b"):
                    return False
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
            sys.stdout.write("\n")
            sys.stdout.flush()

    @staticmethod
    def prompt(msg="Press Enter to continue"):
        """Wait for a key: Enter continues (True); q or ESC returns (False)."""
        return Shell.wait_key(msg)

    @staticmethod
    def sudo_write(path, content, append=False):
        args = ["sudo", "tee"] + (["-a"] if append else []) + [path]
        subprocess.run(args, input=content, text=True, stdout=subprocess.DEVNULL, check=False)

    @staticmethod
    def write_file(path, content, append=False):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a" if append else "w", encoding="utf-8") as f:
            f.write(content)

    @staticmethod
    def read_file(path):
        try:
            with open(path, encoding="utf-8") as f:
                return f.read()
        except FileNotFoundError:
            return ""
