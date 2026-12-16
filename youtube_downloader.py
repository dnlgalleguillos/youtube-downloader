"""Command-line version: download a video from YouTube, TikTok or Rednote.

Usage:
    python youtube_downloader.py [URL] [OUTPUT_DIR] [--audio] [--cookies=firefox]

--cookies uses the login of that browser (needed for Rednote).

Without arguments it asks for the URL and the output folder.
"""

import sys

from downloader import Download, detect_platform, extract_url, friendly_error


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    audio_only = '--audio' in sys.argv
    cookies = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--cookies=')), None)

    url = args[0] if args else input("Enter the video URL (YouTube, TikTok, Rednote): ")
    if len(args) > 1:
        output_path = args[1]
    elif args:
        output_path = '.'
    else:
        output_path = input("Enter the output path (press Enter for the current directory): ") or '.'

    url = extract_url(url)
    platform = detect_platform(url)
    if platform is None:
        print("Error: that is not a valid URL")
        return 1
    print(f"Platform: {platform}")

    def progress(fraction, text):
        pct = f'{fraction * 100:5.1f}% ' if fraction is not None else ''
        print(f'\r{pct}{text}'.ljust(70), end='', flush=True)

    def status(text):
        print(f'\n{text}' if text else '', flush=True)

    try:
        download = Download(url, output_path, audio_only=audio_only, cookies_browser=cookies,
                            on_progress=progress, on_status=status)
        path = download.run()
    except KeyboardInterrupt:
        print("\nCancelled")
        return 1
    except Exception as e:
        print(f"\nError: {friendly_error(e, platform, bool(cookies))}")
        return 1

    if download.details:
        print(f"\n{download.details}", end='')
    if download.image_count:
        n = download.image_count
        print(f"\nSaved {n} image{'s' if n != 1 else ''} in: {path}")
    else:
        print(f"\nDownloaded successfully: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
