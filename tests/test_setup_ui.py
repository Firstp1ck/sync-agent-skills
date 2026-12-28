"""First-run Setup behavior in the shared QML, offscreen in temporary homes."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import test_v2_desktop as v2
from omarchy_skills import catalog, environments, runtime_policy, setup_guide, storage
from omarchy_skills.common import Context, digest, json_node, snapshot
from omarchy_skills.environments import detect

if v2.HAS_QT:
    from PySide6.QtCore import QObject, Property, QByteArray, QTimer, QUrl, Qt, Signal, Slot
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent
    from PySide6.QtTest import QTest
    from omarchy_skills import desktop_transport as transport
    from omarchy_skills.desktop import qml_directory
    from omarchy_skills.desktop_menu import MenuEntry

    class Backend(v2.FixtureBackend):
        """Answers `list` with the inventory, or fails while `error` is set."""
        error = ""

        def finish_list(self):
            if self.error:
                self.is_busy = False
                self.busyChanged.emit()
                self.failed.emit(self.error)
            else:
                super().finish_list()

    class Menu(QObject):
        changed = Signal()

        def __init__(self, status, message):
            super().__init__()
            self.values, self.added = (status, message), 0

        @Property(str, notify=changed)
        def status(self):
            return self.values[0]

        @Property(str, notify=changed)
        def message(self):
            return self.values[1]

        @Property(str, notify=changed)
        def path(self):
            return "/fixture/applications/sync-agent-skills.desktop"

        @Slot()
        def add(self):
            self.added += 1
            self.values = ("created", "Added.")
            self.changed.emit()


@unittest.skipUnless(v2.HAS_QT, "Install the optional GUI dependencies")
class SetupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="skill-manager-setup-")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        (self.home / "run").mkdir(mode=0o700)
        self.bin = self.home / "bin"
        self.bin.mkdir()
        environment = patch.dict(os.environ, {"HOME": str(self.home), "XDG_CONFIG_HOME": str(self.home / ".config"),
            "XDG_DATA_HOME": str(self.home / ".local/share"), "XDG_CACHE_HOME": str(self.home / ".cache"),
            "XDG_DATA_DIRS": str(self.home / "system"), "XDG_RUNTIME_DIR": str(self.home / "run"),
            "PATH": str(self.bin), "QML_DISABLE_DISK_CACHE": "1"})
        environment.start()
        self.addCleanup(environment.stop)
        # The worker inherits this environment, so the developer's client overrides must not reach it.
        for key in {*runtime_policy.OVERRIDES, *environments._ENV_KEYS} - {"PATH"}:
            os.environ.pop(key, None)
        self.app = QGuiApplication.instance() or QGuiApplication([])
        self.app.setQuitOnLastWindowClosed(False)
        self.diagnostics, self.engines, self.workers, self.kept = [], [], [], []

    def tearDown(self):
        for engine in self.engines:
            for window in engine.rootObjects():
                window.setProperty("readyToClose", True)
                window.close()
            engine.deleteLater()
        for worker in self.workers:
            worker.shutdown()
            self.wait(lambda: worker._process.state() == transport.QProcess.ProcessState.NotRunning)
        self.app.processEvents()
        self.assertFalse(self.diagnostics, "\n".join(self.diagnostics))

    def wait(self, predicate, seconds=10):
        end = v2.time.monotonic() + seconds
        while not predicate() and v2.time.monotonic() < end:
            QTest.qWait(10)
        self.assertTrue(predicate(), "Timed out waiting for Setup")

    def inventory(self, version=None, setup=True, auto_open=True, **values):
        data = v2.inventory_fixture(self.home, version)
        if setup:
            data["setup"] = {"autoOpen": auto_open, "node": False, "clients": []}
        return {**data, **values}

    def client_inventory(self, version=2, *names, usable=(), broken=(), **values):
        for name in names:
            (self.bin / name).write_text("#!/bin/sh\nexit 1\n")
            (self.bin / name).chmod(0o755)
        data = self.inventory(version, **values)
        data["environments"] = detect(Context(self.home, self.home / ".config", self.home / ".local/share"), environ={"PATH": str(self.bin)}).as_dict()
        for row in data["library"][:1]:
            row.update(linked_targets=list(usable), link_issues={name: "Link is missing" for name in broken},
                       link_integrity="needs attention" if broken else "valid")
        data["setup"] = {**setup_guide.describe(data), "autoOpen": True}
        return data

    def escape(self):
        QTest.keyClick(self.window, Qt.Key.Key_Escape)
        QTest.qWait(40)

    def open(self, backend, *, demo=False, menu=None, settle=True):
        engine = QQmlApplicationEngine()
        engine.warnings.connect(lambda warnings: self.diagnostics.extend(item.toString() for item in warnings))
        self.engines.append(engine)
        self.kept += [backend, menu]
        engine.setInitialProperties({"backend": backend, "demo": demo, "menuEntry": menu})
        engine.load(QUrl.fromLocalFile(str(qml_directory() / "Desktop.qml")))
        self.assertTrue(engine.rootObjects(), self.diagnostics)
        self.window = engine.rootObjects()[0]
        self.content = self.window.findChild(QObject, "skillContent")
        if settle:
            self.settle(backend)
        return self.content

    def settle(self, backend):
        self.wait(lambda: not backend.busy and (self.content.property("loaded") or self.content.property("loadFailed")))
        QTest.qWait(40)

    def item(self, name, root=None):
        root = root or self.window.contentItem()
        if root.objectName() == name and root.isVisible():
            return root
        return next((found for child in root.childItems() if (found := self.item(name, child))), None)

    def text(self, name):
        item = self.item(name)
        self.assertIsNotNone(item, name)
        return item.property("text")

    def press(self, name):
        item = self.item(name)
        self.assertIsNotNone(item, name)
        self.assertTrue(item.property("enabled"), name)
        item.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key.Key_Space)
        QTest.qWait(30)

    def focused(self):
        item = self.window.activeFocusItem()
        return item.objectName() if item else ""

    def test_compatibility_view_filters_switches_clients_and_previews_without_writes(self):
        data = self.client_inventory(2, "pi", "codex")
        data["skills"] = [dict(data["skills"][0], path=str(self.home / f"skill-{i}/SKILL.md"), name=f"skill-{i}")
                          for i in range(35)]
        backend = Backend(data)
        content = self.open(backend)
        self.window.resize(760, 640)
        self.press("openCompatibility")
        seen = []
        for size in (32, 3):
            request = backend.requests[-1]
            self.assertEqual(request["action"], "compatibility")
            self.assertEqual(len(request["paths"]), size)
            rows = []
            for path in request["paths"]:
                special = len(seen) == 34
                seen.append(path)
                rows.append({"path": path, "status": "Configuration needed" if special else "Available",
                             "attention": special, "findings": [{"instruction": "config", "line": 24,
                             "evidence": "Missing file", "resolution": "Choose a file", "attention": True,
                             "status": "Configuration needed", "migration": {"from": "~/old", "to": "~/new"}}] if special else []})
            backend.completed.emit({"compatibility": rows})
        QTest.qWait(60)
        self.assertEqual(len(set(seen)), 35)
        self.choose_catalog_filter("compatibilityStatus", 1)
        self.assertEqual(self.item("compatibilityList").property("count"), 1)
        self.press("compatibilityDetails")
        self.assertIn("SKILL.md:24", self.text("findingOrigin"))
        self.press("migrationPreview")
        self.assertIn("~/new", self.text("migrationPaths"))
        self.escape()
        self.assertEqual(content.property("tab"), 7)
        self.choose_catalog_filter("compatibilityClient", 1)
        self.assertNotEqual(backend.requests[-1]["client"], request["client"])
        self.assertEqual(self.item("compatibilityList").property("count"), 0)
        self.assertEqual({req["action"] for req in backend.requests}, {"list", "compatibility"})

    def test_details_recheck_references_without_losing_skill_warnings(self):
        inventory = self.inventory(2, auto_open=False)
        row = inventory["skills"][0]
        row.update(referencesPending=True, manualPolicyPending=True, warnings=["Original note"])
        backend = Backend(inventory)
        content = self.open(backend)
        self.assertEqual([r["action"] for r in backend.requests], ["list"])
        for note in ("Base folder found · ~/jobs/<id>/", "Base folder missing · ~/jobs/<id>/"):
            content.showDetails(content.property("inventoryData")["skills"][0])
            self.assertEqual(backend.requests[-1]["action"], "references")
            self.assertEqual(backend.requests[-1]["path"], row["path"])
            self.assertTrue(backend.requests[-1]["manualPolicy"])
            backend.completed.emit({"referenceNotes": [note]})
            QTest.qWait(30)
            self.assertEqual(self.text("detailNotes"), "Original note\n\n" + note)
            self.escape()

    def test_escape_returns_to_list_while_checking_details(self):
        inventory = self.inventory(2, auto_open=False)
        inventory["skills"][0].update(referencesPending=True)
        backend = Backend(inventory)
        content = self.open(backend)
        for key in ("escape", "tab-escape", "back"):
            content.showDetails(content.property("inventoryData")["skills"][0])
            self.assertEqual(backend.requests[-1]["action"], "references")
            backend.is_busy = True
            backend.busyChanged.emit()
            QTest.qWait(40)
            if key == "tab-escape":
                QTest.keyClick(self.window, Qt.Key.Key_Tab)
            if key == "back":
                QTest.keyClick(self.window, Qt.Key.Key_Space)
            else:
                self.escape()
            self.assertEqual(content.property("dialog"), "")
            self.assertFalse(content.property("closing"))
            backend.is_busy = False
            backend.busyChanged.emit()
            if key == "back":
                backend.failed.emit("Read failed")
            else:
                backend.completed.emit({"referenceNotes": ["Late result"]})
            QTest.qWait(40)
            self.assertTrue(self.window.isVisible())
            self.assertEqual(self.focused(), "skillSearch")

    def test_single_catalog_source_shows_checks_without_filters_and_expands_in_place(self):
        backend = Backend(self.inventory(2))
        content = self.open(backend)
        self.window.resize(700, 560)
        source = {"name": "demo", "path": "/skills/demo/SKILL.md", "added": True,
                  "notes": ["Available here · File ~/docs/guide.md", "Missing here · ~/missing"],
                  "overview": [{"label": "Missing", "items": ["~/missing"], "attention": True},
                               {"label": "Available", "items": ["guide.md", "git"], "attention": False}],
                  "details": [{"label": "Available here", "items": ["File ~/docs/guide.md"], "attention": False},
                              {"label": "Missing here", "items": ["~/missing"], "attention": True}],
                  "otherNotes": []}
        preview = {"catalogSources": [source], "title": "Register original sources", "warnings": [],
                   "changes": [{"path": "/state.json", "action": "update", "reason": "metadata"}]}
        content.setProperty("previewOperation", "register")
        backend.completed.emit({"preview": preview, "token": "single"})
        QTest.qWait(60)
        self.assertIsNone(self.item("catalogSearch"))
        self.assertIsNone(self.item("catalogCounts"))
        self.assertIsNone(self.item("catalogNote"))
        self.assertIn("guide.md", self.text("catalogCheck-Available"))
        self.assertIn("git", self.text("catalogCheck-Available"))
        self.assertEqual(self.text("catalogCheck-Missing"), "~/missing")
        self.press("catalogDetails")
        self.assertIn("~/docs/guide.md", self.text("catalogCheck-Available here"))
        self.press("catalogDetails")
        self.assertIsNone(self.item("catalogCheck-Available here"))
        self.assertEqual([r["action"] for r in backend.requests], ["list"])
        self.assertFalse(self.item("catalogInclude-0").property("primary"))
        self.assertFalse(self.item("applyChanges").property("enabled"))
        content.approve()
        self.assertEqual([r["action"] for r in backend.requests], ["list"])
        self.press("catalogInclude-0")
        self.press("applyChanges")
        self.assertEqual(backend.requests[-1]["token"], "single")

    def choose_catalog_filter(self, name, index):
        control = self.item(name)
        control.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key.Key_Space)
        QTest.qWait(40)
        QTest.keyClick(self.window, Qt.Key.Key_Home)
        for _ in range(index):
            QTest.keyClick(self.window, Qt.Key.Key_Down)
        QTest.keyClick(self.window, Qt.Key.Key_Return)
        QTest.qWait(60)
        self.assertEqual(control.property("currentIndex"), index)

    def test_catalog_note_categories_and_attention_use_real_checks(self):
        ctx = Context(self.home, self.home / ".config", self.home / ".local/share")
        storage.apply(catalog.initialize(ctx))
        paths = []
        for name, extra, body in (("report", "compatibility: Needs Python\nargument-hint: file", "~/missing"),
                                  ("reader", "compatibility: Read only", "Read instructions"),
                                  ("plain", "", "No notes")):
            folder = self.home / name
            folder.mkdir()
            (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: Example\n{extra}\n---\n{body}")
            paths.append(folder)
        storage.apply(catalog.register(ctx, [paths[2]]))
        preview = catalog.register(ctx, paths).preview()
        backend = Backend(self.inventory(2, auto_open=False))
        content = self.open(backend)
        self.window.resize(760, 640)
        content.setProperty("previewOperation", "register")
        backend.completed.emit({"preview": preview, "token": "unchanged"})
        QTest.qWait(60)
        self.assertEqual(backend.requests[-1]["indices"], [1, 2])
        self.assertFalse(self.item("applyChanges").property("enabled"))
        backend.completed.emit({"catalogSelection": {"indices": [1, 2], "changes": preview["changes"]},
                                "token": "subset"})
        self.assertTrue(self.item("applyChanges").property("enabled"))
        control = self.item("catalogNotes")
        options = control.property("options").toVariant()
        values = [item["value"] for item in options]
        self.assertNotIn("other", values)
        self.assertIn("topic:Client fields", values)
        self.assertIn("existing", values)
        self.assertEqual(options[values.index("topic:Compatibility")]["label"], "Compatibility · 2")
        self.choose_catalog_filter("catalogNotes", values.index("topic:Compatibility"))
        listing = self.item("catalogList")
        self.assertEqual(listing.property("count"), 2)
        first, second = sorted([item for item in listing.property("contentItem").childItems()
                                if self.item("catalogDetails", item) is not None], key=lambda item: item.y())
        second_button = self.item("catalogDetails", second)
        second_button.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key.Key_Return)
        QTest.qWait(40)
        self.assertEqual(second_button.property("text"), "Hide details")
        self.assertEqual(self.item("catalogCheck-Compatibility", second).property("text"), "Read only")
        self.assertEqual(self.item("catalogDetails", first).property("text"), "Details")
        self.press("catalogAttention")
        self.assertEqual(listing.property("count"), 1)
        self.assertEqual(self.text("catalogCheck-Client fields"), "argument-hint")
        listing.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key.Key_Return)
        QTest.qWait(50)
        self.assertIn("Other tools may ignore", self.text("catalogCheck-Client fields"))
        QTest.keyClick(self.window, Qt.Key.Key_Enter)
        QTest.qWait(40)
        self.assertEqual(self.text("catalogCheck-Client fields"), "argument-hint")
        QTest.keyClick(self.window, Qt.Key.Key_Return)
        self.item("catalogSearch").setProperty("text", "read only")
        QTest.qWait(40)
        self.assertEqual(listing.property("count"), 0)
        self.press("catalogReset")
        self.assertEqual(listing.property("count"), 3)
        self.assertIn("Other tools may ignore", self.text("catalogCheck-Client fields"))
        self.choose_catalog_filter("catalogNotes", values.index("existing"))
        self.assertEqual(listing.property("count"), 1)
        self.assertIn("plain", self.text("catalogSourcePath"))
        self.assertEqual(content.property("token"), "subset")
        self.assertEqual([req["action"] for req in backend.requests], ["list", "catalog-selection"])

    def test_escape_during_catalog_selection_cancels_review_without_closing(self):
        backend = Backend(self.inventory(2, auto_open=False))
        content = self.open(backend)
        content.setProperty("previewOperation", "register")
        preview = {"catalogSources": [{"name": name, "path": f"/{name}/SKILL.md", "added": True, "notes": []}
                                      for name in ("one", "two")],
                   "title": "Register original sources",
                   "changes": [{"path": "/state.json", "action": "update", "reason": "metadata"}], "warnings": []}
        backend.completed.emit({"preview": preview, "token": "both"})
        QTest.qWait(40)
        listing = self.item("catalogList")
        listing.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key.Key_Space)
        self.assertEqual(backend.requests[-1]["action"], "catalog-selection")
        backend.is_busy = True
        backend.busyChanged.emit()
        self.escape()
        self.assertFalse(content.property("closing"))
        backend.is_busy = False
        backend.busyChanged.emit()
        backend.completed.emit({"catalogSelection": {"indices": [1], "changes": preview["changes"]},
                                "token": "second"})
        QTest.qWait(40)
        self.assertEqual(backend.requests[-1]["action"], "cancel")
        self.assertFalse(content.property("preview"))
        self.assertTrue(self.window.isVisible())

        backend.completed.emit({"preview": preview, "token": "reopened"})
        QTest.qWait(40)
        self.press("catalogInclude-0")
        self.assertEqual(backend.requests[-1]["action"], "catalog-selection")
        backend.is_busy = True
        backend.busyChanged.emit()
        self.escape()
        backend.failed.emit("The operation is still running.")
        backend.is_busy = False
        backend.busyChanged.emit()
        backend.completed.emit({"catalogSelection": {"indices": [1], "changes": preview["changes"]},
                                "token": "late-reply"})
        self.assertEqual(backend.requests[-1]["action"], "cancel")
        self.assertFalse(content.property("token"))
        self.assertFalse(content.property("preview"))
        self.assertTrue(self.window.isVisible())

    def test_catalog_filter_keeps_the_variable_name_when_details_show_a_default(self):
        ctx = Context(self.home, self.home / ".config", self.home / ".local/share")
        storage.apply(catalog.initialize(ctx))
        (self.home / ".pi/agent").mkdir(parents=True)
        paths = []
        for name, body in (("memory", "In Pi, `$PI_CODING_AGENT_DIR` or `~/.pi/agent/`."),
                           ("other", "Example: $PI_CODING_AGENT_DIR")):
            folder = self.home / name
            folder.mkdir()
            (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: Example\n---\n{body}")
            paths.append(folder)
        preview = catalog.register(ctx, paths).preview()
        backend = Backend(self.inventory(2))
        content = self.open(backend)
        self.window.resize(760, 640)
        content.setProperty("previewOperation", "register")
        backend.completed.emit({"preview": preview, "token": "fixture"})
        QTest.qWait(60)
        options = self.item("catalogReference").property("options").toVariant()
        values = [item["value"] for item in options]
        self.assertIn("state:Unknown", values)
        self.assertIn("ref:$PI_CODING_AGENT_DIR", values)
        self.choose_catalog_filter("catalogReference", values.index("state:Using default"))
        self.assertEqual(self.item("catalogList").property("count"), 1)
        self.assertEqual(self.text("catalogCheck-Using default"), "$PI_CODING_AGENT_DIR")
        self.press("catalogDetails")
        self.assertEqual(self.text("catalogCheck-Using default"), "$PI_CODING_AGENT_DIR → ~/.pi/agent/")
        self.choose_catalog_filter("catalogReference", values.index("ref:$PI_CODING_AGENT_DIR"))
        self.assertEqual(self.item("catalogList").property("count"), 2)

    def test_catalog_filter_finds_both_variable_spellings_in_either_order(self):
        ctx = Context(self.home, self.home / ".config", self.home / ".local/share")
        storage.apply(catalog.initialize(ctx))
        paths = []
        bare, braced = "$PI_MODE", "${PI_MODE}"
        for index, body in enumerate((bare + " " + braced, braced + " " + bare, braced, bare)):
            folder = self.home / f"skill-{index}"
            folder.mkdir()
            (folder / "SKILL.md").write_text(f"---\nname: skill-{index}\ndescription: Example\n---\n{body}")
            paths.append(folder)
        preview = catalog.register(ctx, paths).preview()
        backend = Backend(self.inventory(2))
        content = self.open(backend)
        content.setProperty("previewOperation", "register")
        backend.completed.emit({"preview": preview, "token": "fixture"})
        QTest.qWait(60)
        options = self.item("catalogReference").property("options").toVariant()
        values = [item["value"] for item in options]
        for spelling in (bare, braced):
            self.choose_catalog_filter("catalogReference", values.index("ref:" + spelling))
            self.assertEqual(self.item("catalogList").property("count"), 3)
            self.item("catalogSearch").setProperty("text", spelling)
            QTest.qWait(40)
            self.assertEqual(self.item("catalogList").property("count"), 3)
            self.press("catalogReset")

    def test_catalog_filters_combine_reference_and_note_categories_with_search(self):
        backend = Backend(self.inventory(2))
        content = self.open(backend)
        self.window.resize(760, 640)
        sources = []
        for index, (manual, other, refs) in enumerate([
            (True, True, ["~/one/guide.md", "git"]), (True, False, ["~/two/guide.md"]),
            (False, True, ["git"]), (False, False, []),
        ]):
            notes = (["Manual"] if manual else []) + (["Extra"] if other else []) + refs
            sources.append({"name": "demo", "path": f"/{index}/SKILL.md", "added": True,
                            "notes": notes, "manualUse": manual, "otherNotes": ["Extra"] if other else [],
                            "details": [{"label": "Available here", "items": refs, "attention": False,
                                         "referenceState": "Available"}] if refs else []})
        preview = {"catalogSources": sources, "title": "Register original sources", "warnings": [],
                   "changes": [{"path": "/catalog/state.json", "reason": "metadata", "action": "update"}]}
        content.setProperty("previewOperation", "register")
        backend.completed.emit({"preview": preview, "token": "original"})
        QTest.qWait(60)
        listing = self.item("catalogList")
        self.choose_catalog_filter("catalogNotes", 2)
        self.assertEqual(listing.property("count"), 2)
        ref = self.item("catalogReference")
        options = ref.property("options").toVariant()
        values = [item["value"] for item in options]
        self.assertIn("ref:~/one/guide.md", values)
        self.assertIn("ref:~/two/guide.md", values)
        git = values.index("ref:git")
        self.assertIn("2", options[git]["label"])
        self.choose_catalog_filter("catalogReference", git)
        self.assertEqual(listing.property("count"), 1)
        self.assertEqual(self.text("catalogSourcePath"), "/0/SKILL.md")
        self.choose_catalog_filter("catalogNotes", 3)
        self.assertEqual(listing.property("count"), 2)
        self.item("catalogSearch").setProperty("text", "absent")
        QTest.qWait(40)
        self.assertIsNotNone(self.item("catalogEmpty"))
        self.press("catalogReset")
        self.assertEqual(listing.property("count"), 4)
        self.choose_catalog_filter("catalogReference", values.index("ref:~/two/guide.md"))
        self.assertEqual(listing.property("count"), 1)
        self.assertEqual(self.text("catalogSourcePath"), "/1/SKILL.md")
        self.choose_catalog_filter("catalogReference", values.index("state:Available"))
        self.assertEqual(listing.property("count"), 3)
        self.assertIn("4 of 4 checked", self.text("catalogApproval"))
        self.press("applyChanges")
        self.assertEqual(backend.requests[-1]["token"], "original")

    def test_catalog_review_filters_only_the_display_and_resets_on_reopen(self):
        backend = Backend(self.inventory(2))
        content = self.open(backend)
        self.window.resize(760, 640)
        sources = [{"name": "demo", "path": f"/skills/{i}/SKILL.md", "added": i != 0,
                    "notes": ["Requires Python", "<b>Manual only</b>"] if i == 208 else []} for i in range(209)]
        preview = {"catalogSources": sources, "title": "Register original sources", "warnings": [],
                   "changes": [{"path": "/catalog/state.json", "reason": "metadata", "action": "update"}]}
        content.setProperty("previewOperation", "register")
        backend.completed.emit({"preview": preview, "token": "catalog-token"})
        QTest.qWait(60)
        self.assertIn("208 new", self.text("catalogCounts"))
        self.assertIn("/catalog/state.json", self.text("catalogFile"))
        listing = self.item("catalogList")
        self.assertEqual(listing.property("count"), 209)
        listing.forceActiveFocus()
        for _ in range(15):
            QTest.keyClick(self.window, Qt.Key.Key_Down)
        QTest.qWait(100)
        self.assertGreater(listing.property("contentY"), listing.property("originY"))
        self.choose_catalog_filter("catalogNotes", 1)
        self.assertEqual(self.item("catalogList").property("count"), 1)
        self.assertEqual(self.text("catalogSourcePath"), "/skills/208/SKILL.md")
        self.assertIn("209", self.text("catalogApproval"))
        field = self.item("catalogSearch")
        field.setProperty("text", "absent")
        QTest.qWait(30)
        self.assertEqual(self.item("catalogList").property("count"), 0)
        self.assertIsNotNone(self.item("catalogEmpty"))
        field.setProperty("text", "python")
        QTest.qWait(30)
        self.assertEqual(self.item("catalogList").property("count"), 1)
        self.assertEqual([r["action"] for r in backend.requests], ["list"])
        self.press("applyChanges")
        self.assertEqual(backend.requests[-1]["token"], "catalog-token")
        self.assertEqual(backend.requests[-1]["action"], "apply")
        content.setProperty("preview", None)
        backend.completed.emit({"preview": {**preview, "changes": []}, "token": "second"})
        QTest.qWait(60)
        self.assertEqual(self.item("catalogList").property("count"), 209)
        self.assertFalse(self.item("applyChanges").property("enabled"))

    def test_new_user_starts_in_setup_once_without_any_write_request(self):
        backend = Backend(self.inventory())
        content = self.open(backend)
        self.assertEqual((content.property("tab"), self.focused()), (6, "setupAction-catalog"))
        self.assertEqual([request["action"] for request in backend.requests], ["list"])
        self.press("setupLeave")
        self.assertEqual((content.property("tab"), self.focused()), (0, "skillSearch"))
        content.refresh(False)
        self.settle(backend)
        self.assertEqual(content.property("tab"), 0, "A rescan must not force Setup open again")
        self.press("openSetup")
        self.assertEqual(content.property("tab"), 6)

    def test_setup_does_not_open_on_its_own_when_something_else_comes_first(self):
        blocked = {"status": "recoverable", "pending": True, "writes_blocked": True, "write_block_reason": "Recover first", "conflicts": [], "paths": []}
        cases = {"demo": (self.inventory(), True), "existing catalog": (self.inventory(2), False), "migration": (self.inventory(1), False),
                 "recovery": (self.inventory(recovery=blocked), False),
                 "opted out": (self.inventory(auto_open=False), False)}
        for name, (inventory, demo) in cases.items():
            with self.subTest(name):
                content = self.open(Backend(inventory), demo=demo)
                self.assertEqual(content.property("tab"), 0)
                self.press("openSetup")
                self.assertEqual(content.property("tab"), 6)

    def test_setup_does_not_interrupt_a_search_typed_during_the_first_scan(self):
        backend = Backend(self.inventory())
        content = self.open(backend, settle=False)
        content.setProperty("query", "review")
        self.settle(backend)
        self.assertEqual(content.property("tab"), 0)

    def test_recovery_is_the_catalog_action_while_writes_are_blocked(self):
        blocked = {"status": "recoverable", "pending": True, "writes_blocked": True, "write_block_reason": "Recover first", "conflicts": [], "paths": []}
        content = self.open(Backend(self.inventory(recovery=blocked)))
        content.navigate(6)
        QTest.qWait(30)
        self.assertIsNone(self.item("setupAction-catalog"))
        self.press("setupAction-recovery")
        self.assertEqual(content.property("tab"), 4)
        self.assertTrue(self.window.activeFocusItem().isVisible())

    def test_recovery_without_a_client_list_does_not_blame_the_backend(self):
        blocked = {"status": "recoverable", "pending": True, "writes_blocked": True, "write_block_reason": "Recover first", "conflicts": [], "paths": []}
        content = self.open(Backend(self.inventory(schemaVersion=None, initializationRequired=False, recovery=blocked, environments=None)))
        content.navigate(6)
        QTest.qWait(30)
        self.assertIn("recovery", self.text("setupNoDetails"))
        self.assertIn("recovery", self.text("setupText-clients"))

    def test_blocked_actions_name_the_reason(self):
        blocked = {"status": "recoverable", "pending": True, "writes_blocked": True, "write_block_reason": "Recover first", "conflicts": [], "paths": []}
        cases = {"recovery": (self.client_inventory(2, "codex", recovery=blocked), "recovery"), "migration": (self.client_inventory(1, "codex"), "migration"),
                 "new": (self.client_inventory(None, "codex"), "catalog")}
        for name, (inventory, word) in cases.items():
            with self.subTest(name):
                content = self.open(Backend(inventory))
                content.navigate(6)
                QTest.qWait(30)
                self.press("setupClient-codex")
                self.assertIn(word, self.text("setupBlocked-codex"))
                button = self.item("setupFeature-codex-native")
                self.assertEqual((button.property("enabled"), button.property("hint")), (False, self.text("setupBlocked-codex")))

    def test_mixed_links_finish_the_step_but_ask_for_attention(self):
        content = self.open(Backend(self.client_inventory(2, "codex", "claude", usable=["codex"], broken=["claude"])))
        content.navigate(6)
        QTest.qWait(30)
        self.assertEqual(self.text("setupProgress"), "5 of 5 steps done")
        self.assertIn("1 link needs attention", self.text("setupText-link"))
        self.press("setupLeave")
        self.assertIn("need attention", content.property("message"))

    def test_failed_rescan_is_not_shown_as_current(self):
        backend = Backend(self.client_inventory(2, "codex", usable=["codex"]))
        content = self.open(backend)
        content.navigate(6)
        QTest.qWait(30)
        self.assertEqual(self.text("setupLeave"), "Finish")
        backend.error = "Scan failed"
        self.press("setupRecheck")
        self.settle(backend)
        self.assertEqual((self.text("setupProgress"), self.text("setupLeave")), ("3 of 5 steps done", "Continue later"))
        self.assertIn("last scan failed", self.text("setupText-scope"))
        backend.error = ""
        self.press("setupAction-recheck")
        self.settle(backend)
        self.assertEqual(self.text("setupProgress"), "5 of 5 steps done")

    def test_rescan_does_not_take_focus_from_someone_who_moved_on(self):
        backend = Backend(self.client_inventory(2, "codex"))
        content = self.open(backend)
        content.navigate(6)
        QTest.qWait(30)
        self.press("setupRecheck")
        self.settle(backend)
        self.assertEqual(self.focused(), "setupRecheck")
        content.refresh(False)
        self.item("setupClient-codex").forceActiveFocus()
        self.settle(backend)
        self.assertEqual(self.focused(), "setupClient-codex")

    def test_missing_clients_can_be_collapsed_when_none_is_found(self):
        self.open(Backend(self.client_inventory(None)))
        self.assertIsNotNone(self.item("setupInstall-codex"))
        self.press("setupMissing")
        self.assertIsNone(self.item("setupInstall-codex"))
        self.press("setupMissing")
        self.assertIsNotNone(self.item("setupInstall-codex"))

    def test_focus_moves_to_a_visible_control(self):
        content = self.open(Backend(self.client_inventory(2, "codex", library=[])), menu=Menu("failed", "Could not add it."))
        self.press("dismissMenuNotice")
        self.assertEqual(self.focused(), "skillSearch")
        self.press("linkFromPath")
        self.assertEqual(content.property("dialog"), "import")
        self.escape()
        self.assertEqual(self.focused(), "linkFromPath")
        self.press("newSkill")
        self.assertEqual(self.focused(), "createName")
        for action, target in (("setupAction-browse", "skillSearch"), ("setupAction-create", "createName"), ("setupAction-scope", None)):
            content.navigate(6)
            QTest.qWait(30)
            self.press(action)
            self.assertTrue(self.window.activeFocusItem().isVisible(), action)
            if target:
                self.assertEqual(self.focused(), target)
        content.navigate(6)
        QTest.qWait(30)
        self.press("setupAction-import")
        self.escape()
        self.assertEqual(self.focused(), "setupAction-import")

    def test_unchecked_outline_is_visible_in_both_themes(self):
        engine = QQmlApplicationEngine()
        self.engines.append(engine)
        component = QQmlComponent(engine)
        component.setData(QByteArray(b"""import QtQuick
Item { property alias light: theme.light; property color outline: mark.border.color; property color back: theme.background
    Theme { id: theme }
    Mark { id: mark; theme: theme } }"""), QUrl.fromLocalFile(str(qml_directory() / "MarkCheck.qml")))
        item = component.create()
        self.assertIsNotNone(item, component.errorString())
        self.kept += [component, item]

        def luminance(color):
            values = [part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4 for part in (color.redF(), color.greenF(), color.blueF())]
            return 0.2126 * values[0] + 0.7152 * values[1] + 0.0722 * values[2]

        for light in (True, False):
            item.setProperty("light", light)
            outline, back = item.property("outline"), item.property("back")
            self.assertEqual(outline.alphaF(), 1)
            high, low = sorted((luminance(outline), luminance(back)), reverse=True)
            self.assertGreaterEqual((high + 0.05) / (low + 0.05), 3, light)

    def test_opt_out_uses_the_backend_and_returns_focus(self):
        backend = Backend(self.inventory())
        self.open(backend)
        self.press("setupAutoOpen")
        self.assertEqual(backend.requests[-1], {"action": "setup-preference", "autoOpen": False, "project": ""})
        backend.completed.emit({"setupPreference": {"autoOpen": False}})
        QTest.qWait(30)
        self.assertFalse(self.item("setupAutoOpen").property("primary"))
        self.assertEqual(self.focused(), "setupAutoOpen")
        self.assertEqual(self.content.property("tab"), 6)

    def test_backend_without_setup_data_still_offers_the_steps(self):
        content = self.open(Backend(self.inventory(setup=False)))
        self.assertEqual(content.property("tab"), 6)
        self.assertIsNotNone(self.item("setupAction-catalog"))
        self.assertIsNone(self.item("setupAutoOpen"))

    def test_failed_first_scan_can_be_rechecked(self):
        backend = Backend(self.inventory())
        backend.error = "PyYAML is missing"
        content = self.open(backend)
        self.assertEqual((content.property("loaded"), content.property("tab")), (False, 0))
        backend.error = ""
        self.press("retryLoad")
        self.settle(backend)
        self.assertEqual((content.property("loadFailed"), content.property("tab")), (False, 6))

    def test_failed_menu_entry_is_shown_and_can_be_added(self):
        menu = Menu("failed", "Could not add the menu entry: disk full.")
        content = self.open(Backend(self.inventory(2)), menu=menu)
        self.assertIn("disk full", self.text("menuNotice"))
        content.navigate(6)
        QTest.qWait(30)
        self.assertIn("disk full", self.text("setupMenuEntry"))
        self.press("addMenuEntry")
        self.assertEqual(menu.added, 1)
        self.assertIsNone(self.item("addMenuEntry"))
        self.assertEqual(self.focused(), "setupLeave")

    def bridge(self, *, node=None, **options):
        if node is not None:
            # Setup looks Node up on Python's fixed system path, so the worker gets its own.
            folder = self.home / "system-bin"
            folder.mkdir(exist_ok=True)
            if node:
                (folder / "node").write_text("#!/bin/sh\nexit 1\n")
                (folder / "node").chmod(0o755)
            options["command"] = [sys.executable, "-c", f"import os\nos.defpath = {str(folder)!r}\n" + transport.START]
        worker = transport.DesktopBackend(**options)
        self.workers.append(worker)
        return worker

    def test_real_catalog_review_applies_only_checked_sources_across_filters(self):
        ctx = Context(self.home, self.home / ".config", self.home / ".local/share")
        storage.apply(catalog.initialize(ctx))
        paths = []
        for name, body in (("first", "Read the guide"), ("second", "Read ~/missing"), ("third", "Read the notes")):
            folder = self.home / ".claude/skills" / name
            folder.mkdir(parents=True)
            (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: Example\n---\n{body}\n")
            paths.append(str(folder / "SKILL.md"))
        worker = self.bridge()
        content = self.open(worker)
        self.window.resize(780, 700)
        content.navigate(0)
        content.selectAll()
        self.assertEqual([s["path"] for s in content.property("inventoryData")["skills"]], paths)
        content.registerSelected()
        self.wait(lambda: not worker.busy)
        self.assertTrue(content.property("canApprovePreview"), content.property("message"))
        self.assertIn("2 of 3 checked", self.text("catalogApproval"))
        self.assertEqual([self.item(f"catalogInclude-{i}").property("primary") for i in range(3)],
                         [True, False, True])
        self.press("catalogAttention")
        self.press("catalogToggleShown")
        self.wait(lambda: not worker.busy)
        self.assertIn("3 of 3 checked", self.text("catalogApproval"))
        self.press("catalogReset")
        listing = self.item("catalogList")
        listing.forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key.Key_Space)
        self.wait(lambda: not worker.busy)
        self.assertFalse(self.item("catalogInclude-0").property("primary"))
        self.item("catalogSearch").setProperty("text", "first")
        QTest.qWait(50)
        self.assertIn("2 of 3 checked", self.text("catalogApproval"))
        self.assertIn("2 hidden by filters", self.text("catalogApproval"))
        self.assertFalse(catalog.load(ctx)["sources"])
        self.press("applyChanges")
        self.wait(lambda: not worker.busy and not content.property("preview"))
        self.assertEqual({row["name"] for row in catalog.load(ctx)["sources"].values()}, {"second", "third"})

    def test_real_backend_journey_from_empty_home_to_a_link(self):
        for name in ("pi", "claude"):
            (self.bin / name).write_text("#!/bin/sh\nexit 1\n")
            (self.bin / name).chmod(0o755)
        source = self.home / "originals/review"
        source.mkdir(parents=True)
        (source / "SKILL.md").write_text("---\nname: review\ndescription: Review a change.\n---\n\nText.\n")
        backend = self.bridge(node=True)
        menu = MenuEntry(backend)
        content = self.open(backend, menu=menu)
        catalog = self.home / ".local/share/omarchy-skill-manager/state.json"
        self.assertEqual((content.property("tab"), menu.status), (6, "created"))
        self.assertFalse(catalog.exists(), "Setup must not create a catalog on its own")
        self.assertEqual(self.text("setupProgress"), "2 of 5 steps done")
        self.press("setupClient-pi")
        self.assertEqual(self.text("setupState-pi-Links"), "Not linked")
        self.assertEqual(self.text("setupState-pi-Active in session"), "Unknown")
        self.assertFalse(self.item("setupFeature-pi-link").property("enabled"))
        self.assertFalse(self.item("setupFeature-pi-profile").property("enabled"))
        self.assertIn("step 2 first", self.text("setupBlocked-pi"))

        self.press("setupAction-catalog")
        self.wait(lambda: not backend.busy)
        self.assertFalse(catalog.exists(), "A preview must not write")
        self.press("applyChanges")
        self.wait(lambda: not backend.busy and content.property("canWrite"))
        self.assertTrue(catalog.exists())
        self.assertEqual(self.text("setupProgress"), "3 of 5 steps done")

        self.press("setupAction-import")
        content.setProperty("importPath", str(source))
        content.toggleEnvironment("claude")
        content.submitShare()
        self.wait(lambda: not backend.busy)
        self.escape()
        self.assertEqual(self.focused(), "setupAction-import")
        self.press("setupAction-import")
        content.setProperty("importPath", str(source))
        content.toggleEnvironment("claude")
        content.submitShare()
        self.wait(lambda: not backend.busy)
        self.press("applyChanges")
        self.wait(lambda: not backend.busy and not content.property("preview"))
        QTest.qWait(40)
        content.navigate(6)
        QTest.qWait(30)
        self.assertEqual(self.text("setupProgress"), "5 of 5 steps done")
        self.assertEqual((self.home / ".claude/skills/review").resolve(), source.resolve())
        self.press("setupClient-claude")
        self.assertEqual(self.text("setupState-claude-Links"), "Configured")
        self.assertEqual(self.text("setupState-claude-Active in session"), "Unknown")
        self.assertEqual(self.text("setupLeave"), "Finish")

        # Each client action opens the existing review; none of them writes.
        before = catalog.read_bytes()
        self.press("setupFeature-pi-native")
        self.assertEqual(content.property("tab"), 1)
        self.assertIn("Native activation", content.property("message"))
        content.navigate(6)
        QTest.qWait(30)
        self.press("setupFeature-pi-profile")
        self.assertEqual(content.property("dialog"), "runtime-profile")
        self.assertEqual(catalog.read_bytes(), before)
        self.escape()

        # Someone removes only the link. The saved record must not look like success.
        (self.home / ".claude/skills/review").unlink()
        self.press("setupRecheck")
        self.settle(backend)
        self.assertEqual((self.text("setupProgress"), self.text("setupLeave")), ("4 of 5 steps done", "Continue later"))
        self.assertEqual(self.text("setupState-claude-Links"), "Needs attention")
        self.press("setupFeature-claude-repair")
        self.assertEqual(content.property("tab"), 1)
        self.assertIn("Recheck links", content.property("message"))
        source_id = json.loads(before)["sources"].popitem()[0]
        content.setProperty("selected", {source_id: True})
        content.libraryAction("recheck", False)
        self.wait(lambda: not backend.busy)
        self.press("applyChanges")
        self.wait(lambda: not backend.busy and not content.property("preview"))
        content.navigate(6)
        QTest.qWait(40)
        self.assertEqual((self.home / ".claude/skills/review").resolve(), source.resolve())
        self.assertEqual(self.text("setupProgress"), "5 of 5 steps done")

    def test_profile_action_follows_node_and_launch_overrides(self):
        (self.bin / "pi").write_text("#!/bin/sh\nexit 1\n")
        (self.bin / "pi").chmod(0o755)
        for node, override, state in ((False, {}, "Missing"), (True, {"OMP_PROFILE": "work"}, "Not supported"), (True, {}, "Check first")):
            with self.subTest(node=node, override=override), patch.dict(os.environ, override):
                self.open(self.bridge(node=node))
                self.press("setupClient-pi")
                self.assertEqual(self.text("setupState-pi-Saved profile"), state)
                self.assertEqual(self.item("setupFeature-pi-profile") is not None, state == "Check first")

    def migrated_copy(self):
        """Migrate one v1 copy for Cursor and return it with its original."""
        for name in ("cursor", "claude"):
            (self.bin / name).write_text("#!/bin/sh\nexit 1\n")
            (self.bin / name).chmod(0o755)
        ctx = Context(self.home, self.home / ".config", self.home / ".local/share")
        source, copy = self.home / "originals/demo", ctx.target("cursor") / "demo"
        source.mkdir(parents=True)
        (source / "SKILL.md").write_text("---\nname: demo\ndescription: A sample skill.\n---\n\nText.\n")
        tree = snapshot(source)
        storage.replace(copy, tree)
        storage.replace(ctx.state / "library/demo", tree)
        storage.replace(ctx.state / "state.json", json_node({"version": 1, "policies": [], "skills": {"demo": {
            "source": str(source / "SKILL.md"), "hash": digest(tree), "targets": {"cursor": digest(tree)}, "destinations": {"cursor": str(copy)}}}}))
        storage.apply(catalog.migrate(ctx))
        return source, copy

    def test_migrated_copy_leads_to_a_new_original_and_a_link(self):
        source, copy = self.migrated_copy()
        before = snapshot(copy)
        backend = self.bridge()
        content = self.open(backend)
        self.press("openSetup")
        self.assertEqual(self.text("setupProgress"), "3 of 5 steps done")
        self.assertIsNone(self.item("setupAction-browse"), "The managed copy is not an original")
        self.press("setupAction-library")
        self.assertEqual(content.property("tab"), 1)
        self.assertIn("legacy copy", content.property("message"))
        self.press("openSetup")
        self.press("setupClient-claude")
        for action in ("link", "native"):
            self.assertEqual(self.text("setupFeature-claude-" + action), "Add an original…")
            self.press("setupFeature-claude-" + action)
            self.assertEqual(content.property("dialog"), "import")
            self.escape()
            self.assertEqual(self.focused(), "setupFeature-claude-" + action)
        self.press("setupFeature-claude-link")
        content.setProperty("importPath", str(source))
        content.toggleEnvironment("claude")
        content.submitShare()
        self.wait(lambda: not backend.busy)
        self.press("applyChanges")
        self.wait(lambda: not backend.busy and not content.property("preview"))
        content.navigate(6)
        QTest.qWait(40)
        self.assertEqual((self.home / ".claude/skills/demo").resolve(), source.resolve())
        self.assertEqual(snapshot(copy), before)
        self.assertEqual(self.text("setupProgress"), "5 of 5 steps done")
        # The mixed catalog has an original, so both actions lead to Library again.
        for action in ("library", "native"):
            self.press("setupFeature-claude-" + action)
            self.assertEqual(content.property("tab"), 1)
            self.assertIn("Legacy copies", content.property("message"))
            self.press("openSetup")

    def test_adding_an_original_warns_about_discovered_legacy_copies(self):
        inventory = self.client_inventory(2, "codex")
        inventory["library"] = [{**inventory["library"][0], "mode": "copy"}]
        inventory["setup"]["legacyCopies"] = [inventory["skills"][0]["path"]]
        content = self.open(Backend(inventory))
        for action in ("setupAction-browse", "setupFeature-codex-link", "setupFeature-codex-native"):
            content.navigate(6)
            QTest.qWait(30)
            if action.startswith("setupFeature") and self.item(action) is None:
                self.press("setupClient-codex")
            self.press(action)
            self.assertEqual(content.property("tab"), 0)
            self.assertIn("original-1/SKILL.md", content.property("message"))
            self.assertNotIn("original-2", content.property("message"))

    def test_modified_migrated_copy_is_explained_in_details(self):
        _, copy = self.migrated_copy()
        (copy / "SKILL.md").write_text("user edit")
        content = self.open(self.bridge())
        self.press("openSetup")
        self.press("setupClient-cursor")
        self.press("setupFeature-cursor-repair")
        self.assertEqual(content.property("tab"), 1)
        content.selectAll()
        content.showDetails(content.property("inventoryData")["library"][0])
        QTest.qWait(40)
        for text in ("cursor", "externally modified", str(copy)):
            self.assertIn(text, self.text("detailIssues"))
        self.assertEqual((copy / "SKILL.md").read_text(), "user edit")

    def test_demo_backend_keeps_browsing_and_adds_no_menu_entry(self):
        content = self.open(self.bridge(demo=True), demo=True)
        self.assertEqual(content.property("tab"), 0)
        self.press("openSetup")
        self.assertIsNone(self.item("setupMenuEntry"))
        self.assertFalse((self.home / ".local/share/applications").exists())

    def test_missing_yaml_names_the_package_and_the_interpreter(self):
        code = transport.START.replace('find_spec("yaml")', 'find_spec("yaml_is_not_installed")')
        self.assertNotEqual(code, transport.START)
        backend = self.bridge(command=[sys.executable, "-c", code])
        menu = MenuEntry(backend)
        content = self.open(backend, menu=menu)
        self.assertTrue(content.property("loadFailed"))
        self.assertIn("PyYAML is missing", content.property("message"))
        self.assertIn(sys.executable, content.property("message"))
        self.assertIsNotNone(self.item("retryLoad"))
        self.assertEqual(menu.status, "pending", "Only a working start may add a menu entry")


if __name__ == "__main__":
    unittest.main()
