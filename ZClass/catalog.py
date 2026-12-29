"""Category catalog: assemble step classes into interactive categories."""
from .model import Category, Step
from .steps.disk import DiskSteps
from .steps.prepare import PrepareSteps
from .steps.system import SystemSteps
from .steps.update import UpdateSteps
from .steps.user import UserSteps


class Catalog:
    @staticmethod
    def build():
        return [
            Category("Preparation", [
                Step("Risk Disclaimer & Prerequisites",
                     PrepareSteps.risk_and_prereqs),
                Step("Select Disk, Firmware & Bootloader",
                     PrepareSteps.select_disk),
            ], warning=[
                "⚠️ Later steps perform irreversible destructive disk operations",
                "⚠️ Make sure all important data is backed up",
            ]),
            Category("Disk Setup", [
                Step("Install & Partition (Format & Mount)",
                     DiskSteps.run),
            ], warning=[
                "⚠️ Clean install wipes the whole disk; reinstall keeps /home but recreates boot/swap/root",
                "⚠️ After partitioning: format, create btrfs subvolumes and mount at /mnt automatically",
            ]),
            Category("System Setup", [
                Step("Install Base System (Timezone, Locale)",
                     SystemSteps.base_install),
                Step("Configure Hostname", SystemSteps.hostname),
                Step("Install Bootloader", SystemSteps.bootloader),
                Step("Enable Services (initramfs + sudo)", SystemSteps.services),
            ], warning=[
                "⚠️ Requires Disk Setup (mounted at /mnt) first",
                "⚠️ Base install writes 12 China mirrors and enables ParallelDownloads",
            ]),
            Category("User Settings", [
                Step("Set Root Password", UserSteps.root_password),
                Step("Create User & Finish (Reboot)", UserSteps.create_user),
            ]),
            Category("Update ArchInstall", [
                Step("Update ArchInstall", UpdateSteps.update_archinstall),
            ]),
        ]
