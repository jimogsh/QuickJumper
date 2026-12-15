#!/usr/bin/env python3
"""quickjumper-clipboard.py —— 多格式文件剪贴板提供者。

用法: quickjumper-clipboard.py <文件或目录路径> [存活秒数]

为什么要它：
  wl-copy/xclip 一次只能提供一种 MIME 类型，而“复制文件”要同时满足
    - Nautilus 等文件管理器：x-special/gnome-copied-files
    - 微信 / Telegram 等聊天程序：text/uri-list（文件）或 image/png（图片）
    - 其它程序：text/plain（纯文本路径）
  另外 Wayland/X11 下剪贴板随进程退出而失效，所以本进程会驻留，
  直到剪贴板被别人接管或超过存活时间。
"""
import os
import subprocess
import sys
import urllib.parse

# 关键：Wayland 下 GTK 用 wl_data_device 设置剪贴板需要“输入事件序列号”，
# 无窗口的后台进程拿不到，所有权会立刻丢失；而 X11 剪贴板没有这个限制，
# 且 Mutter 会把 X11 的 MIME 类型桥接到 Wayland（微信/Telegram 也能读到）。
# 所以只要存在 XWayland 就强制走 X11 后端。
if os.environ.get("DISPLAY"):
    os.environ["GDK_BACKEND"] = "x11"

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
MAX_IMAGE_BYTES = 40 * 1024 * 1024     # 原图过大就不内嵌
MAX_IMAGE_PIXELS = 24_000_000          # 超过则缩小，避免剪贴板过大


def png_bytes(path):
    """图片文件转成 PNG 字节，聊天程序可直接粘贴为图片。"""
    ext = os.path.splitext(path)[1].lower()
    if ext not in IMAGE_EXTS:
        return None
    try:
        if os.path.getsize(path) > MAX_IMAGE_BYTES:
            return None
        pix = GdkPixbuf.Pixbuf.new_from_file(path)
        w, h = pix.get_width(), pix.get_height()
        if w * h > MAX_IMAGE_PIXELS:
            scale = (MAX_IMAGE_PIXELS / float(w * h)) ** 0.5
            pix = pix.scale_simple(max(1, int(w * scale)), max(1, int(h * scale)),
                                   GdkPixbuf.InterpType.BILINEAR)
        ok, buf = pix.save_to_bufferv("png", [], [])
        return bytes(buf) if ok else None
    except Exception as exc:
        print(f"图片转 PNG 失败: {exc}", file=sys.stderr)
        return None


def fallback_wl_copy(path):
    """没有 XWayland 的纯 Wayland：wl-copy 走 wlr-data-control，不需要 serial，
    但只能提供一种类型，优先聊天程序接受的格式。"""
    uri = "file://" + urllib.parse.quote(path)
    image = png_bytes(path)
    if image:
        return subprocess.run(["wl-copy", "-t", "image/png"], input=image).returncode
    return subprocess.run(["wl-copy", "-t", "text/uri-list"],
                          input=(uri + "\r\n").encode()).returncode


def main():
    if len(sys.argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    path = os.path.abspath(os.path.expanduser(sys.argv[1]))
    lifetime = int(sys.argv[2]) if len(sys.argv) > 2 else 600
    if not os.path.exists(path):
        print(f"路径不存在: {path}", file=sys.stderr)
        return 1
    if not os.environ.get("DISPLAY"):
        return fallback_wl_copy(path)

    uri = "file://" + urllib.parse.quote(path)

    def provider(mime, text):
        return Gdk.ContentProvider.new_for_bytes(mime, GLib.Bytes.new(text))

    providers = [
        provider("text/uri-list", (uri + "\r\n").encode("utf-8")),
        provider("x-special/gnome-copied-files", ("copy\n" + uri).encode("utf-8")),
        provider("text/plain", path.encode("utf-8")),
        provider("UTF8_STRING", path.encode("utf-8")),
    ]
    image = png_bytes(path)
    if image:
        providers.append(Gdk.ContentProvider.new_for_bytes("image/png", GLib.Bytes.new(image)))

    Gtk.init()
    clipboard = Gdk.Display.get_default().get_clipboard()
    clipboard.set_content(Gdk.ContentProvider.new_union(providers))

    loop = GLib.MainLoop()
    # 剪贴板被其它程序接管后退出，避免留下僵尸进程（GTK4 的信号名是 changed）
    clipboard.connect("changed", lambda *_: loop.quit())

    # 事件在某些后端不一定可靠，再每 5 秒自查一次所有权
    def still_owner():
        if not clipboard.is_local():
            loop.quit()
            return False
        return True
    GLib.timeout_add_seconds(5, still_owner)
    GLib.timeout_add_seconds(lifetime, lambda: (loop.quit(), False)[1])
    print(f"已提供 {len(providers)} 种格式，驻留 {lifetime}s: {path}", file=sys.stderr)
    loop.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
