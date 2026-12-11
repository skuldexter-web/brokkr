#!/usr/bin/env bash
# Remove Brokkr for the current user. Tools you installed with apt stay installed.
set -euo pipefail
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}"
CACHE="${XDG_CACHE_HOME:-$HOME/.cache}"

rm -rf "$DATA/brokkr/app"
rm -f "$HOME/.local/bin/brokkr" "$DATA/applications/brokkr.desktop" "$CONF/autostart/brokkr.desktop" \
      "$DATA/icons/hicolor/256x256/apps/brokkr.png"
rm -rf "$CACHE/brokkr"
echo "✔ Brokkr app, launcher, menu entry and autostart removed."

if [[ -d "$DATA/brokkr" ]]; then
  read -r -p "Also delete tools Brokkr cloned + favourites/history ($DATA/brokkr)? [y/N] " a || true
  if [[ "${a:-n}" =~ ^[Yy]$ ]]; then
    for w in "$HOME"/.local/bin/*; do
      [[ -f "$w" ]] && head -c 400 "$w" | grep -q "brokkr-managed" && rm -f "$w"
    done
    rm -rf "$DATA/brokkr"
    echo "✔ cloned tools, launchers and state removed."
  fi
fi
if [[ -d "$CONF/brokkr" ]]; then
  read -r -p "Delete settings ($CONF/brokkr)? [y/N] " a || true
  [[ "${a:-n}" =~ ^[Yy]$ ]] && rm -rf "$CONF/brokkr" && echo "✔ settings removed."
fi
echo "Tools installed via apt are untouched (remove them with apt if you want)."
