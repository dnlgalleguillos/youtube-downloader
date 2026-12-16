"""Download engine shared by the GTK app and the command-line script.

Uses yt-dlp, which supports YouTube, TikTok, Rednote (Xiaohongshu) and
many other sites. ffmpeg is needed to merge video+audio and to make MP3s.
"""

import os
import re
import shutil
from urllib.parse import urlparse, urlunparse

import yt_dlp
from yt_dlp.extractor.tiktok import TikTokIE
from yt_dlp.extractor.xiaohongshu import XiaoHongShuIE
from yt_dlp.networking import Request
from yt_dlp.utils import DownloadCancelled, url_or_none
from yt_dlp.utils.traversal import traverse_obj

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


class RednoteNoteIE(XiaoHongShuIE):
    """yt-dlp's Rednote extractor, plus the pictures of photo notes."""
    _VALID_URL = XiaoHongShuIE._VALID_URL
    IE_NAME = 'XiaoHongShu'
    _TESTS = []
    _state = None

    def _search_json(self, *args, **kwargs):
        result = super()._search_json(*args, **kwargs)
        self._state = result  # the page's initial state, which holds imageList
        return result

    def _real_extract(self, url):
        info = super()._real_extract(url)
        note = traverse_obj(self._state, ('note', 'noteDetailMap', info['id'], 'note')) or {}
        if not info.get('formats') and note.get('type') != 'video':
            info['_images'] = traverse_obj(note, ('imageList', ..., {
                lambda img: url_or_none(img.get('urlDefault')) or url_or_none(img.get('url'))}))
        return info


class TikTokPostIE(TikTokIE):
    """TikTok posts, including photo posts (slideshows): yt-dlp alone only
    saves their music, so return the pictures instead."""
    _VALID_URL = (r'https?://(?:www\.)?tiktok\.com/@(?P<user_id>[\w.-]+)/'
                  r'(?:video|photo)/(?P<id>\d+)')
    IE_NAME = 'TikTok'
    _TESTS = []

    def _real_extract(self, url):
        post_id, user_id = self._match_valid_url(url).group('id', 'user_id')
        # The /photo/ page carries no data; the /video/ page has both kinds.
        video_url = self._create_url(user_id, post_id)
        data, status = self._extract_web_data_and_status(video_url, post_id, fatal=False)
        images = traverse_obj(data, ('imagePost', 'images', ..., 'imageURL', 'urlList',
                                     0, {url_or_none}))
        if images:
            return {
                'id': post_id,
                'title': traverse_obj(data, ('desc', {str})) or f'TikTok photos {post_id}',
                'formats': [],
                '_images': images,
            }
        if data and status == 0:
            return self._parse_aweme_video_web(data, video_url, post_id)
        return super()._real_extract(video_url)  # reports the right error


_EXTRA_IES = (RednoteNoteIE, TikTokPostIE)
_IMAGE_EXTS = {'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp',
               'image/heic': 'heic', 'image/avif': 'avif', 'image/gif': 'gif'}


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
        self.image_count = 0  # > 0 when the link was a photo post
        self.kind = None      # 'video', 'audio' or 'images' once finished
        self.details = ''     # e.g. 'MP4 · 1080p · 61.9 MB · 4:12'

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
            for ie in _EXTRA_IES:
                ydl.add_info_extractor(ie())
            info = self._extract(ydl)
            if info.get('_type') == 'playlist':
                entries = [e for e in info.get('entries') or [] if e]
                if not entries:
                    raise RuntimeError('No video found at that link')
                info = entries[0]
            self.title = info.get('title') or info.get('id')
            if info.get('_images'):
                return self._save_images(ydl, info)
            self.on_status(f'Downloading: {self.title}')
            info = ydl.process_ie_result(info, download=True)

        downloads = info.get('requested_downloads') or []
        path = downloads[-1].get('filepath') if downloads else None
        path = path or info.get('filepath') or info.get('_filename')
        self._describe(path, info)
        return path

    def _describe(self, path, info):
        """Fill kind and details: a short line about the finished file."""
        ext = os.path.splitext(path or '')[1].lstrip('.').lower()
        self.kind = 'audio' if self.audio_only or ext in ('mp3', 'm4a', 'opus') else 'video'
        parts = [ext.upper()] if ext else []
        if self.kind == 'audio':
            if ext == 'mp3':
                parts.append('192 kbps')
        elif info.get('height'):
            parts.append(f'{info["height"]}p')
        if path and os.path.isfile(path):
            parts.append(_size(os.path.getsize(path)))
        if info.get('duration'):
            parts.append(_clock(info['duration']))
        self.details = ' · '.join(parts)

    def _extract(self, ydl):
        """Get the raw info for the link, following short links and redirects,
        and using our own extractors for photo posts."""
        url = self.url
        host = urlparse(url).hostname or ''
        if host in ('xhslink.com', 'www.xhslink.com'):
            # Rednote short link: follow the redirect to the real note.
            with ydl.urlopen(url) as response:
                url = normalize_url(response.url)
        elif host in ('vm.tiktok.com', 'vt.tiktok.com') or urlparse(url).path.startswith('/t/'):
            # TikTok short link: may point to a photo post, so resolve it here.
            req = Request(url, headers={'User-Agent': 'facebookexternalhit/1.1'},
                          method='HEAD')
            with ydl.urlopen(req) as response:
                url = response.url
        for _ in range(5):
            ie_key = next((ie.ie_key() for ie in _EXTRA_IES if ie.suitable(url)), None)
            info = ydl.extract_info(url, download=False, process=False, ie_key=ie_key)
            if info.get('_type') not in ('url', 'url_transparent'):
                return info
            url = info['url']
        raise RuntimeError('Too many redirects')

    def _save_images(self, ydl, info):
        """Save every picture of a photo post into its own folder."""
        images = info['_images']
        name = ydl.prepare_filename(info, outtmpl='%(title).90B [%(id)s]')
        folder = os.path.join(self.output_dir, os.path.basename(name))
        os.makedirs(folder, exist_ok=True)
        headers = {'Referer': self.url}
        for n, image_url in enumerate(images, 1):
            if self._cancelled:
                raise DownloadCancelled('Cancelled')
            self.on_status(f'Saving image {n} of {len(images)}: {self.title}')
            self.on_progress((n - 1) / len(images), f'{n - 1} of {len(images)} images')
            with ydl.urlopen(Request(image_url, headers=headers)) as response:
                data = response.read()
                ctype = (response.headers.get('Content-Type') or '').split(';')[0].strip()
            ext = _IMAGE_EXTS.get(ctype) or _sniff_ext(data)
            with open(os.path.join(folder, f'{n:02d}.{ext}'), 'wb') as f:
                f.write(data)
        self.on_progress(1, f'{len(images)} images')
        self.image_count = len(images)
        self.kind = 'images'
        total = sum(os.path.getsize(os.path.join(folder, f)) for f in os.listdir(folder)
                    if os.path.isfile(os.path.join(folder, f)))
        self.details = (f'{len(images)} image{"s" if len(images) != 1 else ""} · '
                        f'{_size(total)}')
        return folder


def _sniff_ext(data):
    if data[:3] == b'\xff\xd8\xff':
        return 'jpg'
    if data[:8] == b'\x89PNG\r\n\x1a\n':
        return 'png'
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'webp'
    if data[4:12] in (b'ftypheic', b'ftypmif1', b'ftypheix'):
        return 'heic'
    if data[4:12] == b'ftypavif':
        return 'avif'
    return 'jpg'


def _size(n):
    for unit in ('B', 'KB', 'MB', 'GB'):
        if n < 1024 or unit == 'GB':
            return f'{n:.0f} {unit}' if unit in ('B', 'KB') else f'{n:.1f} {unit}'
        n /= 1024


def _clock(seconds):
    """Video length as 4:12 or 1:02:03."""
    seconds = int(seconds)
    h, m, s = seconds // 3600, seconds % 3600 // 60, seconds % 60
    return f'{h}:{m:02d}:{s:02d}' if h else f'{m}:{s:02d}'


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
                    '(Share → Copy link) and try again. Your login may also have expired.')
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
