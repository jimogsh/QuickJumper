#!/usr/bin/env bash
# QuickJumper 安装脚本（用户级，无需 root）
#   ./install.sh           安装并检查依赖
#   ./install.sh --bind    顺便把全局快捷键设为 Super+Q
#   ./install.sh --style   顺便写入一份可自定义的 style.css
set -uo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PREFIX="${PREFIX:-$HOME/.local}"
BIN="$PREFIX/bin"
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/quickjumper"
FILES=(quickjumper quickjumper-picker.py quickjumper-index quickjumper-focus.py quickjumper-clipboard.py)

BIND=0
WITH_STYLE=0
for arg in "$@"; do
  case "$arg" in
    --bind)  BIND=1 ;;
    --style) WITH_STYLE=1 ;;
    -h|--help) grep '^#' "$0" | head -5 | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "未知参数: $arg" >&2; exit 2 ;;
  esac
done

info() { printf '\033[32m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[33m[!]\033[0m %s\n' "$*"; }

info "检查依赖"
command -v python3 >/dev/null 2>&1 || { echo "需要 python3" >&2; exit 1; }
python3 -c 'import gi; gi.require_version("Gtk", "4.0")' >/dev/null 2>&1 \
  || { echo "需要 PyGObject + GTK4（Arch: python-gobject gtk4）" >&2; exit 1; }
python3 -c 'import gi; gi.require_version("Atspi", "2.0")' >/dev/null 2>&1 \
  || warn "缺少 Atspi（at-spi2-core），将无法识别前台窗口"

if [ "${XDG_SESSION_TYPE:-}" = wayland ]; then
  command -v wl-copy >/dev/null 2>&1 || warn "缺少 wl-clipboard，复制功能不可用"
  if command -v ydotool >/dev/null 2>&1; then
    [ -w /dev/uinput ] || warn "/dev/uinput 不可写，自动跳转会退回为只复制路径（见 README）"
  else
    warn "未安装 ydotool：自动跳转不可用，将只复制路径（见 README 的启用方法）"
  fi
else
  command -v xclip >/dev/null 2>&1 || warn "缺少 xclip，复制功能不可用"
  command -v xdotool >/dev/null 2>&1 || warn "未安装 xdotool：自动跳转不可用"
fi
command -v zoxide >/dev/null 2>&1 || info "可选：装 zoxide 可把终端常用目录加入候选"
command -v fd >/dev/null 2>&1 || info "可选：装 fd 可加快索引构建"
command -v doublecmd >/dev/null 2>&1 && info "检测到 Double Commander，前台识别需 QT_ACCESSIBILITY=1 QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1（见 README）"

info "安装到 $BIN"
mkdir -p "$BIN"
for f in "${FILES[@]}"; do
  [ -f "$SRC/$f" ] || { echo "缺少文件 $f" >&2; exit 1; }
  chmod +x "$SRC/$f"
  ln -sfn "$SRC/$f" "$BIN/$f"
  printf '    %s -> %s\n' "$BIN/$f" "$SRC/$f"
done

mkdir -p "$CONFIG_DIR"
if [ "$WITH_STYLE" = 1 ] && [ ! -f "$CONFIG_DIR/style.css" ]; then
  cp "$SRC/docs/style.css" "$CONFIG_DIR/style.css"
  info "已写入 $CONFIG_DIR/style.css"
fi

if [ "$BIND" = 1 ]; then
  info "设置 GNOME 全局快捷键 Super+Q"
  BINARY="$BIN/quickjumper" python3 - <<'PY'
import ast
import os
import subprocess

schema = "org.gnome.settings-daemon.plugins.media-keys"
path = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/quickjumper/"
out = subprocess.run(["gsettings", "get", schema, "custom-keybindings"],
                     capture_output=True, text=True).stdout.strip()
current = ast.literal_eval(out) if out.startswith("[") and out != "@as []" else []
if path not in current:
    current.append(path)
subprocess.run(["gsettings", "set", schema, "custom-keybindings", repr(current)])
for key, value in [("name", "QuickJumper"),
                   ("command", os.environ["BINARY"] + " --force"),
                   ("binding", "<Super>q")]:
    subprocess.run(["gsettings", "set", f"{schema}.custom-keybinding:{path}", key, value])
print("    Super+Q ->", os.environ["BINARY"], "--force")
PY
fi

cat <<EOF

$(info "完成")
下一步：
  1. 构建索引：  quickjumper-index
  2. 绑定快捷键：$([ "$BIND" = 1 ] && echo "已设置 Super+Q" || echo "./install.sh --bind，或手动在 GNOME 设置里绑定 $BIN/quickjumper --force")
  3. 需要自动跳转（而非只复制路径）时，按 README 配置 ydotool
EOF
