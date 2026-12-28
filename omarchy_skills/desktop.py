"""Optional Qt desktop host. The application exposes no management commands."""
from __future__ import annotations

import os
from pathlib import Path
import sys

from . import desktop_entry


def qml_directory() -> Path:
    return Path(__file__).resolve().parent / "qml"


def _create_application(application):
    # Theme plugins can read portal settings inside the Qt constructor.
    # Give Qt the launcher ID before those reads claim the D-Bus connection.
    application.setDesktopFileName(desktop_entry.APP_ID)
    argv = [sys.argv[0]]
    key = "QT_NO_XDG_DESKTOP_PORTAL"
    if sys.platform != "linux" or key in os.environ:
        return application(argv)

    # The host portal rejects IDs without a desktop file. A source checkout
    # creates its launcher only after the first successful scan.
    user, system = desktop_entry.application_dirs()
    if any(os.path.isfile(folder / desktop_entry.FILENAME) for folder in (user, *system)):
        return application(argv)

    os.environ[key] = "1"
    try:
        return application(argv)
    finally:
        del os.environ[key]


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description="Open the SyncAgentSkills desktop window")
    parser.add_argument("--demo", action="store_true", help="use isolated temporary sample skills")
    args = parser.parse_args()
    try:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QGuiApplication, QIcon
        from PySide6.QtQml import QQmlApplicationEngine
        from .desktop_appearance import Appearance
        from .desktop_menu import MenuEntry
        from .desktop_transport import DesktopBackend
    except ModuleNotFoundError as exc:
        if exc.name and exc.name.startswith("PySide6"):
            print("SyncAgentSkills requires the optional GUI dependency PySide6 (Arch: pyside6 and qt6-declarative).", file=sys.stderr)
            return 1
        raise
    app = _create_application(QGuiApplication)
    app.setApplicationName("sync-agent-skills")
    app.setApplicationDisplayName("SyncAgentSkills")
    app.setOrganizationName("Firstpick")
    app.setWindowIcon(QIcon(str(qml_directory() / "sync-agent-skills.svg")))
    backend = DesktopBackend(demo=args.demo)
    appearance = Appearance(app.styleHints())
    menu_entry = None if args.demo else MenuEntry(backend)
    engine = QQmlApplicationEngine()
    engine.setInitialProperties({"backend": backend, "demo": args.demo, "appearance": appearance, "menuEntry": menu_entry})
    engine.load(QUrl.fromLocalFile(str(qml_directory() / "Desktop.qml")))
    if not engine.rootObjects():
        backend.shutdown()
        return 1
    app.aboutToQuit.connect(backend.shutdown)
    return app.exec()
