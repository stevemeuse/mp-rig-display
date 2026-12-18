# Vendored from mp-common 0.3.5 (sha256 852e83d49ded728b): edit it there, then run `make sync-common`.
"""The Help menu's two windows, the same in every MP program: the user guide (a
Markdown file shipped with the app, Help ▸ User guide, F1) and the About box."""

from __future__ import annotations

from html import escape
from pathlib import Path

from PyQt6.QtWidgets import QDialog, QMessageBox, QTextBrowser, QVBoxLayout, QWidget


def show_user_guide(parent: QWidget, path: Path, title: str) -> QDialog:
    """Show ``path`` (Markdown) in a window titled ``title``. A second F1 brings the
    window already open to the front rather than opening another."""
    dlg = getattr(parent, "_mp_user_guide", None)
    if dlg is not None and dlg.isVisible():
        dlg.raise_()
        dlg.activateWindow()
        return dlg
    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    dlg.resize(760, 700)
    lay = QVBoxLayout(dlg)
    tb = QTextBrowser()
    tb.setOpenExternalLinks(True)
    try:
        tb.setMarkdown(Path(path).read_text(encoding="utf-8"))
    except OSError:
        tb.setPlainText(f"The user guide was not found at {path}")
    lay.addWidget(tb)
    parent._mp_user_guide = dlg
    dlg.show()
    return dlg


def about_html(name: str, version: str, description: str, author: str, url: str,
               extra: list[str] | None = None, credits: list[str] | None = None) -> str:
    """The About text, laid out as MP-STYLE.md says. ``extra``: paragraphs (HTML) before
    the licence, such as the Hamlib version; ``credits``: lines after it (data sources)."""
    lines = ["License: GNU GPL v3 or later.", *(credits or [])]
    return (f"<h3>{escape(name)} {escape(version)}</h3>"
            "<p><i>MP stands for Meat Proxy.</i></p>"
            f"<p>{description}</p>"
            f"<p>By {escape(author)}</p>"
            f'<p><a href="{url}">{url}</a><br>'
            f'Report problems: <a href="{url}/issues">GitHub issues</a></p>'
            + "".join(f"<p>{p}</p>" for p in extra or [])
            + f"<p>{'<br>'.join(lines)}</p>")


def show_about(parent: QWidget, name: str, version: str, description: str, author: str, url: str,
               extra: list[str] | None = None, credits: list[str] | None = None) -> None:
    QMessageBox.about(parent, f"About {name}",
                      about_html(name, version, description, author, url, extra, credits))
