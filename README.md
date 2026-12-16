# Youtube Downloader

![Downloader_Banner](https://github.com/dnlgalleguillos/youtube-downloader/assets/23320192/c161a2b2-d00a-4599-bf8c-8cc772fda8a5)

A GNOME desktop app (and command-line script) to download videos from **YouTube**, **TikTok** and **Rednote (Xiaohongshu)** on Linux. It uses [yt-dlp](https://github.com/yt-dlp/yt-dlp) as the download engine and a native GTK4 / libadwaita interface.

- Linux OS Debian and Fedora with [GNOME Desktop](https://www.gnome.org/)

## Features

- Paste a link and download — the platform is detected automatically.
- Video as **MP4** (best quality, 1080p, 720p or 480p) or **audio only as MP3**.
- Progress bar with size, speed and time remaining; cancel at any time.
- Choose the download folder (defaults to `~/Videos`, remembered between runs).
- **Use the login of your browser** (Firefox, Chrome, Chromium, Brave, Edge…) for sites that need it — Rednote requires this.
- List of recent downloads with buttons to play the file or open its folder.
- Menu option to update the download engine when a site changes.

## Install

1. Install the system packages:

```bash
  sudo apt install git python3-venv python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 ffmpeg
```

On Fedora: `sudo dnf install git python3-gobject gtk4 libadwaita ffmpeg`

2. Clone the repository and run the installer (no sudo needed):

```bash
  git clone https://github.com/dnlgalleguillos/youtube-downloader.git
  cd youtube-downloader
  ./install.sh
```

The installer creates a virtual environment with the latest yt-dlp and adds **Descargador de Videos** to the GNOME Activities overview. Run `./install.sh` again at any time to update yt-dlp. If you move the project folder, run it again so the menu entry points to the new location. To remove the menu entry: `./install.sh --uninstall`.

## Use

Open **Descargador de Videos** from Activities, paste a link and press **Descargar**.

You can also start it from a terminal, optionally with a link already filled in:

```bash
  .venv/bin/python gui.py "https://www.tiktok.com/@user/video/123"
```

### Rednote

Rednote only shows notes to logged-in users. Log in at [rednote.com](https://www.rednote.com) in your browser, then enable **Usar la sesión de mi navegador** in the app and choose that browser. The app reads your browser's cookies locally; they are never sent anywhere except to Rednote. Links from `rednote.com`, `xiaohongshu.com` and the app's `xhslink.com` share links all work.

## Command line

```bash
  .venv/bin/python youtube_downloader.py                       # asks for the URL and folder
  .venv/bin/python youtube_downloader.py URL ~/Videos          # video
  .venv/bin/python youtube_downloader.py URL ~/Music --audio   # MP3
  .venv/bin/python youtube_downloader.py URL ~/Videos --cookies=firefox
```

## Files

| File | What it does |
| --- | --- |
| `gui.py` | GTK4 / libadwaita app |
| `downloader.py` | Download engine shared by the app and the script (yt-dlp) |
| `youtube_downloader.py` | Command-line version |
| `install.sh` | Creates the virtual environment and the GNOME menu entry |

## Troubleshooting

- **A site stopped working:** sites change often. Use *Menu → Actualizar motor de descarga* (or `./install.sh`) and restart the app.
- **"Este video no está disponible desde tu país o red":** the uploader restricted the video by region.
- **Rednote says it needs a login:** see [Rednote](#rednote) above; make sure you are logged in in the browser you selected.

Keep in mind that downloading videos may violate the terms of service of these sites, so use this app responsibly and only for content you have the right to download.
