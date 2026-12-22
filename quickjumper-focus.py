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

    active = None
    for i in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(i)
        try:
            count = app.get_child_count()
        except Exception:
            continue
        for j in range(count):
            win = app.get_child_at_index(j)
            try:
                if not win.get_state_set().contains(Atspi.StateType.ACTIVE):
                    continue
            except Exception:
                continue
            active = (app, win)
            break
        if active:
            break

    if not active:
        # 有些应用（如部分 Qt 程序）不暴露无障碍树，拿不到 ACTIVE 窗口
        print("other\t\t")
        return 0

    app, win = active
    try:
        app_name = app.get_name() or ""
    except Exception:
        app_name = ""
    try:
        title = win.get_name() or ""
    except Exception:
        title = ""
    print(f"{classify(app_name, title)}\t{app_name}\t{title}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
