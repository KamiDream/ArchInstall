"""分类目录：把各步骤类组装成可交互的分类列表。"""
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
            Category("安装准备 / Preparation", [
                Step("风险确认与依赖检查 / Risk Disclaimer & Prerequisites",
                     PrepareSteps.risk_and_prereqs),
                Step("选择磁盘、固件与引导 / Select Disk, Firmware & Bootloader",
                     PrepareSteps.select_disk),
            ], warning=[
                "⚠️ 后续步骤会对目标磁盘执行不可逆的破坏性操作 / later steps perform irreversible destructive operations",
                "⚠️ 请先确认已备份所有重要数据 / make sure all important data is backed up",
            ]),
            Category("磁盘安装 / Disk Setup", [
                Step("安装与分区（格式化并挂载）/ Install & Partition (Format & Mount)",
                     DiskSteps.run),
            ], warning=[
                "⚠️ Clean Install 会擦除整块磁盘；Reinstall 保留 /home 但重建 boot/swap/root",
                "⚠️ Clean install wipes the whole disk; reinstall keeps /home but recreates boot/swap/root",
                "⚠️ 分区后自动格式化、创建 btrfs 子卷并挂载到 /mnt / after partitioning: format, create subvolumes and mount at /mnt",
            ]),
            Category("系统配置 / System Setup", [
                Step("安装基础系统 / Install Base System (Timezone, Locale)",
                     SystemSteps.base_install),
                Step("配置主机名 / Configure Hostname", SystemSteps.hostname),
                Step("安装引导加载程序 / Install Bootloader", SystemSteps.bootloader),
                Step("启用系统服务 / Enable Services (initramfs + sudo)", SystemSteps.services),
            ], warning=[
                "⚠️ 需要先完成「磁盘安装」中的挂载 / requires Disk Setup to be mounted first",
                "⚠️ 基础系统安装会使用 12 个国内镜像源并启用并行下载 / base install writes 12 CN mirrors and ParallelDownloads",
            ]),
            Category("用户设置 / User Settings", [
                Step("设置 root 密码 / Set Root Password", UserSteps.root_password),
                Step("创建普通用户并完成 / Create User & Finish (Reboot)", UserSteps.create_user),
            ]),
            Category("更新 ArchInstall / Update ArchInstall", [
                Step("更新 ArchInstall / Update ArchInstall", UpdateSteps.update_archinstall),
            ]),
        ]
