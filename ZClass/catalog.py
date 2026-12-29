"""Category catalog: assemble step classes into interactive categories."""
from .model import Category, Step
from .steps.auxiliary import AuxiliarySteps
from .steps.disk import DiskSteps
from .steps.system import SystemSteps
from .steps.update import UpdateSteps
from .steps.user import UserSteps


class Catalog:
    @staticmethod
    def build():
        return [
            Category("Disk Setup", [
                Step("Select Disk, Firmware & Bootloader", DiskSteps.select_disk),
                Step("Install & Partition (Format & Mount)", DiskSteps.run),
            ], warning=[
                "⚠️ Select the target disk and bootloader first",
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
            Category("Auxiliary Tools", [
                Step("Auto Repair Boot (initramfs + bootloader)", AuxiliarySteps.repair_boot),
                Step("Change Password", AuxiliarySteps.change_password),
            ], warning=[
                "⚠️ Operates on the installed system mounted at /mnt (live ISO environment)",
                "⚠️ If /mnt is not mounted, the step will try to mount ROOT/EFI by label or ask you to choose",
            ]),
            Category("Update ArchInstall", [
                Step("Update ArchInstall", UpdateSteps.update_archinstall),
            ]),
        ]
