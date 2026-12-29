"""Update the project itself with git pull inside the repository directory."""
import os
import shlex

from ..config import ROOT_DIR
from ..shell import Shell
from ..status import Status
from ..taskview import TaskView


class UpdateSteps:
    @staticmethod
    def update_archinstall():
        """Pull the latest script with git in the repository directory.

        --ff-only accepts fast-forward merges only; on history conflicts the step
        fails instead of creating a merge. --autostash stashes local changes and
        restores them after pulling. Restart the script after updating.
        """
        repo = shlex.quote(ROOT_DIR)

        def check_repo():
            if not Shell.which("git"):
                return False, "git not found"
            if not os.path.isdir(os.path.join(ROOT_DIR, ".git")):
                return False, f"{ROOT_DIR} is not a git checkout"
            return True

        def pull():
            ok, out = Shell.quiet(f"git -C {repo} pull --ff-only --autostash")
            if not ok:
                return False, Shell.brief(out)
            _, head = Shell.capture_all(
                f"git -C {repo} log -1 --pretty=%h\\ %s")
            return True, head

        ok = TaskView.run("Update ArchInstall", [
            ("Check git repository", check_repo),
            ("git pull --ff-only --autostash", pull),
        ])
        Status.set("✅ ArchInstall updated — restart the script" if ok
                   else "❌ Update failed (local conflict or no network)")
        return ok
