#!/usr/bin/env python3
"""quickjumper-picker.py —— Listary 风格启动器（目录 + 文件）。

用法:
  quickjumper-picker.py <静态目录列表文件>   # 正常运行（由 quickjumper 调用）
  quickjumper-picker.py --self-test          # 无 GUI 自测

选中后向 stdout 打印:  <action>\t<path>
  jump   跳转（默认，回车）—— 交给调用方注入 Ctrl+L 等按键
  copy   只复制路径（Ctrl+C / Ctrl+Y）
  open   用默认程序打开（Ctrl+O）
  term   在该目录打开终端（Ctrl+T）
  parent 在文件管理器中打开所在目录（Ctrl+D）

数据源:
  1. 调用方传入的静态目录列表（书签 / 最近目录 / zoxide）
  2. ~/.cache/quickjumper/paths.tsv 路径索引（由 quickjumper-index 构建）
  3. ~/.local/share/quickjumper/frecency.json 使用频率自学习
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time

HOME = os.path.expanduser("~")
CACHE_DIR = os.environ.get("JUMPDIR_CACHE_DIR", os.path.join(HOME, ".cache", "quickjumper"))
DATA_DIR = os.environ.get("JUMPDIR_DATA_DIR", os.path.join(HOME, ".local", "share", "quickjumper"))
INDEX_FILE = os.path.join(CACHE_DIR, "paths.tsv")
META_FILE = os.path.join(CACHE_DIR, "paths.json")
FRECENCY_FILE = os.path.join(DATA_DIR, "frecency.json")
SELF_DIR = os.path.dirname(os.path.abspath(__file__))
INDEX_CMD = os.environ.get("JUMPDIR_INDEX", os.path.join(SELF_DIR, "quickjumper-index"))

HALF_LIFE = 14 * 86400      # frecency 半衰期：两周
MAX_RESULTS = 300
INDEX_MIN_QUERY = 2         # 至少输入 2 个字符才查索引


# ---------------------------------------------------------------- 工具
def pretty(path: str) -> str:
    if path == HOME:
        return "~"
    if path.startswith(HOME + os.sep):
        return "~" + path[len(HOME):]
    return path


def token_score(tok: str, text: str):
    """子串命中优先，否则退回“按顺序出现的字符”。"""
    pos = text.find(tok)
    if pos >= 0:
        return 1000 - min(pos, 900)
    pos, last, gaps = 0, -1, 0
    for ch in tok:
        j = text.find(ch, pos)
        if j < 0:
            return None
        if last >= 0:
            gaps += j - last - 1
        last, pos = j, j + 1
    return 200 - min(gaps, 190)


def score(query: str, path: str):
    q = query.strip().lower()
    low = path.lower()
    base = os.path.basename(path).lower()
    total = 0
    for tok in q.split():
        head = token_score(tok, base)
        full = token_score(tok, low)
        if head is None and full is None:
            return None
        total += (head if head is not None else -400)
        if full is not None:
            total += full // 4
    if q in base:
        total += 3000
    elif q in low:
        total += 800
    if base == q:
        total += 5000
    return total


# ---------------------------------------------------------------- frecency
def load_frecency():
    try:
        with open(FRECENCY_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def frecency_value(rec, now):
    if not rec:
        return 0.0
    count = float(rec.get("count", 0))
    last = float(rec.get("last", 0))
    age = max(0.0, now - last)
    return count * (0.5 ** (age / HALF_LIFE))


def record_frecency(path):
    data = load_frecency()
    rec = data.get(path) or {"count": 0, "last": 0}
    rec["count"] = int(rec.get("count", 0)) + 1
    rec["last"] = time.time()
    data[path] = rec

    now = time.time()
    if len(data) > 3000:
        # 只保留最有价值的 2000 条，避免文件无限膨胀
        keep = sorted(data.items(),
                      key=lambda kv: frecency_value(kv[1], now), reverse=True)[:2000]
        data = dict(keep)

    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = FRECENCY_FILE + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
        os.replace(tmp, FRECENCY_FILE)
    except OSError:
        pass


# ---------------------------------------------------------------- 搜索引擎
class Engine:
    def __init__(self, static_file=None):
        self.static_file = static_file
        self.dirs = {}              # path -> 基础分（来源 + frecency）
        self.index = []             # [(path, lower_path, is_dir)]
        self.index_count = 0
        self.index_ready = False
        self.frecency = load_frecency()
        self.now = time.time()
        self.load_static()
        self.load_index()

    def base_for(self, path):
        return frecency_value(self.frecency.get(path), self.now) * 120.0

    def load_static(self):
        ordered = []
        if self.static_file and os.path.isfile(self.static_file):
            with open(self.static_file, encoding="utf-8", errors="replace") as fh:
                ordered = [line.rstrip("\n") for line in fh if line.strip()]

        self.dirs = {}
        for i, path in enumerate(ordered):
            self.dirs[path] = self.base_for(path) + max(0.0, 60.0 - i * 0.2)
        # 只被 frecency 记住、但不在静态列表里的目录也补进来
        for path in self.frecency:
            if path not in self.dirs and os.path.isdir(path):
                self.dirs[path] = self.base_for(path)

    def load_index(self):
        self.index = []
        self.index_count = 0
        self.index_ready = False
        if not os.path.isfile(INDEX_FILE):
            return
        rows = []
        try:
            with open(INDEX_FILE, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    tag, sep, path = line.partition("\t")
                    if not sep:
                        continue
                    path = path.rstrip("\n")
                    if path:
                        rows.append((path, path.lower(), tag == "d"))
        except OSError:
            return
        self.index = rows
        self.index_count = len(rows)
        self.index_ready = True

    # ---- 索引搜索：先用子串粗筛，再做模糊打分 ----
    def _search_index(self, query):
        tokens = query.lower().split()
        if not tokens:
            return []
        first = tokens[0]
        strong, weak = [], []
        for path, low, is_dir in self.index:
            pos = low.find(first)
            if pos < 0:
                continue
            if pos >= low.rfind("/") + 1:
                strong.append((path, is_dir))
            else:
                weak.append((path, is_dir))
            if len(strong) >= 4000:
                break

        out = []
        budget = 2500
        for group in (strong, weak):
            for path, is_dir in group:
                s = score(query, path)
                if s is not None:
                    out.append((s, path, is_dir))
                budget -= 1
                if budget <= 0:
                    break
            if budget <= 0:
                break
        out.sort(key=lambda item: -item[0])
        return out[:200]

    def search(self, query):
        q = query.strip()
        if not q:
            rows = [(base, path) for path, base in self.dirs.items()]
            rows.sort(key=lambda item: (-item[0], item[1]))
            return [(path, True) for _, path in rows[:MAX_RESULTS]]

        found = {}          # path -> [score, is_dir]
        for path, base in self.dirs.items():
            s = score(q, path)
            if s is not None:
                found[path] = [s + base, True]

        if self.index_ready and len(q) >= INDEX_MIN_QUERY:
            for s, path, is_dir in self._search_index(q):
                value = s + self.base_for(path)
                current = found.get(path)
                if current is None or value > current[0]:
                    found[path] = [value, is_dir]

        ranked = sorted(found.items(), key=lambda kv: (-kv[1][0], kv[0]))
        return [(path, data[1]) for path, data in ranked[:MAX_RESULTS]]

    def record(self, path):
        record_frecency(path)
        self.frecency = load_frecency()


# ---------------------------------------------------------------- 外观
# 无边框窗口 + 透明背景 + 渐变描边 + 深色内壳。
# 想自己改：把下面的内容存成 ~/.config/quickjumper/style.css，会覆盖默认样式。
DEFAULT_CSS = """
window.jd-window { background: transparent; }

/* 外层只负责透明与定位，不再画渐变描边 */
.jd-frame {
  margin: 12px;
  padding: 0;
  background: none;
  box-shadow: none;
}

/* 半透明深色胶囊：径向渐变，中心深、最外沿逐渐透明，没有硬边。
   不再使用 1px 边框和阴影，避免出现一圈明显的轮廓。 */
.jd-inner {
  border-radius: 55px;
  border: none;
  background-color: transparent;
  background-image: radial-gradient(ellipse at center,
      rgba(12, 12, 16, 0.92) 0%,
      rgba(12, 12, 16, 0.90) 78%,
      rgba(12, 12, 16, 0.55) 93%,
      rgba(12, 12, 16, 0.00) 100%);
  padding: 6px 12px 6px 26px;
  box-shadow: none;
}
.jd-inner.expanded {
  border-radius: 26px;
  padding: 14px;
  background-image: radial-gradient(ellipse at center,
      rgba(12, 12, 16, 0.94) 0%,
      rgba(12, 12, 16, 0.92) 82%,
      rgba(12, 12, 16, 0.60) 95%,
      rgba(12, 12, 16, 0.00) 100%);
}

/* 结果列表区域的边距 */
.jd-list { padding: 4px 4px 2px 4px; }

/* 胶囊搜索框：内部只有一种底色，内层文本框完全隐藏。
   注意：GTK4 的 SearchEntry 节点名是 entry（带 .search 类），不是 searchentry，
   所以这里必须用类选择器 .jd-entry，写 searchentry 是不会命中的。 */
.jd-entrybar { background: transparent; }

.jd-entry {
  background: transparent;
  background-color: transparent;
  background-image: none;
  border: none;
  box-shadow: none;
  outline-width: 0;
  outline-color: transparent;
  margin: 0;
  padding: 10px 4px;
  min-height: 44px;
  font-size: 20px;
  color: rgba(255, 255, 255, 0.95);
  caret-color: #ffffff;
}
.jd-entry:focus-within, .jd-entry:focus {
  border: none;
  box-shadow: none;
  outline-width: 0;
  outline-color: transparent;
}
.jd-entry text {
  background: transparent;
  background-color: transparent;
  background-image: none;
  border: none;
  box-shadow: none;
  outline-width: 0;
  outline-color: transparent;
  color: rgba(255, 255, 255, 0.95);
  caret-color: #ffffff;
}
.jd-entry placeholder { color: rgba(255, 255, 255, 0.55); }
.jd-entry image { color: #8a8a96; }

/* 右侧紫色箭头按钮（等于按 Enter） */
.jd-go {
  background: transparent;
  border: none;
  box-shadow: none;
  outline-width: 0;
  border-radius: 50%;
  min-width: 54px;
  min-height: 54px;
  padding: 0;
  color: #c5a5ff;
}
.jd-go:hover, .jd-go:focus {
  background-color: rgba(197, 165, 255, 0.16);
  color: #e0ceff;
}
.jd-go image { -gtk-icon-size: 28px; }

/* 结果列表 */
.jd-results, .jd-results listview, .jd-results row { background: transparent; }
.jd-results row { border-radius: 10px; }
.jd-results row:selected { background-color: rgba(197, 165, 255, 0.24); }
.jd-results label { color: #d9d9e3; font-size: 14px; }
.jd-results row:selected label { color: #ffffff; }
.jd-status { color: #7c7c8a; font-size: 12px; }

/* 右方向键弹出的项目操作菜单（窗口内浮动卡片） */
.jd-menu {
  background-color: #1b1b24;
  border: 1px solid rgba(255, 255, 255, 0.10);
  border-radius: 14px;
  padding: 6px;
  box-shadow: 0 10px 34px rgba(0, 0, 0, 0.6);
}
.jd-menuitem {
  background: transparent;
  border: none;
  box-shadow: none;
  outline-width: 0;
  border-radius: 9px;
  padding: 7px 14px;
  color: #e6e6ef;
  font-size: 14px;
}
.jd-menuitem:hover, .jd-menuitem-active {
  background-color: rgba(99, 102, 241, 0.34);
  color: #ffffff;
}
.jd-menutitle {
  color: #8a8a96;
  font-size: 12px;
  padding: 4px 12px 6px 12px;
}
"""

USER_CSS_FILE = os.path.join(
    os.environ.get("XDG_CONFIG_HOME", os.path.join(HOME, ".config")),
    "quickjumper", "style.css")


def recommended_apps(path):
    """该文件类型推荐的打开程序（用于“用其它程序打开…”）。"""
    try:
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio
    except Exception:
        return []
    ctype = None
    try:
        info = Gio.File.new_for_path(path).query_info(
            "standard::content-type", Gio.FileQueryInfoFlags.NONE, None)
        ctype = info.get_content_type()
    except Exception:
        pass
    if not ctype:
        try:
            guessed = Gio.content_type_guess(path, None)
            ctype = guessed[0] if isinstance(guessed, tuple) else guessed
        except Exception:
            ctype = None
    if not ctype:
        return []
    apps = list(Gio.AppInfo.get_recommended_for_type(ctype) or [])
    if not apps:
        apps = list(Gio.AppInfo.get_all_for_type(ctype) or [])
    return apps


# ---------------------------------------------------------------- GTK 界面
def run_gui(engine):
    import gi

    gi.require_version("Gdk", "4.0")
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk, Gio, GLib, Gtk, Pango

    def load_style():
        display = Gdk.Display.get_default()
        provider = Gtk.CssProvider()
        provider.load_from_data(DEFAULT_CSS.encode("utf-8"))
        Gtk.StyleContext.add_provider_for_display(
            display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        if os.path.isfile(USER_CSS_FILE):
            try:
                with open(USER_CSS_FILE, encoding="utf-8") as fh:
                    user = Gtk.CssProvider()
                    user.load_from_data(fh.read().encode("utf-8"))
                Gtk.StyleContext.add_provider_for_display(
                    display, user, Gtk.STYLE_PROVIDER_PRIORITY_USER)
            except Exception as exc:
                print(f"自定义样式加载失败: {exc}", file=sys.stderr)

    class Picker(Gtk.Application):
        def __init__(self):
            super().__init__(application_id=f"io.github.quickjumper.p{os.getpid()}")
            self.engine = engine
            self.rows = []
            self.result = None
            self.refresh_proc = None
            self.force_list = False   # 空输入时按 ↓ 也能展开目录列表
            self.menu_box = None      # → 打开的项目操作菜单
            self.menu_entries = []
            self.menu_buttons = []
            self.menu_index = 0

        def do_activate(self):
            load_style()

            win = Gtk.ApplicationWindow(application=self, title="QuickJumper")
            win.set_decorated(False)          # 去掉标题栏/关闭按钮等窗口元素
            win.set_resizable(False)          # 高度随“是否有输入”自动收缩/展开
            win.add_css_class("jd-window")
            win.connect("close-request", lambda *_: self.quit())
            win.connect("notify::is-active", self.on_active_changed)

            frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            frame.add_css_class("jd-frame")
            frame.set_size_request(760, -1)   # 宽度固定，收起/展开时不左右跳
            outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            outer.add_css_class("jd-inner")
            frame.append(outer)
            self.inner = outer

            entrybar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            entrybar.add_css_class("jd-entrybar")
            outer.append(entrybar)

            self.entry = Gtk.Entry()
            self.entry.add_css_class("jd-entry")
            self.entry.set_has_frame(False)
            self.entry.set_placeholder_text("搜索目录或文件…")
            self.entry.set_tooltip_text("输入目录或文件名，Enter 跳转，↓ 展开收藏，→ 项目菜单")
            self.entry.set_hexpand(True)
            self.entry.connect("changed", self.on_query_changed)
            self.entry.connect("activate", lambda *_: self.accept("jump"))
            entrybar.append(self.entry)

            go = Gtk.Button()
            go.set_icon_name("go-next-symbolic")
            go.add_css_class("jd-go")
            go.set_tooltip_text("跳转（Enter）")
            go.connect("clicked", lambda *_: self.accept("jump"))
            entrybar.append(go)
            self.go_button = go

            key = Gtk.EventControllerKey()
            key.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            key.connect("key-pressed", self.on_key)
            self.entry.add_controller(key)

            self.model = Gtk.StringList.new([])
            self.selection = Gtk.SingleSelection.new(self.model)
            self.selection.set_autoselect(True)
            self.selection.set_can_unselect(False)

            factory = Gtk.SignalListItemFactory()
            factory.connect("setup", self.row_setup)
            factory.connect("bind", self.row_bind)
            self.view = Gtk.ListView.new(self.selection, factory)
            self.view.set_vexpand(True)
            self.view.add_css_class("jd-results")

            click = Gtk.GestureClick()
            click.connect("pressed", self.on_click)
            self.view.add_controller(click)

            listbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            listbox.add_css_class("jd-list")
            outer.append(listbox)
            self.listbox = listbox

            scroll = Gtk.ScrolledWindow()
            scroll.set_child(self.view)
            scroll.set_min_content_height(400)
            scroll.set_has_frame(False)
            listbox.append(scroll)
            self.scroll = scroll

            bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            self.count = Gtk.Label(xalign=0)
            self.count.add_css_class("jd-status")
            bottom.append(self.count)
            hint = Gtk.Label(xalign=1, hexpand=True)
            hint.add_css_class("jd-status")
            hint.set_text("Enter 跳转 · → 菜单 · Ctrl+C 复制 · Ctrl+O 打开 · Ctrl+T 终端 · Ctrl+D 所在目录")
            bottom.append(hint)
            listbox.append(bottom)
            self.bottom = bottom

            overlay = Gtk.Overlay()
            overlay.set_child(frame)
            self.overlay = overlay

            win.set_child(overlay)
            self.win = win
            self.refresh("")
            preset = os.environ.get("JUMPDIR_QUERY")   # 调试用：预填搜索词
            if preset:
                self.entry.set_text(preset)
            win.present()
            self.entry.grab_focus()
            self.maybe_refresh_index()

            # 调试用：JUMPDIR_SCREENSHOT=/tmp/x.png 时，1.5 秒后自渲染成图片并退出
            debug_menu = os.environ.get("JUMPDIR_MENU")
            if debug_menu == "apps":
                GLib.timeout_add(800, self.show_app_chooser)
            elif debug_menu:
                GLib.timeout_add(800, self.open_menu)
            shot = os.environ.get("JUMPDIR_SCREENSHOT")
            if shot:
                GLib.timeout_add(1500, self.save_screenshot, shot)

        def save_screenshot(self, path):
            try:
                from gi.repository import Gsk
                paintable = Gtk.WidgetPaintable.new(self.win)
                snapshot = Gtk.Snapshot.new()
                paintable.snapshot(snapshot, self.win.get_width(), self.win.get_height())
                node = snapshot.to_node()
                renderer = Gsk.CairoRenderer.new()
                try:
                    renderer.realize_for_display(Gdk.Display.get_default())
                except Exception:
                    renderer.realize(self.win.get_surface())
                texture = renderer.render_texture(node, None)
                texture.save_to_png(path)
                renderer.unrealize()
                print(f"screenshot saved: {path}", file=sys.stderr)
            except Exception as exc:
                print(f"screenshot failed: {exc}", file=sys.stderr)
            self.quit()
            return False

        def on_active_changed(self, win, _pspec):
            """失焦即关闭，和 Listary 的搜索框行为一致。"""
            if win.is_active():
                self._was_active = True
            elif getattr(self, "_was_active", False):
                self.quit()

        # ---- 行渲染 ----
        @staticmethod
        def row_setup(_factory, item):
            label = Gtk.Label(xalign=0)
            label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            for m in ("top", "bottom"):
                getattr(label, f"set_margin_{m}")(4)
            for m in ("start", "end"):
                getattr(label, f"set_margin_{m}")(6)
            item.set_child(label)

        @staticmethod
        def row_bind(_factory, item):
            item.get_child().set_text(item.get_item().get_string())

        # ---- 数据 ----
        def on_query_changed(self, entry):
            self.force_list = False
            self.close_menu()
            self.refresh(entry.get_text())

        def refresh(self, query):
            self.rows = self.engine.search(query)

            # 空输入：只保留胶囊搜索框；有输入（或按了 ↓）：展开结果列表
            show = bool(query.strip()) or self.force_list
            self.listbox.set_visible(show)
            if show:
                self.inner.add_css_class("expanded")
            else:
                self.inner.remove_css_class("expanded")

            display = [pretty(p) + ("/" if is_dir else "") for p, is_dir in self.rows]
            self.model.splice(0, self.model.get_n_items(), display)
            if self.rows:
                self.selection.set_selected(0)
                self.view.scroll_to(0, Gtk.ListScrollFlags.NONE, None)
            idx = (f"索引 {self.engine.index_count} 条"
                   if self.engine.index_ready else "索引构建中…")
            self.count.set_text(f"{len(self.rows)} 项 · {idx}")

        def maybe_refresh_index(self):
            if not os.path.exists(INDEX_CMD):
                return
            try:
                proc = subprocess.Popen(
                    [INDEX_CMD, "--if-stale", "--quiet"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    start_new_session=True)
            except OSError:
                return
            self.refresh_proc = proc

            def waiter():
                proc.wait()
                GLib.idle_add(self.on_index_ready)

            threading.Thread(target=waiter, daemon=True).start()

        def on_index_ready(self):
            self.engine.load_index()
            self.refresh(self.entry.get_text())
            return False

        # ---- 键盘 ----
        def on_key(self, _ctrl, keyval, _code, state):
            ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)

            # 菜单打开时：↑↓ 选择，Enter 执行，Esc/←/→ 关闭
            if self.menu_box:
                if keyval in (Gdk.KEY_Up, Gdk.KEY_KP_Up):
                    self.menu_move(-1)
                    return True
                if keyval in (Gdk.KEY_Down, Gdk.KEY_KP_Down):
                    self.menu_move(1)
                    return True
                if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter):
                    if self.menu_entries:
                        self.menu_run(self.menu_entries[self.menu_index][1])
                    return True
                if keyval in (Gdk.KEY_Escape, Gdk.KEY_Left, Gdk.KEY_Right):
                    self.close_menu()
                    return True
                self.close_menu()
                return False

            if keyval == Gdk.KEY_Right:
                self.open_menu()
                return True
            if keyval == Gdk.KEY_Escape:
                self.quit()
                return True
            if keyval in (Gdk.KEY_Up, Gdk.KEY_KP_Up) or (ctrl and keyval == Gdk.KEY_p):
                self.move(-1)
                return True
            if keyval in (Gdk.KEY_Down, Gdk.KEY_KP_Down) or (ctrl and keyval == Gdk.KEY_n):
                if not self.entry.get_text().strip() and not self.force_list:
                    self.force_list = True      # 空输入按 ↓：展开收藏/常用目录
                    self.refresh("")
                    return True
                self.move(1)
                return True
            if keyval in (Gdk.KEY_Page_Up, Gdk.KEY_Page_Down):
                self.move(-10 if keyval == Gdk.KEY_Page_Up else 10)
                return True
            if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter):
                self.accept("jump")
                return True
            if ctrl and keyval in (Gdk.KEY_c, Gdk.KEY_C, Gdk.KEY_y, Gdk.KEY_Y):
                self.accept("copy")
                return True
            if ctrl and keyval in (Gdk.KEY_o, Gdk.KEY_O):
                self.accept("open")
                return True
            if ctrl and keyval in (Gdk.KEY_t, Gdk.KEY_T):
                self.accept("term")
                return True
            if ctrl and keyval in (Gdk.KEY_d, Gdk.KEY_D):
                self.accept("parent")
                return True
            return False

        def move(self, delta):
            n = self.model.get_n_items()
            if not n:
                return
            cur = self.selection.get_selected()
            if cur == Gtk.INVALID_LIST_POSITION:
                cur = -1
            idx = max(0, min(n - 1, cur + delta))
            self.selection.set_selected(idx)
            self.view.scroll_to(idx, Gtk.ListScrollFlags.NONE, None)

        def on_click(self, _gesture, n_press, _x, _y):
            if n_press == 2:
                self.accept("jump")

        # ---- 项目操作菜单（右方向键） ----
        def selected_path(self):
            idx = self.selection.get_selected()
            if idx == Gtk.INVALID_LIST_POSITION or not (0 <= idx < len(self.rows)):
                return None, None
            return self.rows[idx]

        def open_menu(self):
            if self.menu_box:
                return False
            if not self.listbox.get_visible():
                self.force_list = True
                self.refresh(self.entry.get_text())
            path, is_dir = self.selected_path()
            if not path:
                return False
            name = os.path.basename(path.rstrip(os.sep)) or path

            entries = [("跳转 / 打开", lambda: self.run_action("jump"))]
            if is_dir:
                entries.append(("在文件管理器中打开", lambda: self.run_action("open")))
            else:
                entries.append(("用默认程序打开", lambda: self.run_action("open")))
                entries.append(("用其它程序打开…", self.show_app_chooser))
            entries += [
                ("打开所在目录", lambda: self.run_action("parent")),
                ("在终端打开", lambda: self.run_action("term")),
                ("复制路径", lambda: self.run_action("copy")),
                ("复制文件名", lambda: self.run_action("copyname")),
                ("复制（可粘贴到文件管理器/聊天）", lambda: self.run_action("copyfile")),
            ]
            if is_dir:
                entries.append(("加入收藏", lambda: self.run_action("bookmark")))
            self.show_menu(name, entries)
            return False

        def show_menu(self, title, entries):
            self.close_menu()
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            box.add_css_class("jd-menu")
            box.set_halign(Gtk.Align.START)
            box.set_valign(Gtk.Align.START)

            label = Gtk.Label(label=title, xalign=0)
            label.add_css_class("jd-menutitle")
            label.set_max_width_chars(36)
            label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            box.append(label)

            self.menu_entries = entries
            self.menu_buttons = []
            for text, cb in entries:
                b = Gtk.Button(label=text)
                b.add_css_class("jd-menuitem")
                child = b.get_child()
                if isinstance(child, Gtk.Label):
                    child.set_xalign(0.0)     # 菜单项左对齐，更像系统右键菜单
                b.connect("clicked", lambda _b, cb=cb: self.menu_run(cb))
                box.append(b)
                self.menu_buttons.append(b)

            idx = self.selection.get_selected()
            row_h = 30
            offset = self.scroll.get_vadjustment().get_value()
            y = 96 + idx * row_h - offset
            height = max(self.win.get_height(), 300)
            y = max(64, min(y, height - 120))
            box.set_margin_start(90)
            box.set_margin_top(int(y))

            self.overlay.add_overlay(box)
            self.menu_box = box
            self.menu_index = 0
            self.menu_highlight()

        def close_menu(self):
            if self.menu_box:
                self.overlay.remove_overlay(self.menu_box)
            self.menu_box = None
            self.menu_entries = []
            self.menu_buttons = []
            self.menu_index = 0

        def menu_highlight(self):
            for i, b in enumerate(self.menu_buttons):
                if i == self.menu_index:
                    b.add_css_class("jd-menuitem-active")
                else:
                    b.remove_css_class("jd-menuitem-active")

        def menu_move(self, delta):
            if not self.menu_entries:
                return
            self.menu_index = (self.menu_index + delta) % len(self.menu_entries)
            self.menu_highlight()

        def menu_run(self, cb):
            self.close_menu()
            cb()

        def run_action(self, action):
            self.accept(action)

        def show_app_chooser(self):
            path, is_dir = self.selected_path()
            if not path or is_dir:
                return
            apps = recommended_apps(path)
            if not apps:
                self.show_menu("没有找到可打开该类型的程序", [("返回", self.open_menu)])
                return
            entries = [(f"用 {app.get_name()} 打开",
                        lambda app=app: self.launch_app(app, path)) for app in apps[:12]]
            entries.append(("返回", self.open_menu))
            self.show_menu("选择打开方式", entries)
            return False

        def launch_app(self, appinfo, path):
            try:
                appinfo.launch([Gio.File.new_for_path(path)], None)
            except Exception as exc:
                print(f"打开失败: {exc}", file=sys.stderr)
            self.quit()

        def accept(self, action):
            idx = self.selection.get_selected()
            if idx == Gtk.INVALID_LIST_POSITION or not (0 <= idx < len(self.rows)):
                return
            path = self.rows[idx][0]
            self.result = (action, path)
            try:
                self.engine.record(path)
            except Exception:
                pass
            self.quit()

    app = Picker()
    app.run([])
    return app.result


# ---------------------------------------------------------------- 自测
def self_test():
    global CACHE_DIR, DATA_DIR, INDEX_FILE, META_FILE, FRECENCY_FILE
    tmp = tempfile.mkdtemp(prefix="quickjumper-selftest-")
    CACHE_DIR = os.path.join(tmp, "cache")
    DATA_DIR = os.path.join(tmp, "data")
    INDEX_FILE = os.path.join(CACHE_DIR, "paths.tsv")
    META_FILE = os.path.join(CACHE_DIR, "paths.json")
    FRECENCY_FILE = os.path.join(DATA_DIR, "frecency.json")
    os.makedirs(CACHE_DIR, exist_ok=True)

    static = os.path.join(tmp, "static.txt")
    with open(static, "w", encoding="utf-8") as fh:
        fh.write("/home/alice/work\n/home/alice/sync\n")

    with open(INDEX_FILE, "w", encoding="utf-8") as fh:
        fh.write("d\t/home/alice/work\n"
                 "d\t/home/alice/work/project-alpha\n"
                 "f\t/home/alice/work/project-alpha/readme.md\n"
                 "f\t/home/alice/work/报表/11月 总结.xlsx\n"
                 "f\t/home/alice/.zshrc\n")

    eng = Engine(static)
    assert eng.index_ready and eng.index_count == 5, "索引未加载"

    empty = eng.search("")
    assert empty and empty[0][0] == "/home/alice/work" and empty[0][1], "空查询应返回目录"
    assert all(is_dir for _, is_dir in empty), "空查询不应返回文件"

    hit = eng.search("readme")
    assert hit and hit[0][0].endswith("readme.md") and not hit[0][1], f"文件搜索失败: {hit}"

    hit = eng.search("proj alpha")
    assert hit and "project-alpha" in hit[0][0], f"多关键词模糊失败: {hit}"

    hit = eng.search("报表")
    assert hit and "报表" in hit[0][0], f"中文搜索失败: {hit}"

    hit = eng.search("z")
    assert all(not p.endswith(".zshrc") for p, _ in hit), "单字符不应触发索引搜索"

    assert eng.search("绝对不存在的东西xyz") == [], "无结果应返回空列表"

    # frecency：记录一次后应显著提升基础分
    before = eng.dirs.get("/home/alice/sync", 0)
    eng.record("/home/alice/sync")
    after = frecency_value(load_frecency().get("/home/alice/sync"), time.time())
    assert after > 0 and os.path.isfile(FRECENCY_FILE), "frecency 未写入"
    eng2 = Engine(static)
    assert eng2.dirs["/home/alice/sync"] > before, "frecency 未影响排序"

    assert pretty(os.path.join(HOME, "x")) == "~/x"
    print("self-test: 全部通过")
    print(f"临时目录: {tmp}")
    return 0


def main():
    if "--self-test" in sys.argv:
        return self_test()

    if len(sys.argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    engine = Engine(sys.argv[1])
    result = run_gui(engine)
    if result:
        action, path = result
        print(f"{action}\t{path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
