#!/usr/bin/env python3
"""quickjumper-focus.py —— 用 AT-SPI 判断当前前台窗口是什么。

输出一行:  <类别>\t<应用名>\t<窗口标题>
类别:
  nautilus  文件管理器（Nautilus/Nemo/Thunar/Dolphin 等）
  dialog    打开/保存文件对话框（含 xdg-desktop-portal 弹出的）
  other     其它窗口，或没有可识别的前台窗口
  unknown   AT-SPI 不可用

Wayland 下普通程序拿不到焦点窗口，AT-SPI（无障碍总线）是少数可行途径。
"""
import re
import sys

TITLE_RE = re.compile(
    r"^(open|save|select|choose|另存为|打开|保存|选择|浏览)"
    r"|(open|save|select|choose)\s+(file|folder|directory|document|image)",
    re.IGNORECASE)
FILE_MANAGERS = ("nautilus", "nemo", "caja", "thunar", "dolphin", "pcmanfm", "krusader")


def classify(app_name, title):
    low = (app_name or "").lower()
    if "doublecmd" in low or "double commander" in low:
        return "doublecmd"
    if any(key in low for key in FILE_MANAGERS):
        return "nautilus"
    if "xdg-desktop-portal" in low or TITLE_RE.search(title or ""):
        return "dialog"
    return "other"


def main():
    try:
        import gi
        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi
        Atspi.init()
        desktop = Atspi.get_desktop(0)
    except Exception as exc:
        print(f"unknown\t\t{exc}")
        return 0

    # 个别应用会阻塞 AT-SPI 调用：限制单次调用超时，并优先检查文件管理器，
    # 避免为了找 Nautilus/Double Commander 而被无关应用拖慢。
    try:
        Atspi.set_timeout(150, 500)
    except Exception:
        pass

    apps = []
    for i in range(desktop.get_child_count()):
        try:
            apps.append(desktop.get_child_at_index(i))
        except Exception:
            continue

    def app_name(app):
        try:
            return app.get_name() or ""
        except Exception:
            return ""

    def active_window(app):
        try:
            count = app.get_child_count()
        except Exception:
            return None
        if count <= 0:
            return None
        for j in range(count):
            try:
                win = app.get_child_at_index(j)
                if win.get_state_set().contains(Atspi.StateType.ACTIVE):
                    return win
            except Exception:
                continue
        return None

    def emit(app, win):
        name = app_name(app)
        try:
            title = win.get_name() or ""
        except Exception:
            title = ""
        print(f"{classify(name, title)}\t{name}\t{title}")

    # 第一遍只查文件管理器，命中即返回，通常 <100ms。
    for app in apps:
        name = app_name(app)
        if "doublecmd" not in name.lower() and not any(
                key in name.lower() for key in FILE_MANAGERS):
            continue
        win = active_window(app)
        if win is not None:
            emit(app, win)
            return 0

    # 第二遍查对话框及其它前台窗口。
    for app in apps:
        win = active_window(app)
        if win is not None:
            emit(app, win)
            return 0

    # 有些应用（如未开启无障碍的 Qt 程序）不暴露 ACTIVE 窗口
    print("other\t\t")
    return 0


if __name__ == "__main__":
    sys.exit(main())
