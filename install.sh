#!/usr/bin/env bash
# Brokkr installer - Kali Linux / Debian only. Installs for the current user (no root
# needed except for the optional apt dependencies, which are listed and confirmed first).
#
#   ./install.sh            install / upgrade
#   ./install.sh --dev      run straight from this checkout (symlink, for hacking on Brokkr)
#   ./install.sh --yes      don't ask about apt dependencies / autostart (still lists them)
set -euo pipefail

C="\033[1;38;5;51m"; M="\033[38;5;201m"; G="\033[38;5;48m"; Y="\033[38;5;220m"; R="\033[38;5;196m"; N="\033[0m"
say()  { printf "${C}ᛒ${N} %s\n" "$*"; }
ok()   { printf "${G}✔${N} %s\n" "$*"; }
warn() { printf "${Y}!${N} %s\n" "$*"; }
die()  { printf "${R}✖${N} %s\n" "$*" >&2; exit 1; }

DEV=0; YES=0
for arg in "$@"; do
  case "$arg" in
    --dev) DEV=1 ;;
    --yes|-y) YES=1 ;;
    -h|--help) sed -n '2,8p' "$0"; exit 0 ;;
    *) die "unknown option: $arg" ;;
  esac
done

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
APP_DIR="$DATA/brokkr/app"
BIN_DIR="$HOME/.local/bin"
DESKTOP_DIR="$DATA/applications"
ICON_DIR="$DATA/icons/hicolor/256x256/apps"
AUTOSTART_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"

printf "\n${C}  ᛒᚱᛟᚲᚲᚱ  ${M}BROKKR${N}  SK7LD :: forge-smith of the arsenal\n\n"

# ---- platform guard ----------------------------------------------------------
[[ "$(uname -s)" == "Linux" ]] || die "Brokkr runs on Kali Linux (Debian family) only."
. /etc/os-release 2>/dev/null || die "cannot read /etc/os-release"
if [[ "${ID:-}" == "kali" ]]; then
  ok "Kali detected (${PRETTY_NAME:-kali})"
elif [[ "${ID:-}" == "debian" || " ${ID_LIKE:-} " == *" debian "* ]]; then
  warn "${PRETTY_NAME:-Debian-family} detected - Brokkr is built for Kali; some apt names may differ."
else
  die "Unsupported OS: ${PRETTY_NAME:-unknown}. Brokkr is Kali Linux / Debian only."
fi
[[ $EUID -ne 0 ]] || warn "Running as root: Brokkr will be installed for root only."

command -v python3 >/dev/null || die "python3 is missing (sudo apt install python3)"
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' || die "Python 3.10+ required"

# ---- apt dependencies (listed, confirmed, never silent) -----------------------
need=()
python3 -c 'import gi; gi.require_version("Gtk", "3.0"); from gi.repository import Gtk' 2>/dev/null \
  || need+=(python3-gi gir1.2-gtk-3.0)
python3 -c 'import cairo; import gi; gi.require_foreign("cairo")' 2>/dev/null || need+=(python3-gi-cairo)
command -v git >/dev/null || need+=(git)
python3 -c 'import ensurepip' 2>/dev/null || need+=(python3-venv)
if ((${#need[@]})); then
  say "Missing packages for the desktop companion: ${need[*]}"
  answer="y"
  if ((YES == 0)); then read -r -p "  Install them now with: sudo apt install ${need[*]} ? [Y/n] " answer || true; fi
  if [[ "${answer:-y}" =~ ^[Yy]?$ ]]; then
    sudo apt-get install -y "${need[@]}" || warn "apt failed - the CLI still works; the desktop pet needs GTK."
  else
    warn "Skipped. The CLI works without them; the desktop pet needs python3-gi + gir1.2-gtk-3.0."
  fi
else
  ok "GTK 3, pycairo, git and venv present"
fi

# ---- install the app -----------------------------------------------------------
mkdir -p "$DATA/brokkr" "$BIN_DIR" "$DESKTOP_DIR" "$ICON_DIR"
if ((DEV)); then
  rm -rf "$APP_DIR"; ln -s "$SRC" "$APP_DIR"
  ok "dev mode: $APP_DIR -> $SRC"
else
  rm -rf "$APP_DIR.new"; mkdir -p "$APP_DIR.new"
  cp -r "$SRC/brokkr" "$SRC/README.md" "$SRC/LICENSE" "$APP_DIR.new/"
  [[ -d "$SRC/assets" ]] && cp -r "$SRC/assets" "$APP_DIR.new/"
  find "$APP_DIR.new" -name '__pycache__' -prune -exec rm -rf {} +
  rm -rf "$APP_DIR"; mv "$APP_DIR.new" "$APP_DIR"
  ok "app files -> $APP_DIR"
fi

cat > "$BIN_DIR/brokkr" <<EOF
#!/bin/sh
# Brokkr launcher (written by install.sh)
PYTHONPATH="$APP_DIR\${PYTHONPATH:+:\$PYTHONPATH}" exec python3 -m brokkr "\$@"
EOF
chmod 755 "$BIN_DIR/brokkr"
ok "command -> $BIN_DIR/brokkr"

ICON="utilities-terminal"
if [[ -f "$SRC/assets/brokkr-icon.png" ]]; then
  cp "$SRC/assets/brokkr-icon.png" "$ICON_DIR/brokkr.png"; ICON="brokkr"
fi
sed -e "s|@EXEC@|$BIN_DIR/brokkr|g" -e "s|@ICON@|$ICON|g" "$SRC/packaging/brokkr.desktop.in" \
  > "$DESKTOP_DIR/brokkr.desktop"
command -v update-desktop-database >/dev/null && update-desktop-database "$DESKTOP_DIR" 2>/dev/null || true
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q "$DATA/icons/hicolor" 2>/dev/null || true
ok "menu entry -> $DESKTOP_DIR/brokkr.desktop (Utilities / Security)"

answer="n"
if ((YES == 0)); then read -r -p "  Start Brokkr automatically when you log in? [y/N] " answer || true; fi
if [[ "${answer:-n}" =~ ^[Yy]$ ]]; then
  mkdir -p "$AUTOSTART_DIR"; cp "$DESKTOP_DIR/brokkr.desktop" "$AUTOSTART_DIR/brokkr.desktop"
  ok "autostart enabled ($AUTOSTART_DIR/brokkr.desktop)"
fi

case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *) warn "$BIN_DIR is not on your PATH yet. Add this to ~/.zshrc:  export PATH=\"\$HOME/.local/bin:\$PATH\"" ;;
esac

echo
"$BIN_DIR/brokkr" doctor || true
printf "\n${G}Done.${N} Start the companion with ${C}brokkr${N} (or from the app menu). CLI help: ${C}brokkr -h${N}\n"
printf "${M}Authorised security testing only.${N}\n"
