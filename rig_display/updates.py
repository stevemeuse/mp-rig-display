# Vendored from mp-common 0.5.0 (sha256 55f57997fa0f77e9): edit it there, then run `make sync-common`.
"""Tell the user when a newer release of the app is on GitHub, and offer the download.

Every MP program checks its own repo's latest release (GitHub's
``/repos/OWNER/REPO/releases/latest``, which leaves out drafts and pre-releases) at most
once a day, a few seconds after start-up and then daily while it stays open. Nothing is
sent but that anonymous request. If the release is newer than the running version and
the user hasn't skipped it, a window shows its notes with three buttons:

- **Download** opens, in the web browser, the file for this install: the ``.deb`` or
  ``.rpm`` for a packaged Linux install, the Windows zip, or the Apple Silicon ``.dmg``.
  Run from source (or from ``make install`` into /usr/local), it opens the release page.
- **Skip this version**: no more reminders until a newer one.
- **Later**: ask again tomorrow.

Help ▸ Check for updates… always checks, and says so when the app is up to date or the
check failed. An automatic check that fails stays silent.

The app's Settings dataclass carries the three fields this reads and writes:

    check_updates: bool = True     # look for a newer release on GitHub once a day
    # --- session state
    skipped_version: str = ""      # a release the user chose to skip ("" = none)
    last_update_check: int = 0     # when the last automatic check ran (Unix time)

and the main window owns one ``Updates``; ``main()`` starts the automatic checks (not
the window's ``start()``, which runs again on every reconnect, and which tests call):

    self.updates = Updates(self, lambda: self.settings, APP_NAME, __version__, __url__)
    w.updates.start()                                      # in main(), after w.start()
    help_.addAction("Check for &updates…", self.updates.check_now)

``settings`` is a function because Setup replaces the window's Settings object.
"""

from __future__ import annotations

import json
import platform
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PyQt6.QtCore import QObject, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PyQt6.QtWidgets import (QDialog, QDialogButtonBox, QLabel, QMessageBox, QPushButton,
                             QTextBrowser, QVBoxLayout, QWidget)

DAY = 24 * 3600
FIRST_CHECK_MS = 5000            # after start-up, so the check never slows the window appearing
TIMEOUT_MS = 15000


@dataclass
class Release:
    version: str                 # "1.2.3", from the tag "v1.2.3"
    notes: str                   # the release notes (Markdown)
    page: str                    # the release's web page
    assets: dict[str, str]       # file name -> download URL


def parse_version(text: str) -> tuple[int, ...] | None:
    """``"v1.12.1"`` -> ``(1, 12, 1)``; None for anything that isn't dotted numbers."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+)*)", text.strip())
    return tuple(int(p) for p in m.group(1).split(".")) if m else None


def is_newer(candidate: str, current: str) -> bool:
    a, b = parse_version(candidate), parse_version(current)
    if a is None or b is None:
        return False
    width = max(len(a), len(b))
    return a + (0,) * (width - len(a)) > b + (0,) * (width - len(b))


def api_url(repo_url: str) -> str:
    """``https://github.com/OWNER/REPO`` -> the API URL of that repo's latest release."""
    m = re.match(r"https?://github\.com/([^/]+)/([^/#?]+?)(?:\.git)?/?$", repo_url)
    if not m:
        raise ValueError(f"not a GitHub repo URL: {repo_url}")
    return f"https://api.github.com/repos/{m.group(1)}/{m.group(2)}/releases/latest"


def parse_release(data: bytes) -> Release | None:
    """The API's JSON for one release; None if it isn't one."""
    try:
        doc = json.loads(data)
        tag = doc["tag_name"]
    except (ValueError, KeyError, TypeError):
        return None
    if parse_version(tag) is None:
        return None
    assets = {a["name"]: a["browser_download_url"] for a in doc.get("assets") or []
              if isinstance(a, dict) and "name" in a and "browser_download_url" in a}
    return Release(tag.lstrip("v"), doc.get("body") or "", doc.get("html_url") or "", assets)


def install_kind(module_file: str | None = None, frozen: bool | None = None,
                 system: str | None = None, machine: str | None = None,
                 app: str = "") -> str:
    """How this copy was installed: ``"windows"``, ``"macos"``, ``"deb"``, ``"rpm"`` or
    ``"source"`` (a checkout, ``make install`` into /usr/local, or an Intel Mac, which has
    no bundle). The arguments are for tests; by default they describe this process."""
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    system = sys.platform if system is None else system
    machine = platform.machine() if machine is None else machine
    if frozen and system == "win32":
        return "windows"
    if frozen and system == "darwin":
        return "macos" if machine.lower() in ("arm64", "aarch64") else "source"
    path = Path(module_file or __file__)
    if app and path.is_relative_to(f"/usr/share/{app}"):
        return "deb" if Path(f"/var/lib/dpkg/info/{app}.list").exists() else "rpm"
    return "source"


SUFFIXES = {"windows": "-windows.zip", "macos": "-macos-arm64.dmg", "deb": "_all.deb",
            "rpm": ".noarch.rpm"}


def download_url(release: Release, kind: str) -> str:
    """The file for this kind of install, or the release page when there is none."""
    suffix = SUFFIXES.get(kind)
    if suffix:
        for name, url in sorted(release.assets.items()):
            if name.endswith(suffix):
                return url
    return release.page


class UpdateDialog(QDialog):
    """Update available: the notes and Download / Skip this version / Later."""

    SKIP = 2

    def __init__(self, parent: QWidget | None, name: str, current: str, release: Release,
                 url: str):
        super().__init__(parent)
        self.setWindowTitle(f"{name} — Update available")
        self.resize(560, 440)
        self.url = url
        lay = QVBoxLayout(self)
        head = QLabel(f"<b>{name} {release.version}</b> is available. You have {current}.")
        head.setWordWrap(True)
        lay.addWidget(head)
        notes = QTextBrowser()
        notes.setOpenExternalLinks(True)
        notes.setMarkdown(release.notes or "No release notes.")
        lay.addWidget(notes)
        if release.page:
            page = QLabel(f'<a href="{release.page}">Release page on GitHub</a>')
            page.setOpenExternalLinks(True)
            lay.addWidget(page)
        box = QDialogButtonBox()
        self.download_button = box.addButton("&Download", QDialogButtonBox.ButtonRole.AcceptRole)
        self.skip_button = QPushButton("&Skip this version")
        box.addButton(self.skip_button, QDialogButtonBox.ButtonRole.DestructiveRole)
        self.later_button = box.addButton("&Later", QDialogButtonBox.ButtonRole.RejectRole)
        self.download_button.setDefault(True)
        self.download_button.clicked.connect(self._download)
        self.skip_button.clicked.connect(lambda: self.done(self.SKIP))
        self.later_button.clicked.connect(self.reject)
        lay.addWidget(box)

    def _download(self) -> None:
        QDesktopServices.openUrl(QUrl(self.url))
        self.accept()


class Updates(QObject):
    """Checks one app's GitHub releases for the main window ``parent``."""

    found = pyqtSignal(object)        # a Release, whether or not it is newer
    failed = pyqtSignal(str)          # why the check didn't work

    def __init__(self, parent: QWidget, settings: Callable[[], object], name: str,
                 version: str, url: str):
        super().__init__(parent)
        self.window = parent
        self.settings = settings
        self.name = name
        self.version = version
        self.api = api_url(url)
        self.app = url.rstrip("/").rsplit("/", 1)[-1]
        self.kind = install_kind(app=self.app)
        self.net = QNetworkAccessManager(self)
        self.reply: QNetworkReply | None = None
        self.manual = False
        self.dialog: UpdateDialog | None = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._automatic)

    # ---- automatic -------------------------------------------------------------------

    def start(self) -> None:
        """The automatic checks: a few seconds from now, then once an hour see whether a
        day has passed (so a program left running for weeks still hears of updates).
        A second call does nothing."""
        if self.timer.isActive():
            return
        QTimer.singleShot(FIRST_CHECK_MS, self._automatic)
        self.timer.start(3600 * 1000)

    def due(self, now: float | None = None) -> bool:
        s = self.settings()
        now = time.time() if now is None else now
        last = getattr(s, "last_update_check", 0)
        return bool(getattr(s, "check_updates", True)) and not 0 <= now - last < DAY

    def _automatic(self) -> None:
        if self.reply is None and self.dialog is None and self.due():
            self._remember("last_update_check", int(time.time()))
            self.check(manual=False)

    # ---- the check -------------------------------------------------------------------

    def check_now(self) -> None:
        """Help ▸ Check for updates…: always answers, even 'up to date'."""
        self.check(manual=True)

    def check(self, manual: bool) -> None:
        self.manual = self.manual or manual
        if self.reply is not None:
            return                                 # one already on its way
        req = QNetworkRequest(QUrl(self.api))
        req.setRawHeader(b"Accept", b"application/vnd.github+json")
        req.setRawHeader(b"User-Agent", f"{self.app}/{self.version}".encode())
        req.setTransferTimeout(TIMEOUT_MS)
        self.reply = self.net.get(req)
        self.reply.finished.connect(self._finished)

    def _finished(self) -> None:
        reply, self.reply = self.reply, None
        if reply is None:
            return
        reply.deleteLater()
        if reply.error() != QNetworkReply.NetworkError.NoError:
            status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            why = ("there are no releases yet" if status == 404 else
                   "GitHub is limiting requests from this address; try again in an hour"
                   if status in (403, 429) else reply.errorString())
            self.handle(None, why)
            return
        release = parse_release(bytes(reply.readAll()))
        self.handle(release, "" if release else "GitHub's answer wasn't a release")

    def handle(self, release: Release | None, error: str = "") -> None:
        """What the user sees once the answer is in (separate from the network for tests)."""
        manual, self.manual = self.manual, False
        if release is None:
            self.failed.emit(error)
            if manual:
                QMessageBox.warning(self.window, "Check for updates",
                                    f"Couldn't check for updates: {error}.")
            return
        self.found.emit(release)
        newer = is_newer(release.version, self.version)
        skipped = getattr(self.settings(), "skipped_version", "") == release.version
        if not newer or (skipped and not manual):
            if manual:
                QMessageBox.information(self.window, "Check for updates",
                                        f"{self.name} {self.version} is the latest version.")
            return
        self.offer(release)

    def offer(self, release: Release) -> UpdateDialog:
        """Show the window without blocking: the app goes on talking to its hardware."""
        if self.dialog is not None:
            self.dialog.close()
        dlg = self.dialog = UpdateDialog(self.window, self.name, self.version, release,
                                         download_url(release, self.kind))
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dlg.finished.connect(lambda result: self._closed(dlg, release, result))
        dlg.show()
        dlg.raise_()
        return dlg

    def _closed(self, dlg: UpdateDialog, release: Release, result: int) -> None:
        if result == UpdateDialog.SKIP:
            self._remember("skipped_version", release.version)
        if self.dialog is dlg:
            self.dialog = None

    def _remember(self, key: str, value) -> None:
        """Set one setting, in memory and on disk, leaving the others as they are on disk."""
        s = self.settings()
        setattr(s, key, value)
        q = type(s).qsettings()
        q.setValue(key, value)
        q.sync()
