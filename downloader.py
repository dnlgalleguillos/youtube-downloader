"""Download engine shared by the GTK app and the command-line script.

Uses yt-dlp, which supports YouTube, TikTok, Rednote (Xiaohongshu) and
many other sites. ffmpeg is needed to merge video+audio and to make MP3s.
"""

import os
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


def detect_platform(url):
    """Return 'YouTube', 'TikTok', 'Rednote', 'Other' or None if not a URL."""
    url = url.strip()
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
            opts['cookiesfrombrowser'] = (self.cookies_browser,)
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
                parts.append(f'{_size(done)} de {_size(total)}')
            else:
                parts.append(_size(done))
            if d.get('speed'):
                parts.append(f'{_size(d["speed"])}/s')
            if d.get('eta') is not None:
                parts.append(f'quedan {_duration(d["eta"])}')
            self.on_progress(fraction, ' · '.join(parts))

    def _postprocessor_hook(self, d):
        if self._cancelled:
            raise DownloadCancelled('Cancelled')
        if d['status'] == 'started':
            name = d.get('postprocessor', '')
            if name == 'Merger':
                self.on_status('Uniendo video y audio…')
            elif name == 'ExtractAudio':
                self.on_status('Convirtiendo a MP3…')

    def run(self):
        """Download and return the final file path. Raises on error/cancel."""
        if shutil.which('ffmpeg') is None:
            raise RuntimeError('Falta ffmpeg. Instálalo con: sudo apt install ffmpeg')
        os.makedirs(self.output_dir, exist_ok=True)

        self.on_status('Obteniendo información…')
        with yt_dlp.YoutubeDL(self._options()) as ydl:
            if urlparse(self.url).hostname in ('xhslink.com', 'www.xhslink.com'):
                # Rednote short link: follow the redirect to the real note.
                with ydl.urlopen(self.url) as response:
                    self.url = normalize_url(response.url)
            info = ydl.extract_info(self.url, download=False)
            if info.get('_type') == 'playlist':
                entries = [e for e in info.get('entries') or [] if e]
                if not entries:
                    raise RuntimeError('No se encontró ningún video en ese enlace')
                info = entries[0]
            self.title = info.get('title') or info.get('id')
            self.on_status(f'Descargando: {self.title}')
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


REDNOTE_LOGIN_HINT = ('Rednote no mostró el video. Rednote exige tener la sesión iniciada: '
                      'entra en rednote.com con tu navegador y activa '
                      '"Usar la sesión de mi navegador".')


def friendly_error(exc, platform=None, used_cookies=False):
    """Turn a yt-dlp exception into a short Spanish message."""
    text = str(exc)
    if text.startswith('ERROR: '):
        text = text[7:]
    low = text.lower()
    if 'could not find' in low and 'cookies database' in low:
        return 'No se encontraron las cookies de ese navegador. ¿Está instalado y has iniciado sesión?'
    if platform == 'Rednote' and ('300031' in low or 'no video formats' in low
                                  or '/404' in low or 'unsupported url' in low):
        if used_cookies:
            return ('Rednote no mostró el video. Puede que la nota sea solo de imágenes, '
                    'que se haya borrado o que la sesión del navegador haya caducado.')
        return REDNOTE_LOGIN_HINT
    if 'ip address is blocked' in low:
        return 'Este video no está disponible desde tu país o red.'
    if 'unsupported url' in low:
        return 'Ese enlace no es compatible.'
    if 'private' in low or 'login' in low or 'cookies' in low:
        return 'El video es privado o requiere iniciar sesión.'
    if 'not available' in low or 'unavailable' in low:
        return 'El video no está disponible.'
    if 'unable to download' in low and ('http error' in low or 'network' in low):
        return 'Error de red al descargar. Revisa tu conexión e inténtalo de nuevo.'
    return text.splitlines()[0][:300] if text else 'Error desconocido.'
