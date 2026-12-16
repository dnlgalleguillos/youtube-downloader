# Video Downloader

![Video Downloader — download videos from YouTube, TikTok and Rednote on GNOME](data/banner.png)

A GNOME desktop app (and command-line script) to download videos from **YouTube**, **TikTok** and **Rednote (Xiaohongshu)** on Linux. It uses [yt-dlp](https://github.com/yt-dlp/yt-dlp) as the download engine and a native GTK4 / libadwaita interface.

- Linux OS Debian and Fedora with [GNOME Desktop](https://www.gnome.org/)

## Features

- Paste a link and download — the platform is detected automatically, even when the link comes inside a shared message.
- **Photo posts** (Rednote photo notes and TikTok slideshows): every picture is saved in its own folder (`01.jpg`, `02.jpg`…).
- Video as **MP4** (best quality, 1080p, 720p or 480p) or **audio only as MP3**.
- Progress bar with size, speed and time remaining; cancel at any time.
- Choose the download folder (defaults to `~/Videos`, remembered between runs).
- **Use the login of your browser** (Firefox, Chrome, Chromium, Brave, Edge…, including Flatpak installs) for videos that need it.
- Shows the **last download** under the button (name, then format, quality, size and length, e.g. `MP4 · 1080p · 61.9 MB · 4:12`) with *Open* and *Clear* buttons.
- No download history: only the last download is shown, it is kept in memory only and is gone when you close the app.
- Menu option to update the download engine when a site changes.
- Follows the GNOME light/dark style.

<p align="center">
  <img src="data/screenshots/app-light.png" width="45%" alt="Video Downloader saving the photos of a Rednote post, light mode">
  &nbsp;
  <img src="data/screenshots/app-dark.png" width="45%" alt="Video Downloader downloading a TikTok video, dark mode">
</p>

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

The installer creates a virtual environment with the latest yt-dlp and adds **Video Downloader** to the GNOME Activities overview. Run `./install.sh` again at any time to update yt-dlp. If you move the project folder, run it again so the menu entry points to the new location. To remove the menu entry: `./install.sh --uninstall`.

## Use

Open **Video Downloader** from Activities, paste a link and press **Download**.

You can also start it from a terminal, optionally with a link already filled in:

```bash
  .venv/bin/python gui.py "https://www.tiktok.com/@user/video/123"
```

### Rednote

Use the link from **Share → Copy link** on the note (it contains `xsec_source=pc_share`). Links copied from the home feed often stop working, and Rednote then shows a "page isn't available" error. Links from `rednote.com`, `xiaohongshu.com` and the app's `xhslink.com` share links all work.

If a shared link still fails, log in at [rednote.com](https://www.rednote.com) in your browser, then enable **Use my browser login** in the app and choose that browser. The app reads your browser's cookies locally and only sends them to the site you download from.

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

- **A site stopped working:** sites change often. Use *Menu → Update Download Engine* (or `./install.sh`) and restart the app.
- **"This video is not available in your country or network":** the uploader restricted the video by region.
- **Rednote doesn't show the video:** copy the link again with *Share → Copy link*; see [Rednote](#rednote) above.

Keep in mind that downloading videos may violate the terms of service of these sites, so use this app responsibly and only for content you have the right to download.
