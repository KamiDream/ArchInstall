# 🚀 ArchInstall

**EN** — Interactive Arch Linux installer built with Python 3 + stdlib `curses` (no third-party dependencies), an alternative to `archinstall`.
**ZH** — 基于 Python 3 + 标准库 `curses`（零第三方依赖）的交互式 Arch Linux 安装器，用于替代 `archinstall`。

界面与代码组织方式与 [ArchInit](https://github.com/KamiDream/ArchInit) 保持一致：`ArchInstall_KamiDream` 品牌启动页、两栏分类/步骤导航、步骤内选择器与任务进度面板。提供从磁盘分区、格式化、基础系统安装到系统配置的完整安装流程。

---

> ⚠️ **免责声明 / Disclaimer**
>
> **使用本项目即表示您已接受并同意自行承担一切风险。**
> **By using this project, you acknowledge and agree to assume all risks.**
>
> · 本程序会对磁盘执行**不可逆的破坏性操作**（包括擦除分区表、格式化分区），可能导致数据永久丢失。
> · 作者不承担因使用本程序造成的任何直接或间接损失、数据丢失、系统损坏或其他后果的责任。
> · 在运行本程序之前，请务必备份所有重要数据。
>
> · This program performs **irreversible destructive operations** on disks (including wiping partition tables and formatting partitions), which may cause permanent data loss.
> · The author is not liable for any direct or indirect damages, data loss, system damage, or other consequences arising from its use.
> · Back up all important data before running this program.

---

## 🖥️ 系统要求 / System Requirements

- **Arch Linux 安装 ISO 环境**（Live 环境，以 `root` 身份运行）
- **Python 3**（标准库自带 `curses`，ISO 默认已安装 / bundled with the ISO）
- 以下命令可用 / required commands:
  `lsblk`, `sgdisk`, `mkfs.fat`, `mkfs.btrfs`, `mkswap`, `parted`, `bc`, `btrfs`
- 建议网络连接正常（用于 `pacstrap` 下载软件包）
- **必须以 root 身份运行 / must run as root**

## 🚀 使用方法 / Usage

### ⭐ 推荐：直接构建自定义 ISO / Recommended: Build Custom ISO

测试时推荐直接在自己的 Arch Linux 主机上生成一个内置本项目的 Live ISO，之后每次只需启动该 ISO，不需要再手动 reflector / pacman -Sy / git clone。

```bash
sudo ./build-iso.sh
# 生成 out-iso/archinstall-*.iso
```

- 每次构建都会打包本机当前项目代码；修改代码后重新执行 `build-iso.sh` 即可
- 建议构建前先更新宿主：`sudo pacman -Syu`
- 构建约需 3～10 分钟，ISO 大小约 1.4～1.7 GiB
- 生成的 ISO 把项目内置在 `/root/ArchInstall`，自动安装 `python` / `git` / `reflector` / `gptfdisk` 等依赖，并配置 `tty1` 登录后自动启动 ArchInstall
- 启动 ISO 后会直接进入 ArchInstall；若不慎退出到 shell，运行 `archinstall` 可重新进入

### 其他方式：手动运行 / Alternative: Manual

```bash
# 在 Arch Linux 安装 ISO 环境中：
git clone https://github.com/kamidream/ArchInstall.git
cd ArchInstall
python3 archinstall.py
```

> ⚠️ **注意 / Note**：
>
> - 启动后会进入主题风格的启动页（`ArchInstall_KamiDream` 品牌 + `═` 分隔线），自动检查 root 权限与必需命令；检查完成后在启动页显示破坏性操作警告，按 `Enter` 即视为同意风险并继续，`q`/`Esc` 退出。
>   Starts with a **branded splash screen** (`ArchInstall_KamiDream` + `═` rules) and checks root privileges and required tools; then shows the destructive-operation warning on the splash screen — press `Enter` to accept the risk and continue, `q`/`Esc` to quit.
> - 主界面为两栏布局：左侧 ↑/↓ 选择分类，→/Enter 进入；右侧 ↑/↓ 选择步骤，Enter 执行，←/Esc 返回分类，`q` 退出。
>   Two-pane layout: pick a **category** on the left with ↑/↓ + Enter; pick a **step** on the right with ↑/↓ + Enter, ←/Esc goes back, `q` quits.
> - 选择器、输入框、确认框、任务进度面板均为 curses 界面内绘制，命令输出不会刷到终端。
>   Pickers, text prompts, confirmations and the task panel are all drawn inside the curses UI; command output does not leak to the terminal.
> - 破坏性操作默认选中「否 / No」，需要明确选择「是 / Yes」才会继续。
>   Destructive operations default to **No** and require explicitly choosing **Yes**.

建议按分类顺序执行：**磁盘安装 → 系统配置 → 用户设置**；遇到引导问题时可使用 **急救箱** 中的自动修复，需要更新脚本本体时，可使用 **更新 ArchInstall** 分类。
Suggested order: **Disk Setup → System Setup → User Settings**; use **Rescue Kit** to repair boot or change passwords, and **Update ArchInstall** to update the script itself.

---

## 📦 分类与步骤 / Categories & Steps

代码结构对应 `ZClass/`：

| 文件 / File | 说明 / Description |
| --- | --- |
| `archinstall.py` | 入口 / entry point |
| `build-iso.sh` | 构建内置 ArchInstall 的自定义 Arch ISO |
| `ZClass/config.py` | 路径与品牌常量、`ESCDELAY` |
| `ZClass/style.py` | ANSI 着色 / ANSI colors |
| `ZClass/shell.py` | 命令执行、文件读写、并发执行 / command & file helpers |
| `ZClass/model.py` | `Step`、`Category`、`CANCELLED` |
| `ZClass/state.py` | `InstallState`（跨步骤共享状态）与分区辅助函数 |
| `ZClass/picker.py` | `Picker` / `TextPrompt` / `Notice` 交互控件 |
| `ZClass/taskview.py` | `TaskView` 任务面板与实时进度 |
| `ZClass/ui.py` | curses 两栏界面与启动页 |
| `ZClass/catalog.py` | 组装分类目录 |
| `ZClass/app.py` | 启动检查与进入界面 |
| `ZClass/steps/*.py` | 各分类步骤实现 |

### 💽 磁盘安装 / Disk Setup

> 对应 `archinstall.py` 主菜单「磁盘安装 / Disk Setup」分类；实现见 [`ZClass/steps/disk.py`](ZClass/steps/disk.py)。
> Maps to the "Disk Setup" category in the main menu; implementation in [`ZClass/steps/disk.py`](ZClass/steps/disk.py).

#### Step 1: 选择磁盘、固件与引导 / Select Disk, Firmware & Bootloader

| 操作 / Action | 说明 / Description |
| --- | --- |
| 💾 选择目标磁盘 / Select target disk | 通过 `lsblk -d -n -o NAME,SIZE,MODEL` 列出磁盘，↑/↓ 选择 |
| 🔍 自动识别固件 / Detect firmware | `/sys/firmware/efi` 存在则为 UEFI，否则为 BIOS |
| 🚀 选择引导程序 / Select bootloader | UEFI：`systemd-boot`（默认推荐）或 `GRUB`；BIOS：仅 `GRUB` |

#### Step 2: 安装与分区（格式化并挂载）/ Install & Partition (Format & Mount)

| 操作 / Action | 说明 / Description |
| --- | --- |
| 🧭 选择安装模式 / Select mode | **Clean Install**：擦除整块磁盘，全新安装；**Reinstall**：保留现有 `/home`，仅重建 boot/swap/root |
| ✅ 破坏性操作确认 / Confirmation | 默认「否 / No」，需明确确认 |
| 🧱 GPT 分区表 / GPT table | 非 GPT 时使用 `parted -s <disk> mklabel gpt` 创建 |
| 📐 分区策略 / Sizing | Clean：直接进入手动分区，依次指定 boot、root、home、swap；Reinstall：直接手动指定 swap 与 root（默认预填最大可用 root）；所有大小均支持自定义单位 |
| 💿 分区创建 / Partitioning | `sgdisk` 创建 EFI/BIOS_BOOT、boot、root、home、swap（swap 设为 0 可跳过），并显示分区布局表 |
| 🧪 格式化与子卷 / Format & subvolumes | 并行格式化 boot(FAT32)、root(btrfs)、home(btrfs)、swap，并行创建 `@` / `@home` 子卷 |
| 📂 挂载 / Mount | 挂载 `@` 到 `/mnt`、boot 到 `/mnt/boot`、`@home` 到 `/mnt/home`（探测不到 `@home` 时直接挂载），并启用 swap |
| ℹ️ 自动串联 / Automatic chain | 选择模式后分区 → 格式化 → 挂载自动串联执行，无需额外确认 |

**分区方案 / Layout**

- **分区表**: GPT
- **Boot**: 1G（UEFI 下为 FAT32 EFI 分区；BIOS 下为 BIOS boot + `/boot`）
- **Root + Home**: btrfs 文件系统，分别使用 `@` 和 `@home` 子卷
- **Swap**: 用户可配置，默认 1G（位于磁盘末尾）；可设为 0 跳过
- **分区顺序**: boot → root → home → swap
- **GPT 预留**: Clean 模式分配分区时会预留约 8 MiB 给 GPT 头、对齐和备份分区表，避免填满整盘导致 `sgdisk` 报错
- **大小单位**: 分区大小输入支持 `KiB/MiB/GiB/TiB`（也可写 `K/M/G/T`、`KB/MB/GB/TB`，不区分大小写）；纯数字默认为 GiB，例如 `512MiB`、`1.5GiB`、`2`；默认值会带单位显示（如 `1 GiB`）
- **手动分区提示**: 每一步输入框下方会分别展示已分配的分区大小（如 `Boot 1 GiB · Root 57 GiB`）与进度条（进度 / 剩余 / 总量），并显示步骤进度（如 `Step 3/4`）；按 `Esc` 可回退上一步修改已输入的大小
- **文件系统**: boot=FAT32(`EFI`)、root=btrfs(`ROOT`)、home=btrfs(`HOME`)、swap=swap(`SWAP`)

### ⚙️ 系统配置 / System Setup

> 对应 `archinstall.py` 主菜单「系统配置 / System Setup」分类；实现见 [`ZClass/steps/system.py`](ZClass/steps/system.py)。
> Maps to the "System Setup" category in the main menu; implementation in [`ZClass/steps/system.py`](ZClass/steps/system.py).

#### Step 1: 选择安装内核 / Select Kernel(s)

| 操作 / Action | 说明 / Description |
| --- | --- |
| 🧠 多选内核 / Multi-select kernels | 可选 `linux`、`linux-zen`、`linux-lts`、`linux-hardened`，默认预选 `linux-zen` + `linux-lts`，至少选一个 |

#### Step 2: 安装基础系统 / Install Base System (Timezone, Locale)

| 操作 / Action | 说明 / Description |
| --- | --- |
| 🌐 写入国内镜像源 / Write mirrors | 不使用 reflector（无需网络测速），直接写入 12 个国内高可用镜像到 `/etc/pacman.d/mirrorlist` |
| ⚡ 并行下载 / Parallel downloads | 在 live 环境与目标系统 `pacman.conf` 中启用 `ParallelDownloads = 5` |
| 🔎 空间检查 / Free space check | `pacstrap` 前检查 root 分区剩余空间，至少 10GB |
| 📦 pacstrap / Base system | 安装基础系统与常用软件包（见下） |
| 🔧 初始化 initramfs / Initramfs setup | 确保 `mkinitcpio.conf` 中 `MODULES` 含 `btrfs`（不修改注释示例），执行 `mkinitcpio -P` 并用 `lsinitcpio` 校验 btrfs 模块 |
| 🧾 目标系统配置 / Target config | 复制镜像源、启用并行下载、生成 `fstab`（UUID + btrfs 子卷）、写入 `vconsole.conf` |
| 🕒 时区与 Locale / Timezone & Locale | 时区 `Asia/Shanghai`；取消注释 `en_US.UTF-8` 并 `locale-gen`，写入 `locale.conf` |

**安装的软件包 / Packages**

- **基础系统**: `base`, `base-devel`, `linux-firmware`, 以及所选内核及其 headers（默认 `linux-zen` + `linux-lts`）
- **文件系统工具**: `dosfstools`, `btrfs-progs`
- **网络与蓝牙**: `networkmanager`, `bluez`, `bluez-utils`
- **打印**: `cups`, `cups-filters`, `cups-pk-helper`, `ghostscript`
- **音频**: `pipewire`, `pipewire-pulse`, `wireplumber`, `alsa-utils`
- **引导程序**: `systemd-boot` 对应 `efibootmgr`；`GRUB` 对应 `grub`（UEFI 额外安装 `efibootmgr`）

**镜像源 / Mirrors**

| 镜像 / Mirror | 机构 / Provider |
| --- | --- |
| mirrors.tuna.tsinghua.edu.cn | 清华 TUNA |
| mirrors.ustc.edu.cn | 中科大 |
| mirrors.aliyun.com | 阿里云 |
| mirrors.163.com | 网易 |
| mirrors.zju.edu.cn | 浙江大学 |
| mirrors.sjtug.sjtu.edu.cn | 上海交大 |
| mirrors.nju.edu.cn | 南京大学 |
| mirrors.hit.edu.cn | 哈工大 |
| mirrors.bfsu.edu.cn | 北外 |
| mirrors.neusoft.edu.cn | 东软 |
| mirrors.cqu.edu.cn | 重庆大学 |
| mirrors.xjtu.edu.cn | 西安交大 |

`pacstrap` 失败时任务面板停在该步骤并给出原因，可返回菜单重试。

#### Step 3: 配置主机名 / Configure Hostname

| 操作 / Action | 说明 / Description |
| --- | --- |
| 🏷️ 设置主机名 / Set hostname | 默认 `archlinux`，可自定义；写入 `/mnt/etc/hostname` 与 `/mnt/etc/hosts` |

#### Step 4: 安装引导加载程序 / Install Bootloader

| 操作 / Action | 说明 / Description |
| --- | --- |
| 🚀 systemd-boot | `bootctl install`，根据已选/已安装内核写入启动项（含 `root=UUID=... rootfstype=btrfs rootflags=subvol=@`）与 `loader.conf` |
| 🚀 GRUB | UEFI：`grub-install --target=x86_64-efi`；BIOS：`grub-install --target=i386-pc`；写入 `GRUB_CMDLINE_LINUX="rootfstype=btrfs rootflags=subvol=@"` 后执行 `grub-mkconfig` 并校验 `root=` |

#### Step 5: 启用系统服务 / Enable Services (initramfs + sudo)

| 操作 / Action | 说明 / Description |
| --- | --- |
| 🌐 启用服务 / Enable services | `NetworkManager`、`bluetooth`、`cups` |
| 🔊 音频服务 / Audio | `systemctl --global enable pipewire pipewire-pulse wireplumber` |
| 🧩 mkinitcpio | 将 `btrfs` 写入 `MODULES=(btrfs)`（保留已有模块、清理重复行），执行 `mkinitcpio -P` 重建全部 initramfs，并校验内核文件与 initramfs 中的 btrfs 模块 |
| 🔓 sudo | 为 `wheel` 组启用 sudo |

#### Step 6: 安装后健康检查 / Post-Install Health Check

| 操作 / Action | 说明 / Description |
| --- | --- |
| ✅ 检查挂载 / Check mounts | 确认 `/mnt` 与 `/mnt/boot` 均已挂载 |
| 🧾 检查 fstab | 确认包含 `subvol=@` / `subvol=@home`，且 root UUID 与当前挂载分区一致 |
| 🧩 检查内核和 initramfs | 确认所选内核的 `vmlinuz-*` / `initramfs-*.img` 存在且 initramfs 含 btrfs 模块 |
| 🚀 检查引导配置 | 检查 systemd-boot `loader/entries` 或 `grub.cfg` 包含 `root=` 与 `subvol=@` |

### 👤 用户设置 / User Settings

> 对应 `archinstall.py` 主菜单「用户设置 / User Settings」分类；实现见 [`ZClass/steps/user.py`](ZClass/steps/user.py)。
> Maps to the "User Settings" category in the main menu; implementation in [`ZClass/steps/user.py`](ZClass/steps/user.py).

#### Step 1: 设置 root 密码 / Set Root Password

| 操作 / Action | 说明 / Description |
| --- | --- |
| 🔐 设置密码 / Set password | 可选跳过；两次掩码输入确认后通过 `arch-chroot /mnt chpasswd` 设置，密码不得为空 |

#### Step 2: 创建普通用户并完成 / Create User & Finish (Reboot)

| 操作 / Action | 说明 / Description |
| --- | --- |
| 👤 创建用户 / Create user | 可选跳过；`useradd -m -G wheel -s /bin/bash <user>`，两次掩码输入设置密码 |
| ✅ 完成提示 / Completion | 显示安装完成信息与分区摘要 |
| 🔄 重启 / Reboot | 可选择立即重启（3 秒后 `reboot`）或稍后手动重启 |

### 🧰 急救箱 / Rescue Kit

> 对应 `archinstall.py` 主菜单「急救箱 / Rescue Kit」分类；实现见 [`ZClass/steps/auxiliary.py`](ZClass/steps/auxiliary.py)。用于修复已安装的系统，运行于 Live ISO 环境，目标系统位于 `/mnt`。如果 `/mnt` 未挂载，会优先按 `ROOT` / `EFI` 标签自动挂载，否则让你选择对应分区。
> Maps to the "Rescue Kit" category in the main menu; implementation in [`ZClass/steps/auxiliary.py`](ZClass/steps/auxiliary.py). Operates on the installed system at `/mnt`; auto-mounts `ROOT` / `EFI` by label or asks you to choose.

#### Step 1: 引导自动修复 / Auto Repair Boot (initramfs + bootloader)

| 操作 / Action | 说明 / Description |
| --- | --- |
| 🔧 确保引导包 / Ensure packages | 检查并根据需要安装 `grub`、`efibootmgr` |
| 🧩 修复 mkinitcpio / Configure mkinitcpio | 确保 `MODULES` 包含 `btrfs`，保留已有模块 |
| 🔄 重建 initramfs / Regenerate initramfs | 在目标系统执行 `mkinitcpio -P`，并校验 `vmlinuz-*` 与 `initramfs-*.img` |
| 🚀 修复 systemd-boot | 自动检测或让你选择；执行 `bootctl install/update`，重建 `loader/entries`（`root=UUID=... rootfstype=btrfs rootflags=subvol=@`）并校验 |
| 🚀 修复 GRUB | 自动检测或让你选择；写入 `GRUB_CMDLINE_LINUX="rootfstype=btrfs rootflags=subvol=@"`，执行 `grub-install`、`grub-mkconfig` 并校验 `grub.cfg` |

#### Step 2: 重建 initramfs / Rebuild Initramfs

| 操作 / Action | 说明 / Description |
| --- | --- |
| 🧩 配置 mkinitcpio / Configure mkinitcpio | 确保 `MODULES` 包含 `btrfs`，保留已有模块 |
| 🔄 重建 initramfs / Regenerate initramfs | 在目标系统执行 `mkinitcpio -P`，不处理引导程序配置 |
| ✅ 校验 / Verify | 检查 `vmlinuz-*` / `initramfs-*.img` 存在且 initramfs 包含 btrfs 模块 |

#### Step 3: 重新安装引导程序 / Reinstall Bootloader (systemd-boot / GRUB)

| 操作 / Action | 说明 / Description |
| --- | --- |
| 🚀 选择引导程序 / Select bootloader | 选择要重新安装的 `systemd-boot` 或 `GRUB`（默认根据当前配置预选） |
| 🔧 确保引导包 / Ensure packages | 必要时安装 `grub`、`efibootmgr` |
| 🚀 安装并重建配置 / Install & rebuild config | 重建 systemd-boot entries 或写入 GRUB cmdline 后执行 `grub-install` + `grub-mkconfig`，并校验 |

#### Step 4: 修复 fstab / Fix fstab

| 操作 / Action | 说明 / Description |
| --- | --- |
| 💾 自动识别分区 / Detect partitions | 根据当前挂载或 `HOME` / `SWAP` 标签识别 root/home/boot/swap 分区 |
| 🧾 生成 fstab / Generate fstab | 备份原 `/etc/fstab` 为 `fstab.bak`，重新写入 UUID + btrfs `subvol=@` / `subvol=@home` 配置并校验 |

#### Step 5: 恢复 fstab 备份 / Restore fstab Backup

| 操作 / Action | 说明 / Description |
| --- | --- |
| ♻️ 恢复配置 / Restore | 二次确认后使用 `/mnt/etc/fstab.bak` 覆盖 `/mnt/etc/fstab`，并校验包含 `UUID=` |

#### Step 6: 解锁用户 / Unlock User (faillock / shadow)

| 操作 / Action | 说明 / Description |
| --- | --- |
| 👤 选择用户 / Select user | 列出 `root` 与目标系统中的普通用户 |
| 🔓 解锁 / Unlock | 执行 `faillock --user <user> --reset`；如果 shadow 中账号以 `!` 锁定，则执行 `usermod -U` |

#### Step 7: 加入 wheel 组 / Add User to Wheel Group

| 操作 / Action | 说明 / Description |
| --- | --- |
| 👤 选择用户 / Select user | 选择目标系统中的普通用户 |
| 🔓 加入 wheel 组 / Add to wheel | 确保 `wheel` 组存在，执行 `usermod -aG wheel <user>`，启用 wheel sudo 规则并校验组成员关系 |

#### Step 8: 修改密码 / Change Password

| 操作 / Action | 说明 / Description |
| --- | --- |
| 👤 选择用户 / Select user | 列出目标系统的 `root` 与普通用户 |
| 🔐 设置新密码 / Set new password | 两次掩码输入，通过 `arch-chroot /mnt chpasswd` 修改密码 |

### 🔄 更新 ArchInstall / Update ArchInstall

> 对应 `archinstall.py` 主菜单「更新 ArchInstall / Update ArchInstall」分类；实现见 [`ZClass/steps/update.py`](ZClass/steps/update.py)。
> Maps to the "Update ArchInstall" category in the main menu; implementation in [`ZClass/steps/update.py`](ZClass/steps/update.py).

#### Step 1: 更新 ArchInstall / Update ArchInstall

| 操作 / Action | 说明 / Description |
| --- | --- |
| 🔍 检查 git 仓库 / Check repo | 确认已安装 `git` 且项目目录是 git 仓库 |
| 🔃 拉取更新 / Pull update | 执行 `git -C <项目目录> pull --ff-only --autostash`，只接受快进合并，本地未提交改动先暂存再恢复 |
| ♻️ 重开生效 / Restart | 更新完成后需重新运行 `python3 archinstall.py`，当前进程仍使用旧代码 |

---

## ⚡ 性能优化 / Performance Notes

- **分区格式化并行化**：boot、swap、root、home 四个分区同时格式化
- **initramfs 并行生成**：linux-zen 与 linux-lts 的 `mkinitcpio` 同时执行
- **pacman 并行下载**：自动启用 `ParallelDownloads = 5`（live 环境 + 目标系统）
- **partprobe 优化**：使用 `udevadm settle` 替代固定 sleep 等待
- **镜像源冗余**：直接写入 12 个国内高可用镜像，无网络请求延迟

## 🎛️ 界面交互 / UI Keys

| 位置 / Context | 按键 / Keys | 功能 / Action |
| --- | --- | --- |
| 主界面左栏 / Left pane | `↑/↓` / `j/k` | 选择分类 / select category |
| 主界面左栏 / Left pane | `→` / `Enter` / `l` | 进入分类 / enter category |
| 主界面右栏 / Right pane | `↑/↓` / `j/k` | 选择步骤 / select step |
| 主界面右栏 / Right pane | `Enter` | 执行步骤 / execute step |
| 主界面 / Main | `←` / `Esc` / `h` | 返回分类 / back to categories |
| 主界面 / Main | `q` / `Esc` | 退出 / quit |
| 选择器 / Picker | `↑/↓`、输入、`Enter`、`Esc` | 选择 / 过滤 / 确认 / 取消 |
| 文本框 / Prompt | `Enter`、`Esc`、`Backspace` | 保存 / 取消 / 删除 |

## ⚠️ 风险声明 / Risk Notice

**使用本程序意味着您已充分了解并自愿承担所有风险。**

- 本程序会对磁盘执行**不可逆的破坏性操作**（包括擦除分区表、格式化分区），可能导致数据永久丢失。
- 作者不承担因使用本程序而导致的任何数据丢失、硬件损坏、系统无法启动或其他直接或间接损失的**任何责任**。
- 在运行本程序之前，请务必备份所有重要数据。
- 请仔细阅读每一步的提示信息，确认无误后再继续。
- 本程序仅在特定环境下测试过，不保证在所有硬件配置或 Arch Linux 版本中均能正常工作。

**使用即表示您同意：您对使用本程序的一切后果负全部责任。**
