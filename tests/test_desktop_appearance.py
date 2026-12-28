"""Light and dark preference checks on a private session bus."""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
FIXTURE = Path(__file__).resolve().parent / "fixtures/fake_portal.py"
HAS_QT = importlib.util.find_spec("PySide6") is not None
PRIVATE = "SKILL_MANAGER_PRIVATE_BUS"
# No service directories: the default session configuration would start the host's real portal.
BUS = """<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig><type>session</type><listen>unix:dir={}</listen><policy context="default">
<allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy></busconfig>"""
if HAS_QT:
    from PySide6.QtCore import QCoreApplication, QObject, Qt, QTimer, Signal
    from PySide6.QtDBus import QDBusConnection
    from PySide6.QtTest import QTest
    from omarchy_skills.desktop_appearance import Appearance

    class Hints(QObject):
        colorSchemeChanged = Signal()

        def __init__(self, scheme):
            super().__init__()
            self.scheme = scheme

        def colorScheme(self):
            return self.scheme

        def change(self, scheme):
            self.scheme = scheme
            self.colorSchemeChanged.emit()


def wait(predicate, timeout=5):
    end = time.monotonic() + timeout
    while not predicate() and time.monotonic() < end:
        QTest.qWait(10)
    return predicate()


@unittest.skipUnless(HAS_QT, "Install the optional GUI dependencies")
class ToolkitTests(unittest.TestCase):
    def setUp(self):
        self.app = QCoreApplication.instance() or QCoreApplication([])
        self.bus = QDBusConnection("absent")

    def test_unknown_starts_dark_and_keeps_the_last_valid_value(self):
        hints = Hints(Qt.ColorScheme.Unknown)
        appearance = Appearance(hints, bus=self.bus)
        self.assertFalse(appearance.light)
        hints.change(Qt.ColorScheme.Light)
        self.assertTrue(appearance.light)
        hints.change(Qt.ColorScheme.Unknown)
        self.assertTrue(appearance.light)
        hints.change(Qt.ColorScheme.Dark)
        self.assertFalse(appearance.light)

    def test_settings_read_runs_after_queued_host_registration(self):
        from unittest.mock import Mock

        calls = []
        bus = Mock()
        bus.isConnected.return_value = True

        class RecordingAppearance(Appearance):
            def _read(self, method, fallback=None):
                calls.append(method)

        QTimer.singleShot(0, lambda: calls.append("Register"))
        appearance = RecordingAppearance(Hints(Qt.ColorScheme.Light), bus=bus)
        self.assertTrue(appearance.light)
        self.assertTrue(wait(lambda: len(calls) == 2))
        self.assertEqual(calls, ["Register", "ReadOne"])


@unittest.skipUnless(HAS_QT and os.environ.get(PRIVATE), "runs inside PrivateBusTests")
class PortalTests(unittest.TestCase):
    def setUp(self):
        self.app = QCoreApplication.instance() or QCoreApplication([])

    def portal(self, value, *options):
        process = subprocess.Popen([sys.executable, str(FIXTURE), *options], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

        def stop():
            process.communicate(timeout=5)
        self.addCleanup(stop)
        self.change(process, value)
        self.assertEqual(process.stdout.readline().strip(), "ready")
        return process

    def change(self, process, value):
        process.stdin.write(value + "\n")
        process.stdin.flush()

    def test_portal_wins_over_a_contradicting_toolkit_and_follows_changes(self):
        for options in ((), ("--legacy",)):
            with self.subTest(options=options):
                portal = self.portal("uint32 2", *options)
                hints = Hints(Qt.ColorScheme.Dark)
                appearance = Appearance(hints)
                self.assertTrue(wait(lambda: appearance.light))
                self.change(portal, "uint32 1")
                self.assertTrue(wait(lambda: not appearance.light))
                hints.change(Qt.ColorScheme.Light)
                self.assertFalse(appearance.light)
                for garbage in ("'light'", "uint32 7", "true", "@as []"):
                    self.change(portal, garbage)
                QTest.qWait(150)
                self.assertFalse(appearance.light)
                # No preference hands the decision to the toolkit.
                self.change(portal, "uint32 0")
                self.assertTrue(wait(lambda: appearance.light))
                self.doCleanups()

    def test_absent_portal_uses_the_toolkit(self):
        appearance = Appearance(Hints(Qt.ColorScheme.Light))
        QTest.qWait(150)
        self.assertTrue(appearance.light)


@unittest.skipUnless(HAS_QT and not os.environ.get(PRIVATE) and shutil.which("dbus-run-session")
                     and importlib.util.find_spec("gi"), "needs PySide6, dbus-run-session and PyGObject")
class PrivateBusTests(unittest.TestCase):
    def test_portal_behavior_on_a_private_bus(self):
        with tempfile.TemporaryDirectory(prefix="skill-manager-bus-") as folder:
            config = Path(folder) / "session.conf"
            config.write_text(BUS.format(folder))
            result = self.run_private(config)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Ran 2 tests", result.stderr)
        self.assertNotIn("skipped", result.stderr)

    def run_private(self, config):
        return subprocess.run(["dbus-run-session", f"--config-file={config}", "--", sys.executable, "-m", "unittest", "test_desktop_appearance.PortalTests"],
                              cwd=Path(__file__).parent, env={**os.environ, PRIVATE: "1", "PYTHONPATH": str(Path(__file__).parent.parent)},
                              capture_output=True, text=True, timeout=60)


if __name__ == "__main__":
    unittest.main()
