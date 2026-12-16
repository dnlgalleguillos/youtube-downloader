"""Download engine shared by the GTK app and the command-line script.

Uses yt-dlp, which supports YouTube, TikTok, Rednote (Xiaohongshu) and
many other sites. ffmpeg is needed to merge video+audio and to make MP3s.
"""

import os
import re
import shutil
from urllib.parse import urlparse, urlunparse

import yt_dlp
from yt_dlp.utils import DownloadCancelled

PLATFORMS = {
    'YouTube': ('youtube.com', 'youtu.be'),
    'TikTok': ('tiktok.com',),
    'Rednote': ('xiaohongshu.com', 'xhslink.com', 'rednote.com'),
}

QUALITIES = {
    'best': None,
    '1080p': 1080,
    '720p': 720,
    '480p': 480,
}


_URL_RE = re.compile(r'(?:https?://|www\.)[^\s<>"\'，。！]+', re.I)
_BARE_RE = re.compile(
    r'(?:[a-z0-9-]+\.)*(?:youtube\.com|youtu\.be|tiktok\.com|xiaohongshu\.com|'
    r'xhslink\.com|rednote\.com)/[^\s<>"\'，。！]*', re.I)


def extract_url(text):
    """Pull the first link out of pasted text (share messages often wrap the
    link in a title and other words). Returns '' if there is no link."""
    text = (text or '').strip()
    match = _URL_RE.search(text) or _BARE_RE.search(text)
    return match.group(0).rstrip('.,;:!?)]}') if match else ''


def detect_platform(url):
    """Return 'YouTube', 'TikTok', 'Rednote', 'Other' or None if not a URL."""
    url = extract_url(url)
    if not url:
        return None
    if '://' not in url:
        url = 'https://' + url
    host = (urlparse(url).hostname or '').lower()
    if '.' not in host:
        return None
    for name, domains in PLATFORMS.items():
        if any(host == d or host.endswith('.' + d) for d in domains):
            return name
    return 'Other'


# Browsers whose login cookies yt-dlp can read (label, yt-dlp name).
BROWSERS = [
    ('Firefox', 'firefox'),
    ('Google Chrome', 'chrome'),
    ('Chromium', 'chromium'),
    ('Brave', 'brave'),
    ('Microsoft Edge', 'edge'),
    ('Vivaldi', 'vivaldi'),
    ('Opera', 'opera'),
]


# Profile folders of Chromium-based browsers: normal install, then Flatpak.
# yt-dlp only knows the normal paths (and Flatpak Firefox), so for Flatpak
# browsers we pass the profile folder ourselves.
_BROWSER_DIRS = {
    'brave': ('~/.config/BraveSoftware/Brave-Browser',
              '~/.var/app/com.brave.Browser/config/BraveSoftware/Brave-Browser'),
    'chrome': ('~/.config/google-chrome',
               '~/.var/app/com.google.Chrome/config/google-chrome'),
    'chromium': ('~/.config/chromium',
                 '~/.var/app/org.chromium.Chromium/config/chromium'),
    'edge': ('~/.config/microsoft-edge',
             '~/.var/app/com.microsoft.Edge/config/microsoft-edge'),
    'vivaldi': ('~/.config/vivaldi',
                '~/.var/app/com.vivaldi.Vivaldi/config/vivaldi'),
    'opera': ('~/.config/opera',
              '~/.var/app/com.opera.Opera/config/opera'),
}


def cookies_source(browser):
    """yt-dlp 'cookiesfrombrowser' tuple for a browser, finding Flatpak installs."""
    dirs = _BROWSER_DIRS.get(browser)
    if dirs:
        native, flatpak = (os.path.expanduser(d) for d in dirs)
        if not os.path.isdir(native) and os.path.isdir(flatpak):
            return (browser, flatpak)
    return (browser,)


def normalize_url(url):
    """Add a scheme and map rednote.com to xiaohongshu.com (what yt-dlp knows)."""
    url = url.strip()
    if '://' not in url:
        url = 'https://' + url
    parts = urlparse(url)
    host = (parts.hostname or '').lower()
    if host == 'rednote.com' or host.endswith('.rednote.com'):
        parts = parts._replace(netloc='www.xiaohongshu.com')
        url = urlunparse(parts)
    return url


class _QuietLogger:
    """Keep yt-dlp from printing to the terminal; errors arrive as exceptions."""
    def debug(self, msg):
        pass

    def info(self, msg):
        pass

    def warning(self, msg):
        pass

    def error(self, msg):
        pass


def engine_version():
    return yt_dlp.version.__version__


def _js_runtimes():
    # yt-dlp needs a JavaScript runtime for YouTube; enable any we can find.
    runtimes = {name: {} for name in ('deno', 'node', 'bun') if shutil.which(name)}
    return runtimes or {'deno': {}}


class Download:
    """One download. Call run() from a worker thread; cancel() from anywhere."""

    def __init__(self, url, output_dir, audio_only=False, quality='best',
                 cookies_browser=None, on_progress=None, on_status=None):
        self.url = normalize_url(url)
        self.platform = detect_platform(url)
        self.cookies_browser = cookies_browser
        self.output_dir = os.path.expanduser(output_dir)
        self.audio_only = audio_only
        self.quality = QUALITIES.get(quality)
        self.on_progress = on_progress or (lambda fraction, text: None)
        self.on_status = on_status or (lambda text: None)
        self._cancelled = False
        self.title = None

    def cancel(self):
        self._cancelled = True

    def _options(self):
        opts = {
            'outtmpl': os.path.join(self.output_dir, '%(title).90B [%(id)s].%(ext)s'),
            'noplaylist': True,
            'quiet': True,
            'no_warnings': True,
            'noprogress': True,
            'logger': _QuietLogger(),
            'restrictfilenames': False,
            'windowsfilenames': True,
            'js_runtimes': _js_runtimes(),
            'progress_hooks': [self._progress_hook],
            'postprocessor_hooks': [self._postprocessor_hook],
        }
        if self.cookies_browser:
            opts['cookiesfrombrowser'] = cookies_source(self.cookies_browser)
        if self.audio_only:
            opts['format'] = 'bestaudio/best'
            opts['postprocessors'] = [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': 'mp3',
                'preferredquality': '192',
            }]
        else:
            height = f'[height<={self.quality}]' if self.quality else ''
            opts['format'] = f'bv*{height}+ba/b{height}/bv*+ba/b'
            # Prefer H.264/AAC so the MP4 plays everywhere.
            opts['format_sort'] = (['res:%d' % self.quality] if self.quality else []) + \
                ['vcodec:h264', 'acodec:aac']
            opts['merge_output_format'] = 'mp4'
        return opts

    def _progress_hook(self, d):
        if self._cancelled:
            raise DownloadCancelled('Cancelled')
        if d['status'] == 'downloading':
            done = d.get('downloaded_bytes') or 0
            total = d.get('total_bytes') or d.get('total_bytes_estimate')
            fraction = done / total if total else None
            parts = []
            if total:
                parts.append(f'{_size(done)} of {_size(total)}')
            else:
                parts.append(_size(done))
            if d.get('speed'):
                parts.append(f'{_size(d["speed"])}/s')
            if d.get('eta') is not None:
                parts.append(f'{_duration(d["eta"])} left')
            self.on_progress(fraction, ' · '.join(parts))

    def _postprocessor_hook(self, d):
        if self._cancelled:
            raise DownloadCancelled('Cancelled')
        if d['status'] == 'started':
            name = d.get('postprocessor', '')
            if name == 'Merger':
                self.on_status('Merging video and audio…')
            elif name == 'ExtractAudio':
                self.on_status('Converting to MP3…')

    def run(self):
        """Download and return the final file path. Raises on error/cancel."""
        if shutil.which('ffmpeg') is None:
            raise RuntimeError('ffmpeg is missing. Install it with: sudo apt install ffmpeg')
        os.makedirs(self.output_dir, exist_ok=True)

        self.on_status('Getting video info…')
        with yt_dlp.YoutubeDL(self._options()) as ydl:
            if self.cookies_browser:
                try:
                    ydl.cookiejar  # read the browser cookies now, to report errors clearly
                except Exception as e:  # noqa: BLE001
                    raise RuntimeError(
                        f'Could not read the cookies of {self.cookies_browser} '
                        f'({e}). Turn off "Use my browser login" or pick another '
                        'browser.') from e
            if urlparse(self.url).hostname in ('xhslink.com', 'www.xhslink.com'):
                # Rednote short link: follow the redirect to the real note.
                with ydl.urlopen(self.url) as response:
                    self.url = normalize_url(response.url)
            info = ydl.extract_info(self.url, download=False)
            if info.get('_type') == 'playlist':
                entries = [e for e in info.get('entries') or [] if e]
                if not entries:
                    raise RuntimeError('No video found at that link')
                info = entries[0]
            self.title = info.get('title') or info.get('id')
            self.on_status(f'Downloading: {self.title}')
            info = ydl.process_ie_result(info, download=True)

        downloads = info.get('requested_downloads') or []
        path = downloads[-1].get('filepath') if downloads else None
        return path or info.get('filepath') or info.get('_filename')


def _size(n):
    for unit in ('B', 'KB', 'MB', 'GB'):
        if n < 1024 or unit == 'GB':
            return f'{n:.0f} {unit}' if unit in ('B', 'KB') else f'{n:.1f} {unit}'
        n /= 1024


def _duration(seconds):
    seconds = int(seconds)
    if seconds >= 3600:
        return f'{seconds // 3600} h {seconds % 3600 // 60} min'
    if seconds >= 60:
        return f'{seconds // 60} min {seconds % 60} s'
    return f'{seconds} s'


REDNOTE_LOGIN_HINT = ('Rednote did not show the video. Copy the link from Rednote with '
                      '"Share → Copy link" and try again. If it still fails, log in at '
                      'rednote.com and turn on "Use my browser login".')


def friendly_error(exc, platform=None, used_cookies=False):
    """Turn a yt-dlp exception into a short, friendly message."""
    text = str(exc)
    if text.startswith('ERROR: '):
        text = text[7:]
    low = text.lower()
    if text.startswith('Could not read the cookies'):
        return text
    if 'could not find' in low and 'cookies database' in low:
        return 'No cookies found for that browser. Is it installed and are you logged in?'
    if platform == 'Rednote' and ('300031' in low or 'no video formats' in low
                                  or 'initial state' in low
                                  or '/404' in low or 'unsupported url' in low):
        if used_cookies:
            return ('Rednote did not show the video. Copy the link again from your browser '
                    '(Share → Copy link) and try again. The note may also be images only, '
                    'or your login may have expired.')
        return REDNOTE_LOGIN_HINT
    if 'ip address is blocked' in low:
        return 'This video is not available in your country or network.'
    if 'unsupported url' in low:
        return 'That link is not supported.'
    if 'private' in low or 'login' in low or 'cookies' in low:
        return 'The video is private or requires a login.'
    if 'not available' in low or 'unavailable' in low:
        return 'The video is not available.'
    if 'unable to download' in low and ('http error' in low or 'network' in low):
        return 'Network error while downloading. Check your connection and try again.'
    return text.splitlines()[0][:300] if text else 'Unknown error.'
