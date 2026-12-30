# QuickJumper

Listary 风格的 GNOME 快速跳转 / 搜索启动器：按一个全局快捷键，输入几个字符，就能跳到收藏目录、近期目录、常用目录或任意文件。

A Listary-style launcher for GNOME (Wayland & X11): fuzzy-search directories and files, jump into the focused file manager / file dialog, or open a new one.

![空输入时的胶囊搜索框](docs/screenshot-empty.png)
![输入后展开结果](docs/screenshot-results.png)
![右方向键弹出项目操作菜单](docs/screenshot-menu.png)

## English quick start

QuickJumper is a **Listary-style launcher for GNOME** (Wayland and X11). Press a global hotkey, type a few characters, and jump to a favorite folder, a recent folder, or any indexed file.

**Features**

- Borderless capsule search window with a purple action button and a flat translucent grey background (no gradients, no hard rim); collapses to a bare capsule when empty and expands to a rounded panel while typing (CSS themeable)
- Fuzzy search over GTK bookmarks, recently used folders, `zoxide` history and a filename index (multi-keyword and CJK friendly)
- Frecency ranking that learns from your choices
- Smart jump: types the path into the focused file manager or file dialog, otherwise opens a new Nautilus window (files are revealed and selected)
- Per-item action menu (Right arrow): open, open with…, parent folder, terminal, copy path, copy file, add bookmark
- Copying a file offers `text/uri-list` **and** `x-special/gnome-copied-files`, so it pastes into Nautilus **and chat apps** (WeChat, Telegram); images additionally provide `image/png` for pasting as a photo
- Fully themeable through CSS

**Requirements**: Python 3 + PyGObject (GTK 4), `wl-clipboard` (Wayland) or `xclip` (X11), `at-spi2-core`.
Optional: `ydotool` (automatic key injection), `zoxide`, `fd`, `nautilus`.

**Install**

```bash
git clone https://github.com/jimogsh/QuickJumper.git
cd QuickJumper
./install.sh --bind        # link into ~/.local/bin and bind Super+Q
quickjumper-index          # build the filename index
```

**Auto-jump on Wayland** needs `ydotool` running (`systemctl --user enable --now ydotool`) plus write access to `/dev/uinput`; see the udev rule in the Chinese section below. Without it, QuickJumper still works but only copies the path — press `Ctrl+L`, `Ctrl+V`, `Enter` in the dialog yourself. On X11, `xdotool` is enough.

**Keys**

| Key | Action |
|---|---|
| type | fuzzy search directories and files |
| `↓` (empty query) | show bookmarks / frequent folders |
| `Enter` | directories: jump; files: open with the default application (inside a file dialog the path is injected instead, so the file gets selected) |
| `→` | per-item action menu |
| `Ctrl+C` | copy path |
| `Ctrl+O` / `Ctrl+T` / `Ctrl+D` | open / terminal / parent folder |
| `Esc` or focus loss | close |

**Double Commander** is supported through its `Shift+F2` command line: QuickJumper runs `cd "PATH"` there, so navigation happens in the **currently focused panel** (left or right) without starting another instance. To let QuickJumper detect Double Commander, enable Qt accessibility with `QT_ACCESSIBILITY=1 QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1 doublecmd` (or add these variables to its desktop launcher). Without them, Double Commander has no AT-SPI window tree and is treated as “other”.

**Configuration**

- Index roots: `~/.config/quickjumper/roots` (one path per line), then `quickjumper-index --force`
- Theme: `~/.config/quickjumper/style.css` (see `docs/style.css`)
- Usage history: `~/.local/share/quickjumper/frecency.json`

**Notes**: clean-room reimplementation, not affiliated with Listary. Wayland does not allow drawing inside another application's file dialog, so QuickJumper injects keystrokes (`Ctrl+L`, paste, `Enter`) instead of embedding a toolbar. Foreground windows are detected through AT-SPI; applications without an accessibility tree fall back to opening a new file-manager window.

---

## 特性

- **无边框半透明纯灰胶囊搜索框 + 紫色跳转按钮**：单一底色、无渐变、无硬边框；空输入时只有胶囊，输入后展开为圆角面板，失焦自动关闭；样式可用 CSS 完全自定义（也可改回彩虹渐变描边）
- **多源搜索**
  - GTK 书签（Nautilus 侧栏、所有 GTK 文件对话框共用）
  - 最近访问目录（`recently-used.xbel`）
  - `zoxide` 常用目录（可选）
  - 全盘路径索引（`quickjumper-index` 构建，默认家目录）
- **frecency 自学习**：按使用频率和新近度排序，越用越准
- **智能跳转**（AT-SPI 识别前台窗口）
  - 前台是 Nautilus 或文件对话框 → 在原窗口注入 `Ctrl+L` 跳转
  - 前台是 Double Commander → 通过 `Shift+F2` 命令行执行 `cd "路径"`，在**当前焦点面板**跳转（左右面板均可，不启动新实例）
  - 前台是其它窗口 / 桌面 → 一律新开 Nautilus 窗口（不再因 Double Commander 正在运行而切换到它）
- **文件回车即开**：选中文件按 Enter 直接用默认程序打开，不必先进目录（文件对话框中仍是注入路径选中）
- **项目操作菜单**（右方向键）：打开、选择打开方式、所在目录、终端、复制路径、复制文件名、复制文件本身、加入收藏
- **复制即可发送**：复制文件时同时提供 `text/uri-list` 和 `x-special/gnome-copied-files`，既能粘到 Nautilus，也能粘到**微信 / Telegram** 等聊天窗口；图片还会额外提供 `image/png`，可直接粘贴为图片发送
- **外观可完全自定义**：`~/.config/quickjumper/style.css`

## 依赖

| 必需 | 用途 |
|---|---|
| Python 3 + PyGObject（GTK 4） | 界面与搜索引擎 |
| `wl-clipboard`（Wayland）或 `xclip`（X11） | 复制路径、向对话框粘贴 |
| `at-spi2-core` | 识别前台窗口（GNOME 默认有） |

| 可选 | 用途 |
|---|---|
| `ydotool` + `ydotoold` | **自动跳转**所需的按键注入（Wayland 推荐；X11 也可用 `xdotool`） |
| `zoxide` | 把终端里的常用目录加入候选 |
| `fd` | 加速索引构建（没有就用内置 Python 遍历） |
| `nautilus` | 需要新开窗口跳转时 |

没有 `ydotool` 也能用：选中后只复制路径，你手动 `Ctrl+L`、`Ctrl+V` 即可。

## 安装

```bash
git clone https://github.com/jimogsh/QuickJumper.git
cd QuickJumper
./install.sh            # 链接到 ~/.local/bin，并检查依赖
./install.sh --bind     # 顺便把全局快捷键设为 Super+Q
```

`install.sh` 只做用户级改动，不需要 root。

### 启用自动跳转（Wayland）

Arch 示例：

```bash
sudo pacman -S ydotool
echo 'KERNEL=="uinput", SUBSYSTEM=="misc", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput", TAG+="uaccess"' \
  | sudo tee /etc/udev/rules.d/60-uinput.rules
sudo udevadm control --reload-rules && sudo udevadm trigger /dev/uinput
sudo usermod -aG input "$USER"       # 重新登录一次
systemctl --user enable --now ydotool
```

> 某些系统上 `/dev/uinput` 会被其它服务（如 brltty）写入 ACL，导致 `GROUP=input` 不生效，规则里的 `TAG+="uaccess"` 就是为这种情况准备的。

X11 会话下直接 `sudo pacman -S xdotool` 即可，不需要 ydotool。

首次使用先构建索引：

```bash
quickjumper-index          # 默认索引 $HOME
```

索引超过 12 小时会在打开搜索框时自动后台重建。

## 使用

默认快捷键 `Super+Q`（可用 `install.sh --bind` 设置，或在 GNOME 设置 → 键盘 → 自定义快捷键里把命令设为 `quickjumper --force`）。

| 按键 | 作用 |
|---|---|
| 输入文字 | 模糊搜索目录和文件（支持多关键词、中文） |
| `↓`（空输入时） | 展开收藏 / 常用目录 |
| `↑` `↓` | 移动选中项 |
| `Enter` | **目录**：在原窗口注入路径或新开文件管理器窗口；**文件**：直接用默认程序打开（若前台是文件对话框，则注入路径以选中该文件） |
| `→` | 项目操作菜单 |
| `Ctrl+C` / `Ctrl+Y` | 复制路径 |
| `Ctrl+O` | 用默认程序打开 |
| `Ctrl+T` | 在该目录打开终端 |
| `Ctrl+D` | 打开所在目录 |
| `Esc` / 失焦 | 关闭 |

菜单打开时：`↑↓` 选择、`Enter` 执行、`Esc`/`←`/`→` 关闭。

## 配置

**索引根目录**：`~/.config/quickjumper/roots`，一行一个路径，然后 `quickjumper-index --force`。

**外观**：`~/.config/quickjumper/style.css`，优先级高于内置样式。常用项：

```css
.jd-inner {
  border: none;
  background-color: rgba(20, 20, 20, 0.80);  /* 深灰，约 80% 不透明，无渐变 */
  background-image: none;
}
.jd-entry { font-size: 20px; }        /* 字号 */
.jd-go { color: #c5a5ff; }            /* 箭头按钮颜色 */
```

调颜色/透明度：改 `rgba` 的前三个值（灰度）和第四个值（不透明度，0 为全透明、1 为不透明）。

想恢复彩虹渐变描边，把 `.jd-frame` 改为 `padding: 3px; background-image: linear-gradient(...)`，并把 `.jd-inner` 的 `border` 设为 `none`。

完整示例见 [`docs/style.css`](docs/style.css)。删掉该文件即恢复默认。

**Double Commander 前台识别**：需要为 Double Commander 开启 Qt 无障碍，QuickJumper 才能判断“当前活动程序是 Double Commander”：

```bash
QT_ACCESSIBILITY=1 QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1 doublecmd
```

也可以把桌面启动器的 `Exec=` 改为 `env QT_ACCESSIBILITY=1 QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1 doublecmd %F`。
未开启时无法可靠识别 DC 前台，会按“其它窗口”处理并新开 Nautilus。

**使用记录**：`~/.local/share/quickjumper/frecency.json`，删除即重置排序。

## 命令行

```text
quickjumper                 自动判断前台窗口并跳转
quickjumper --copy          只复制路径
quickjumper --force         允许注入按键（Wayland 建议带上）
quickjumper --no-enter      粘贴后不回车，先检查
quickjumper --list          打印静态目录候选
quickjumper --debug         打印前台窗口类型与注入后端
quickjumper --print         输出 "动作<TAB>路径"，便于脚本调用
quickjumper-index [--force|--if-stale|--root PATH|--max N]
quickjumper-picker.py --self-test
```

## 原理与限制

- **不是 Listary 的移植**：Windows 版靠钩进 Win32 公共文件对话框，Linux 没有对应钩子点。QuickJumper 是 clean-room 重写，与 Listary 官方无关。
- **跳转靠“注入按键”而不是注入 UI**：Wayland 不允许向其它进程的窗口里画东西，所以工具条无法像 Listary 那样内嵌进任意对话框。
- **前台识别走 AT-SPI**：少数不暴露无障碍树的程序（部分 Qt 应用）会被判为“其它窗口”，此时会新开文件管理器；路径已复制，可手动粘贴。
- **剪贴板实现**：GTK 在 Wayland 下设置剪贴板需要输入事件序列号，无窗口的后台进程拿不到，因此 `quickjumper-clipboard.py` 在存在 XWayland 时强制使用 X11 后端（Mutter 会把这些 MIME 类型桥接到 Wayland，微信/Telegram 也能读取）。纯 Wayland 且无 XWayland 时退回 `wl-copy` 单格式（`text/uri-list` 或 `image/png`）。
- **索引基于文件名**，不做全文内容搜索。

## License

MIT © jimogsh
