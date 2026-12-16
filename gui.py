"""Video Downloader — GTK4/libadwaita app for GNOME.

Downloads videos from YouTube, TikTok and Rednote using downloader.py.
"""

import json
import os
import shutil
import subprocess
import sys
import threading

import gi

gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

from downloader import (BROWSERS, Download, DownloadCancelled,  # noqa: E402
                        detect_platform, engine_version, extract_url,
                        friendly_error)

APP_ID = 'io.github.dnlgalleguillos.VideoDownloader'
APP_NAME = 'Video Downloader'
VERSION = '2.0'
HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(GLib.get_user_config_dir(), 'video-downloader', 'config.json')

FORMATS = ['Video (MP4)', 'Audio only (MP3)']
QUALITY_LABELS = ['Best available', '1080p', '720p', '480p']
QUALITY_KEYS = ['best', '1080p', '720p', '480p']


def load_config():
    try:
        with open(CONFIG_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_config(config):
    try:
        os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)
        with open(CONFIG_FILE, 'w') as f:
            json.dump(config, f, indent=2)
    except OSError:
        pass


def default_folder():
    return (GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_VIDEOS)
            or os.path.expanduser('~/Videos'))


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title=APP_NAME)
        self.set_default_size(560, 720)
        self.set_size_request(360, 400)

        self.config = load_config()
        self.folder = self.config.get('folder') or default_folder()
        self.download = None
        self.pulse_id = 0

        # Header bar
        header = Adw.HeaderBar()
        header.set_title_widget(Adw.WindowTitle(title=APP_NAME,
                                                subtitle='YouTube · TikTok · Rednote'))
        menu = Gio.Menu()
        menu.append('Update Download Engine', 'app.update-engine')
        menu.append('About Video Downloader', 'app.about')
        header.pack_end(Gtk.MenuButton(icon_name='open-menu-symbolic', menu_model=menu,
                                       tooltip_text='Main Menu'))

        self.toasts = Adw.ToastOverlay()
        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(header)
        toolbar.set_content(self.toasts)
        self.set_content(toolbar)

        page = Adw.PreferencesPage()
        self.toasts.set_child(page)

        # --- Link -----------------------------------------------------------
        link_group = Adw.PreferencesGroup(
            title='Link',
            description='Paste a link to a YouTube, TikTok or Rednote video or photo post.')
        page.add(link_group)

        self.url_row = Adw.EntryRow(title='Video link')
        self.url_row.set_input_purpose(Gtk.InputPurpose.URL)
        self.url_row.connect('changed', self.on_url_changed)
        self.url_row.connect('entry-activated', lambda *_: self.on_download_clicked(None))

        self.platform_label = Gtk.Label(valign=Gtk.Align.CENTER, visible=False)
        self.platform_label.add_css_class('caption-heading')
        self.platform_label.add_css_class('accent')
        self.url_row.add_suffix(self.platform_label)

        paste = Gtk.Button(icon_name='edit-paste-symbolic', valign=Gtk.Align.CENTER,
                           tooltip_text='Paste Link')
        paste.add_css_class('flat')
        paste.connect('clicked', self.on_paste_clicked)
        self.url_row.add_suffix(paste)
        link_group.add(self.url_row)

        # --- Options --------------------------------------------------------
        options = Adw.PreferencesGroup(title='Options')
        page.add(options)

        self.format_row = Adw.ComboRow(title='Format', model=Gtk.StringList.new(FORMATS))
        self.format_row.set_selected(1 if self.config.get('audio_only') else 0)
        self.format_row.connect('notify::selected', self.on_format_changed)
        options.add(self.format_row)

        self.quality_row = Adw.ComboRow(title='Quality',
                                        model=Gtk.StringList.new(QUALITY_LABELS))
        quality = self.config.get('quality', 'best')
        self.quality_row.set_selected(QUALITY_KEYS.index(quality)
                                      if quality in QUALITY_KEYS else 0)
        options.add(self.quality_row)

        self.folder_row = Adw.ActionRow(title='Save to', subtitle=self.folder)
        self.folder_row.set_subtitle_selectable(False)
        folder_button = Gtk.Button(icon_name='folder-open-symbolic', valign=Gtk.Align.CENTER,
                                   tooltip_text='Choose Folder')
        folder_button.add_css_class('flat')
        folder_button.connect('clicked', self.on_choose_folder)
        self.folder_row.add_suffix(folder_button)
        self.folder_row.set_activatable_widget(folder_button)
        options.add(self.folder_row)

        self.cookies_row = Adw.ExpanderRow(
            title='Use my browser login',
            subtitle='For videos that require signing in',
            show_enable_switch=True)
        self.cookies_row.set_enable_expansion(bool(self.config.get('use_cookies')))
        self.browser_row = Adw.ComboRow(
            title='Browser',
            model=Gtk.StringList.new([label for label, _ in BROWSERS]))
        names = [name for _, name in BROWSERS]
        browser = self.config.get('browser', 'firefox')
        self.browser_row.set_selected(names.index(browser) if browser in names else 0)
        self.cookies_row.add_row(self.browser_row)
        options.add(self.cookies_row)

        # --- Progress -------------------------------------------------------
        self.progress_group = Adw.PreferencesGroup(visible=False)
        page.add(self.progress_group)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.status_label = Gtk.Label(xalign=0, wrap=True,
                                      wrap_mode=Pango.WrapMode.WORD_CHAR)
        self.status_label.add_css_class('heading')
        self.progress = Gtk.ProgressBar()
        self.detail_label = Gtk.Label(xalign=0)
        self.detail_label.add_css_class('caption')
        self.detail_label.add_css_class('dim-label')
        self.detail_label.add_css_class('numeric')
        box.append(self.status_label)
        box.append(self.progress)
        box.append(self.detail_label)
        self.progress_group.add(box)

        # --- Button ---------------------------------------------------------
        button_group = Adw.PreferencesGroup()
        page.add(button_group)
        self.button = Gtk.Button(label='Download', halign=Gtk.Align.CENTER)
        self.button.add_css_class('pill')
        self.button.add_css_class('suggested-action')
        self.button.set_size_request(200, -1)
        self.button.connect('clicked', self.on_download_clicked)
        button_group.add(self.button)

        # --- Last download (kept in memory only, replaced by the next one) --
        self.last_group = Adw.PreferencesGroup(visible=False)
        page.add(self.last_group)
        self.last_row = Adw.ActionRow(use_markup=False, title_lines=1, subtitle_lines=1)
        self.last_icon = Gtk.Image()
        self.last_row.add_prefix(self.last_icon)
        self.last_open = Gtk.Button(valign=Gtk.Align.CENTER)
        self.last_open.add_css_class('flat')
        self.last_open.connect('clicked', lambda *_: self.last_path and
                               self.open_file(self.last_path))
        clear = Gtk.Button(icon_name='window-close-symbolic', valign=Gtk.Align.CENTER,
                           tooltip_text='Clear')
        clear.add_css_class('flat')
        clear.connect('clicked', lambda *_: self.clear_last())
        self.last_row.add_suffix(self.last_open)
        self.last_row.add_suffix(clear)
        self.last_row.set_activatable_widget(self.last_open)
        self.last_group.add(self.last_row)
        self.last_path = None

        # Drop a link onto the window
        drop = Gtk.DropTarget.new(str, Gdk.DragAction.COPY)
        drop.connect('drop', lambda _t, value, _x, _y: self.url_row.set_text(value.strip())
                     or True)
        self.add_controller(drop)

        self.on_format_changed()
        self.connect('close-request', self.on_close)

    # --- Helpers ------------------------------------------------------------
    def toast(self, text, button_label=None, on_click=None, timeout=4):
        toast = Adw.Toast(title=GLib.markup_escape_text(text), timeout=timeout)
        if button_label:
            toast.set_button_label(button_label)
            toast.connect('button-clicked', lambda *_: on_click())
        self.toasts.add_toast(toast)

    def save_settings(self):
        self.config.update({
            'folder': self.folder,
            'audio_only': self.format_row.get_selected() == 1,
            'quality': QUALITY_KEYS[self.quality_row.get_selected()],
            'use_cookies': self.cookies_row.get_enable_expansion(),
            'browser': BROWSERS[self.browser_row.get_selected()][1],
        })
        save_config(self.config)

    def set_busy(self, busy):
        for widget in (self.url_row, self.format_row, self.quality_row,
                       self.folder_row, self.cookies_row):
            widget.set_sensitive(not busy)
        if busy:
            self.button.set_label('Cancel')
            self.button.remove_css_class('suggested-action')
            self.button.add_css_class('destructive-action')
            self.progress_group.set_visible(True)
            self.progress.set_fraction(0)
            self.detail_label.set_text('')
            self.start_pulse()
        else:
            self.button.set_label('Download')
            self.button.remove_css_class('destructive-action')
            self.button.add_css_class('suggested-action')
            self.button.set_sensitive(True)
            self.stop_pulse()
            self.on_url_changed(self.url_row)

    def start_pulse(self):
        if not self.pulse_id:
            self.pulse_id = GLib.timeout_add(120, self._pulse)

    def stop_pulse(self):
        if self.pulse_id:
            GLib.source_remove(self.pulse_id)
            self.pulse_id = 0

    def _pulse(self):
        self.progress.pulse()
        return True

    # --- Signal handlers ----------------------------------------------------
    def on_url_changed(self, row):
        platform = detect_platform(row.get_text())
        self.platform_label.set_visible(platform is not None)
        self.platform_label.set_text({'Other': 'Other site'}.get(platform, platform or ''))

    def on_format_changed(self, *_):
        self.quality_row.set_visible(self.format_row.get_selected() == 0)

    def on_paste_clicked(self, _button):
        clipboard = self.get_clipboard()

        def done(cb, result):
            try:
                text = cb.read_text_finish(result)
            except GLib.Error:
                text = None
            if text:
                self.url_row.set_text(text.strip())
                self.url_row.grab_focus()
                self.url_row.set_position(-1)
            else:
                self.toast('The clipboard has no text')

        clipboard.read_text_async(None, done)

    def on_choose_folder(self, _button):
        dialog = Gtk.FileDialog(title='Choose Download Folder')
        if os.path.isdir(self.folder):
            dialog.set_initial_folder(Gio.File.new_for_path(self.folder))

        def done(dlg, result):
            try:
                folder = dlg.select_folder_finish(result)
            except GLib.Error:
                return  # cancelled
            if folder and folder.get_path():
                self.folder = folder.get_path()
                self.folder_row.set_subtitle(self.folder)
                self.save_settings()

        dialog.select_folder(self, None, done)

    def on_download_clicked(self, _button):
        if self.download is not None:
            self.download.cancel()
            self.button.set_sensitive(False)
            self.status_label.set_text('Cancelling…')
            return

        url = extract_url(self.url_row.get_text())
        if not url or detect_platform(url) is None:
            self.toast('Paste a video link first' if not self.url_row.get_text().strip()
                       else 'That does not look like a video link')
            self.url_row.grab_focus()
            return
        self.save_settings()

        use_cookies = self.cookies_row.get_enable_expansion()
        self.download = Download(
            url, self.folder,
            audio_only=self.format_row.get_selected() == 1,
            quality=QUALITY_KEYS[self.quality_row.get_selected()],
            cookies_browser=BROWSERS[self.browser_row.get_selected()][1] if use_cookies else None,
            on_progress=lambda f, t: GLib.idle_add(self.update_progress, f, t),
            on_status=lambda t: GLib.idle_add(self.status_label.set_text, t),
        )
        self.set_busy(True)
        self.status_label.set_text('Preparing…')
        threading.Thread(target=self.worker, args=(self.download, use_cookies),
                         daemon=True).start()

    def worker(self, download, used_cookies):
        try:
            path = download.run()
        except DownloadCancelled:
            GLib.idle_add(self.finished, None, 'Download cancelled')
        except Exception as e:  # noqa: BLE001 — shown to the user
            message = friendly_error(e, download.platform, used_cookies)
            GLib.idle_add(self.finished, None, message)
        else:
            GLib.idle_add(self.finished, path, None)

    def update_progress(self, fraction, text):
        if fraction is None:
            self.start_pulse()
        else:
            self.stop_pulse()
            self.progress.set_fraction(min(max(fraction, 0), 1))
        self.detail_label.set_text(text)

    def finished(self, path, error):
        download = self.download
        self.download = None
        self.set_busy(False)
        if error:
            self.progress_group.set_visible(error != 'Download cancelled')
            self.status_label.set_text(error)
            self.detail_label.set_text('')
            self.progress.set_fraction(0)
            if error == 'Download cancelled':
                self.toast(error)
            return

        self.progress_group.set_visible(False)
        self.url_row.set_text('')
        images = download.image_count if download else 0
        if images:
            self.toast(f'Saved {images} image{"s" if images != 1 else ""}')
        else:
            self.toast('Download complete')
        if path and download:
            self.show_last(path, download)

    def show_last(self, path, download):
        """Show the download that just finished. Only this one, only in memory:
        nothing about it is written to disk and it is gone when the app closes."""
        kind = download.kind or 'video'
        title = download.title or os.path.basename(path)
        self.last_path = path
        self.last_row.set_title(title)
        self.last_row.set_subtitle(download.details)
        self.last_row.set_tooltip_text(title)
        self.last_icon.set_from_icon_name({'audio': 'audio-x-generic-symbolic',
                                           'images': 'image-x-generic-symbolic'}
                                          .get(kind, 'video-x-generic-symbolic'))
        if kind == 'images':
            self.last_open.set_icon_name('folder-open-symbolic')
            self.last_open.set_tooltip_text('Open Folder')
        else:
            self.last_open.set_icon_name('media-playback-start-symbolic')
            self.last_open.set_tooltip_text('Open')
        self.last_group.set_visible(True)

    def clear_last(self):
        self.last_path = None
        self.last_group.set_visible(False)

    def open_file(self, path):
        Gtk.FileLauncher(file=Gio.File.new_for_path(path)).launch(self, None, None, None)

    def on_close(self, _window):
        if self.download is not None:
            self.download.cancel()
        self.save_settings()
        return False


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.updating = False
        self.initial_url = None
        for name, callback in (('about', self.on_about), ('quit', lambda *_: self.quit()),
                               ('update-engine', self.on_update_engine)):
            action = Gio.SimpleAction.new(name, None)
            action.connect('activate', callback)
            self.add_action(action)
        self.set_accels_for_action('app.quit', ['<Control>q'])

    def do_startup(self):
        Adw.Application.do_startup(self)
        # Find the app icon when running from the source folder.
        icons = os.path.join(HERE, 'data', 'icons')
        if os.path.isdir(icons):
            Gtk.IconTheme.get_for_display(Gdk.Display.get_default()).add_search_path(icons)
        Gtk.Window.set_default_icon_name(APP_ID)

    def do_activate(self):
        window = self.get_active_window() or MainWindow(self)
        if self.initial_url:
            window.url_row.set_text(self.initial_url)
            self.initial_url = None
        window.present()

    def on_about(self, *_):
        about = Adw.AboutDialog(
            application_name=APP_NAME,
            application_icon=APP_ID,
            developer_name='dnlgalleguillos',
            version=VERSION,
            comments='Download video and audio from YouTube, TikTok and Rednote.\n'
                     f'Engine: yt-dlp {engine_version()}',
            website='https://github.com/dnlgalleguillos/youtube-downloader',
            issue_url='https://github.com/dnlgalleguillos/youtube-downloader/issues',
            license_type=Gtk.License.GPL_3_0,
        )
        about.present(self.get_active_window())

    def on_update_engine(self, *_):
        window = self.get_active_window()
        if sys.prefix == sys.base_prefix:
            window.toast('Only available when installed with install.sh')
            return
        if self.updating:
            return
        self.updating = True
        window.toast('Updating yt-dlp…')

        def work():
            result = subprocess.run(
                [sys.executable, '-m', 'pip', 'install', '--quiet', '--upgrade',
                 'yt-dlp[default,curl-cffi]'],
                capture_output=True, text=True)
            GLib.idle_add(done, result.returncode == 0)

        def done(ok):
            self.updating = False
            window.toast('yt-dlp updated. Restart the app to use the new version.'
                         if ok else 'Could not update yt-dlp. Check your connection.',
                         timeout=6)

        threading.Thread(target=work, daemon=True).start()


def main():
    if shutil.which('ffmpeg') is None:
        print('Warning: ffmpeg is missing (sudo apt install ffmpeg)', file=sys.stderr)
    app = App()
    # Optional: gui.py <URL> opens the app with that link filled in.
    app.initial_url = next((a for a in sys.argv[1:] if detect_platform(a)), None)
    return app.run(sys.argv[:1])


if __name__ == '__main__':
    sys.exit(main())
