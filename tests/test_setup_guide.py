"""Setup facts and the saved start preference, without Qt."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from omarchy_skills import setup_guide
from omarchy_skills.common import Context, SkillError
from omarchy_skills.environments import detect
from omarchy_skills.gui import Bridge

ROOT = Path(__file__).resolve().parent.parent


class GuideTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="skill-manager-guide-")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.ctx = Context(self.home, self.home / ".config", self.home / ".local/share")
        self.bin = self.home / "bin"
        self.bin.mkdir()
        self.ran = self.home / "client-was-run"

    def client(self, name):
        path = self.bin / name
        path.write_text(f"#!/bin/sh\ntouch '{self.ran}'\n")
        path.chmod(0o755)

    def inventory(self, **values):
        return {"environments": detect(self.ctx, environ={"PATH": str(self.bin)}).as_dict(), **values}

    def features(self, inventory, identity):
        client = next(item for item in setup_guide.describe(inventory)["clients"] if item["id"] == identity)
        return client, {feature["name"]: feature for feature in client["features"]}

    def test_no_clients_gives_install_guidance_and_no_actions(self):
        clients = setup_guide.describe(self.inventory())["clients"]
        self.assertFalse([item for item in clients if item["group"] == "detected"])
        missing = [item for item in clients if item["group"] == "missing"]
        self.assertTrue(missing)
        for item in missing:
            self.assertIn("yourself", item["install"])
            self.assertFalse([feature for feature in item["features"] if feature["action"]], item["id"])
            self.assertNotIn("configured", {feature["state"] for feature in item["features"]})

    def test_found_client_is_not_reported_as_configured_or_active(self):
        for name in ("pi", "omp", "codex", "claude"):
            self.client(name)
        with patch.object(setup_guide.shutil, "which", return_value="/usr/bin/node"):
            inventory = self.inventory(runtimeProfiles={"candidates": [{"environmentId": "pi"}, {"environmentId": "omp"}]})
            for identity in ("pi", "omp", "codex", "claude"):
                client, features = self.features(inventory, identity)
                self.assertEqual(client["group"], "detected")
                self.assertEqual(features["Links"]["state"], "available")
                self.assertEqual((features["Native on/off"]["state"], features["Native on/off"]["action"]), ("inspect", "native"))
                self.assertEqual(features["Active in session"]["state"], "unknown")
            _, pi = self.features(inventory, "pi")
            _, codex = self.features(inventory, "codex")
        self.assertEqual((pi["Saved profile"]["state"], pi["Saved profile"]["action"]), ("inspect", "profile"))
        for word in ("Node", "setup-skills 0.3.1", "pi-utils 0.3.3", "yourself"):
            self.assertIn(word, pi["Saved profile"]["detail"])
        for word in ("setup-skills", "shared WebUI store", "block"):
            self.assertIn(word, pi["Native on/off"]["detail"])
        self.assertEqual((codex["Saved profile"]["state"], codex["Saved profile"]["action"]), ("unsupported", ""))
        self.assertFalse(self.ran.exists(), "Setup facts must not run a client")

    def test_missing_node_blocks_only_the_saved_profile(self):
        self.client("pi")
        with patch.object(setup_guide.shutil, "which", return_value=None):
            _, features = self.features(self.inventory(runtimeProfiles={"candidates": [{"environmentId": "pi"}]}), "pi")
        self.assertEqual((features["Saved profile"]["state"], features["Saved profile"]["action"]), ("missing", ""))
        self.assertEqual(features["Links"]["state"], "available")

    def test_recorded_links_and_native_settings_change_the_state(self):
        self.client("codex")
        binding = {"source_id": "src_1", "environment_id": "codex", "exposure": "detached"}
        self.assertEqual(self.features(self.inventory(bindings=[binding]), "codex")[1]["Links"]["state"], "available")
        links = self.features(self.inventory(bindings=[{**binding, "exposure": "managed"}]), "codex")[1]["Links"]
        self.assertEqual((links["state"], links["detail"]), ("configured", "1 catalog skill is assigned to this client."))
        origin = self.features(self.inventory(bindings=[{**binding, "exposure": "origin"}]), "codex")[1]["Links"]
        self.assertIn("needs no link", origin["detail"])
        for state, configured, expected in (("off", True, "configured"), ("drift", True, "attention"), ("inherit", False, "inspect")):
            cells = [{"environmentId": "codex", "configuredState": state, "configured": configured}]
            native = self.features(self.inventory(nativeActivation={"cells": cells}), "codex")[1]["Native on/off"]
            self.assertEqual(native["state"], expected, state)

    def test_account_apps_are_separate_and_offer_no_action(self):
        separate = [item for item in setup_guide.describe(self.inventory())["clients"] if item["group"] == "separate"]
        self.assertIn("chatgpt-account", {item["client"] for item in separate})
        for item in separate:
            self.assertEqual(item["features"][0]["state"], "unsupported")
            self.assertFalse([feature for feature in item["features"] if feature["action"]])

    def test_preference_defaults_to_open_and_survives_bad_files(self):
        path = self.ctx.config / "sync-agent-skills/setup.json"
        self.assertTrue(setup_guide.auto_open(self.ctx))
        setup_guide.save_auto_open(self.ctx, False)
        self.assertFalse(setup_guide.auto_open(self.ctx))
        self.assertEqual([item.name for item in path.parent.iterdir()], ["setup.json"])
        for content in (b"", b"{", b"[]", b"\xff", b'{"autoOpen": 0}', b"[" * 5000):
            path.write_bytes(content)
            self.assertTrue(setup_guide.auto_open(self.ctx), content[:20])
        with self.assertRaises(SkillError):
            setup_guide.save_auto_open(self.ctx, "no")

    def test_preference_keeps_a_symlinked_file(self):
        target = self.home / "dotfiles/setup.json"
        target.parent.mkdir()
        target.write_text("{}")
        path = self.ctx.config / "sync-agent-skills/setup.json"
        path.parent.mkdir(parents=True)
        path.symlink_to(target)
        setup_guide.save_auto_open(self.ctx, False)
        self.assertTrue(path.is_symlink())
        self.assertEqual(json.loads(target.read_text()), {"autoOpen": False})

    def test_listing_reports_setup_and_writes_nothing(self):
        bridge = Bridge(self.ctx)
        before = sorted(str(path) for path in self.home.rglob("*"))
        result = bridge.handle({"action": "list"})
        self.assertTrue(result["setup"]["autoOpen"])
        self.assertTrue(result["setup"]["clients"])
        self.assertEqual(sorted(str(path) for path in self.home.rglob("*")), before)
        self.assertEqual(bridge.handle({"action": "setup-preference", "autoOpen": False}), {"setupPreference": {"autoOpen": False}})
        self.assertFalse(bridge.handle({"action": "list"})["setup"]["autoOpen"])

    def test_preference_does_not_discard_an_open_preview(self):
        bridge = Bridge(self.ctx)
        token = bridge.handle({"action": "preview", "operation": "initialize"})["token"]
        bridge.handle({"action": "setup-preference", "autoOpen": False})
        self.assertIn("applied", bridge.handle({"action": "apply", "token": token}))

    def test_omarchy_helper_reports_missing_yaml_with_its_own_code(self):
        # An unimportable module stands in for an uninstalled package.
        hook = self.home / "hook"
        hook.mkdir()
        (hook / "yaml.py").write_text("raise ModuleNotFoundError(\"No module named 'yaml'\", name='yaml')\n")
        result = subprocess.run([sys.executable, str(ROOT / "bin/sync-agent-skills-backend")], input="", capture_output=True, text=True,
                                env={**os.environ, "HOME": str(self.home), "PYTHONPATH": str(hook)}, timeout=20)
        self.assertEqual(result.returncode, 78, result.stderr)
        self.assertIn("python-yaml", result.stderr)


if __name__ == "__main__":
    unittest.main()
