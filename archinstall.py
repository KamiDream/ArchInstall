#!/usr/bin/env python3
# ArchInstall — 交互式 Arch Linux 安装器（Python / curses）
#
# 代码按模块拆分为 ZClass/ 包中的类：
#   ZClass/config.py      路径与品牌常量、ESCDELAY
#   ZClass/style.py       Style（ANSI 着色）
#   ZClass/shell.py       Shell（命令执行 / 文件读写 / 并发执行）
#   ZClass/model.py       Step、Category、CANCELLED
#   ZClass/state.py       InstallState（跨步骤共享的安装状态）
#   ZClass/picker.py      Picker / TextPrompt / Notice（交互控件）
#   ZClass/taskview.py    TaskView（任务面板与进度）
#   ZClass/ui.py          UI（curses 两栏界面）
#   ZClass/steps/*.py     各分类步骤类
#   ZClass/catalog.py     Catalog（组装分类）
#   ZClass/app.py         App（启动页、root 检查、进入界面）
#
# 运行：python3 archinstall.py（需在 Arch Linux 安装 ISO 内以 root 运行）
# 交互：↑/↓ 选择，Enter 执行，q / Esc 返回上一级。

import sys

from ZClass.app import App

if __name__ == "__main__":
    sys.exit(App().run())
