#!/usr/bin/env bash
# Install "Descargador de Videos" for the current user (no sudo needed).
#
#   ./install.sh             install or update (also updates yt-dlp)
#   ./install.sh --uninstall remove the app menu entry and icon
set -euo pipefail

APP_ID="io.github.dnlgalleguillos.VideoDownloader"
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$DIR/.venv"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
DESKTOP_FILE="$DATA_HOME/applications/$APP_ID.desktop"
ICON_FILE="$DATA_HOME/icons/hicolor/scalable/apps/$APP_ID.svg"

refresh_caches() {
    command -v update-desktop-database >/dev/null && update-desktop-database -q "$DATA_HOME/applications" || true
    command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t "$DATA_HOME/icons/hicolor" || true
}

if [[ "${1:-}" == "--uninstall" ]]; then
    rm -f "$DESKTOP_FILE" "$ICON_FILE"
    refresh_caches
    echo "Removed the menu entry. The project folder (and $VENV) was left untouched."
    exit 0
fi

# 1. System packages (GTK4, libadwaita, ffmpeg) come from the distribution.
if ! command -v ffmpeg >/dev/null \
   || ! python3 -c "import venv, gi; gi.require_version('Gtk', '4.0'); gi.require_version('Adw', '1')" 2>/dev/null; then
    echo "Missing system packages. Install them with:"
    if command -v apt >/dev/null; then
        echo "    sudo apt install python3-venv python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 ffmpeg"
    else
        echo "    sudo dnf install python3-gobject gtk4 libadwaita ffmpeg"
    fi
    exit 1
fi

# 2. Virtual environment with the latest yt-dlp (it can use the system GTK).
if [[ ! -x "$VENV/bin/python" ]] || ! grep -q "include-system-site-packages = true" "$VENV/pyvenv.cfg"; then
    echo "Creating virtual environment..."
    rm -rf "$VENV"
    python3 -m venv --system-site-packages "$VENV"
fi
echo "Installing/updating yt-dlp..."
"$VENV/bin/python" -m pip install --quiet --upgrade pip
"$VENV/bin/python" -m pip install --quiet --upgrade -r "$DIR/requirements.txt"

# 3. GNOME menu entry and icon.
mkdir -p "$(dirname "$DESKTOP_FILE")" "$(dirname "$ICON_FILE")"
cp "$DIR/data/icons/hicolor/scalable/apps/$APP_ID.svg" "$ICON_FILE"
cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=Descargador de Videos
GenericName=Video Downloader
Comment=Descarga videos de YouTube, TikTok y Rednote
Exec="$VENV/bin/python" "$DIR/gui.py"
Icon=$APP_ID
Terminal=false
Categories=AudioVideo;Video;GTK;GNOME;
Keywords=youtube;tiktok;rednote;xiaohongshu;video;download;descargar;mp3;
StartupNotify=true
EOF
refresh_caches

echo
echo "Installed. Open \"Descargador de Videos\" from the GNOME Activities overview."
echo "To run it from a terminal: \"$VENV/bin/python\" \"$DIR/gui.py\""
