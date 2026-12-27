"""Application menu entry checks. Every path is inside a temporary XDG root."""
from __future__ import annotations

import configparser
import errno
import importlib.util
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, call, patch

from omarchy_skills import desktop, desktop_entry as entry

ROOT = Path(__file__).resolve().parent.parent
HAS_QT = importlib.util.find_spec("PySide6") is not None


def parse(text):
    parser = configparser.RawConfigParser(strict=True)
    parser.optionxform = str
    parser.read_string(text)
    return dict(parser["Desktop Entry"])


class EntryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="skill-manager-entry-")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.system = self.home / "system"
        self.environ = {"XDG_DATA_HOME": str(self.home / "data"), "XDG_CONFIG_HOME": str(self.home / "config"),
                        "XDG_DATA_DIRS": str(self.system)}
        self.path = self.home / "data/applications" / entry.FILENAME

    def register(self, **options):
        return entry.register(environ=self.environ, home=self.home, **options)

    def test_launcher_id_is_available_to_theme_plugins_during_qt_construction(self):
        self.assertEqual(self.register().status, "created")
        application = Mock()
        with patch.dict(os.environ, self.environ):
            desktop._create_application(application)
        self.assertEqual(application.mock_calls, [
            call.setDesktopFileName(entry.APP_ID),
            call([sys.argv[0]]),
        ])

    @unittest.skipUnless(sys.platform == "linux", "Linux host portal")
    def test_qt_registration_waits_for_a_launcher_without_changing_the_environment(self):
        key = "QT_NO_XDG_DESKTOP_PORTAL"

        construct = Mock(side_effect=lambda argv: os.environ.get(key))

        with patch.dict(os.environ, self.environ):
            os.environ.pop(key, None)
            self.assertEqual(desktop._create_application(construct), "1")
            self.assertNotIn(key, os.environ)
            self.assertFalse(self.path.exists())
            os.environ[key] = "0"
            self.assertEqual(desktop._create_application(construct), "0")
            self.assertEqual(os.environ.pop(key), "0")
            self.assertEqual(self.register().status, "created")
            self.assertIsNone(desktop._create_application(construct))
            system = self.system / "applications" / entry.FILENAME
            system.parent.mkdir(parents=True)
            self.path.rename(system)
            self.assertIsNone(desktop._create_application(construct))

    def test_generated_identity_matches_the_packaged_entry(self):
        packaged = parse((ROOT / "packaging" / entry.FILENAME).read_text())
        self.assertEqual(dict(entry.IDENTITY), packaged)
        result = self.register()
        self.assertEqual((result.status, result.path), ("created", str(self.path)))
        generated = parse(self.path.read_text())
        for key in packaged.keys() - {"Exec", "Icon"}:
            self.assertEqual(generated[key], packaged[key], key)
        self.assertTrue(Path(generated["Icon"]).is_file())
        self.assertIn(f'"{sys.executable}"', generated["Exec"])
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o644)
        self.assertEqual([item.name for item in self.path.parent.iterdir()], [entry.FILENAME])

    def test_existing_user_and_system_entries_are_left_alone(self):
        system = self.system / "applications" / entry.FILENAME
        system.parent.mkdir(parents=True)
        system.write_text("packaged")
        self.assertEqual((self.register().status, self.path.exists()), ("present", False))
        system.unlink()
        self.path.parent.mkdir(parents=True)
        self.path.write_text("edited by the user")
        self.assertEqual(self.register(force=True).status, "present")
        self.assertEqual(self.path.read_text(), "edited by the user")
        self.path.unlink()
        self.path.symlink_to(self.home / "missing-dotfile")
        self.assertEqual(self.register(force=True).status, "present")
        self.assertTrue(self.path.is_symlink())
        self.assertFalse((self.home / "missing-dotfile").exists())

    def test_deleted_entry_stays_deleted_until_requested(self):
        self.register()
        self.path.unlink()
        self.assertEqual((self.register().status, self.path.exists()), ("removed", False))
        self.assertEqual((self.register(force=True).status, self.path.exists()), ("created", True))

    def test_requested_entry_keeps_an_existing_record_and_its_target(self):
        marker = self.home / "config" / entry.APP_ID / "menu-entry"
        marker.parent.mkdir(parents=True)
        notes = self.home / "notes"
        notes.write_text("mine")
        marker.symlink_to(notes)
        self.assertEqual(self.register(force=True).status, "created")
        self.assertEqual((marker.is_symlink(), notes.read_text()), (True, "mine"))
        self.path.unlink()
        marker.unlink()
        marker.symlink_to(self.home / "absent")
        self.assertEqual(self.register(force=True).status, "created")
        self.assertFalse((self.home / "absent").exists())

    def test_racing_starts_publish_one_complete_entry(self):
        barrier, results = threading.Barrier(8), []

        def run():
            barrier.wait()
            results.append(self.register(force=True).status)

        threads = [threading.Thread(target=run) for _ in range(8)]
        [thread.start() for thread in threads]
        [thread.join(10) for thread in threads]
        self.assertEqual(sorted(results), ["created"] + ["present"] * 7)
        self.assertEqual([item.name for item in self.path.parent.iterdir()], [entry.FILENAME])

    def test_entry_that_appears_before_publication_wins(self):
        link = os.link

        def raced(source, target):
            Path(target).write_text("another writer")
            return link(source, target)

        with patch.object(entry.os, "link", raced):
            self.assertEqual(self.register().status, "present")
        self.assertEqual(self.path.read_text(), "another writer")
        self.assertEqual([item.name for item in self.path.parent.iterdir()], [entry.FILENAME])

    @unittest.skipIf(os.geteuid() == 0, "root ignores directory permissions")
    def test_unwritable_directory_reports_a_cause_and_leaves_nothing(self):
        self.path.parent.mkdir(parents=True)
        self.path.parent.chmod(0o500)
        self.addCleanup(self.path.parent.chmod, 0o700)
        result = self.register()
        self.assertEqual(result.status, "failed")
        self.assertIn(str(self.path), result.message)
        self.assertIn(os.strerror(errno.EACCES), result.message)
        self.assertEqual(list(self.path.parent.iterdir()), [])

    def test_file_in_place_of_a_directory_fails_without_replacing_it(self):
        (self.home / "data").write_text("not a directory")
        self.assertEqual(self.register().status, "failed")
        self.assertEqual((self.home / "data").read_text(), "not a directory")

    def test_unsaved_marker_is_reported(self):
        (self.home / "config").write_text("not a directory")
        result = self.register()
        self.assertEqual(result.status, "created")
        self.assertIn("record could not be saved", result.message)

    def test_relative_xdg_values_are_ignored(self):
        user, system = entry.application_dirs({"XDG_DATA_HOME": "data", "XDG_DATA_DIRS": "relative:/absolute"}, self.home)
        self.assertEqual((user, system), (self.home / ".local/share/applications", [Path("/absolute/applications")]))
        user, system = entry.application_dirs({}, self.home)
        self.assertEqual(system, [Path("/usr/local/share/applications"), Path("/usr/share/applications")])

    def test_unrepresentable_paths_are_refused(self):
        icon = Path("/icon.svg")
        for command in (["/a=b/python"], ["/a%b/python"], ["/bin/python", "/a\nb"], ["/bin/python", "/a\udcffb"]):
            with self.subTest(command=command), self.assertRaises(entry.EntryError):
                entry.render(command, icon)

    def test_installed_and_virtual_environment_launchers(self):
        scripts = self.home / "venv/bin"
        scripts.mkdir(parents=True)
        launcher = scripts / entry.APP_ID
        launcher.write_text("#!/bin/sh\n")
        launcher.chmod(0o755)
        module = self.home / "venv/lib/omarchy_skills/desktop_entry.py"
        with patch.object(entry, "__file__", str(module)):
            self.assertEqual(entry.launch_command(str(launcher)), [str(launcher)])
            with patch.object(entry.sysconfig, "get_path", return_value=str(scripts)):
                self.assertEqual(entry.launch_command("-c"), [str(launcher)])
            with patch.object(entry.sysconfig, "get_path", return_value=str(self.home)):
                result = self.register(argv0="python")
        self.assertEqual(result.status, "failed")
        self.assertIn("launcher", result.message)

    @unittest.skipUnless(shutil.which("desktop-file-validate"), "desktop-file-utils is not installed")
    def test_entry_is_valid(self):
        self.register()
        checked = subprocess.run(["desktop-file-validate", str(self.path)], capture_output=True, text=True, timeout=10)
        self.assertEqual((checked.returncode, checked.stdout), (0, ""))

    @unittest.skipUnless(shutil.which("gio"), "gio is not installed")
    def test_menu_launch_keeps_special_characters_in_paths(self):
        folder = self.home / 'my "app" $HOME `x` 100% \\ ü'
        folder.mkdir()
        script, seen = folder / entry.APP_ID, folder / "seen"
        script.write_text("import sys; from pathlib import Path; Path(sys.argv[0]).with_name('seen').write_text('|'.join(sys.argv[1:]))")
        launch = self.home / "special.desktop"
        launch.write_text(entry.render([sys.executable, str(script)], folder / "icon.svg"))
        subprocess.run(["gio", "launch", str(launch)], check=True, capture_output=True, timeout=10)
        end = time.monotonic() + 10
        while not (seen.exists()) and time.monotonic() < end:
            time.sleep(0.02)
        self.assertTrue(seen.exists())
        self.assertEqual(seen.read_text(), "")

    @unittest.skipUnless(HAS_QT and shutil.which("gio") and Path("/proc/self/environ").exists(), "needs PySide6, gio and procfs")
    def test_menu_launch_starts_this_installation(self):
        self.register()
        launch = self.home / "launch.desktop"
        self.path.rename(launch)
        shutil.rmtree(self.home / "config")
        runtime = self.home / "run"
        runtime.mkdir(mode=0o700)
        environment = {**os.environ, **self.environ, "HOME": str(self.home), "XDG_CACHE_HOME": str(self.home / "cache"),
                       "XDG_RUNTIME_DIR": str(runtime), "DBUS_SESSION_BUS_ADDRESS": f"unix:path={runtime}/none",
                       "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software"}
        for name in ("WAYLAND_DISPLAY", "DISPLAY"):
            environment.pop(name, None)
        mark = f"XDG_DATA_HOME={self.home / 'data'}".encode()

        def processes():
            found = []
            for folder in Path("/proc").glob("[0-9]*"):
                try:
                    if mark in (folder / "environ").read_bytes().split(b"\0"):
                        found.append(int(folder.name))
                except OSError:
                    continue
            return found

        def wait(predicate):
            end = time.monotonic() + 20
            while not predicate() and time.monotonic() < end:
                time.sleep(0.05)
            return predicate()

        try:
            subprocess.run(["gio", "launch", str(launch)], env=environment, check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
            # A new entry appears only after the started window received an inventory.
            self.assertTrue(wait(self.path.exists), "The menu entry did not start a working app")
            self.assertEqual(self.path.read_text(), launch.read_text())
        finally:
            for process in processes():
                try:
                    os.kill(process, signal.SIGTERM)
                except ProcessLookupError:
                    pass
            self.assertTrue(wait(lambda: not processes()), "The launched app is still running")


if __name__ == "__main__":
    unittest.main()
