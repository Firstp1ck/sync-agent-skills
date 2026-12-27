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

from omarchy_skills import catalog, manager, setup_guide, storage
from omarchy_skills.common import Context, SkillError, snapshot
from omarchy_skills.environments import Client, InstanceSpec, Mode, detect
from omarchy_skills.gui import Bridge

ROOT = Path(__file__).resolve().parent.parent


class GuideSandbox(unittest.TestCase):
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

    def inventory(self, instances=(), environ=None, **values):
        return {"environments": detect(self.ctx, instances=tuple(instances), environ={"PATH": str(self.bin), **(environ or {})}).as_dict(), **values}

    @staticmethod
    def row(name="review", **values):
        return {"name": name, "linked_targets": [], "link_issues": {}, "link_integrity": "valid", "warnings": [], "bindings": [], **values}

    def profile(self, identity="pi", candidates=("pi", "omp"), overrides=(), scope="user", **values):
        inventory = self.inventory(runtimeProfiles={"candidates": [{"environmentId": item} for item in candidates], "launchOverrides": list(overrides)}, **values)
        with patch.object(setup_guide.shutil, "which", return_value="/usr/bin/node"):
            return self.features(inventory, identity, scope)[1]["Saved profile"]

    def features(self, inventory, identity, scope="user"):
        client = next(item for item in setup_guide.describe(inventory, scope)["clients"] if item["id"] == identity)
        return client, {feature["name"]: feature for feature in client["features"]}


class GuideTests(GuideSandbox):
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
        self.assertEqual(self.features(self.inventory(library=[self.row(bindings=[binding])]), "codex")[1]["Links"]["state"], "available")
        managed = self.row(bindings=[{**binding, "exposure": "managed"}], linked_targets=["codex"])
        links = self.features(self.inventory(library=[managed]), "codex")[1]["Links"]
        self.assertEqual((links["state"], links["detail"]), ("configured", "1 catalog skill is assigned to this client."))
        origin = self.features(self.inventory(library=[self.row(bindings=[{**binding, "exposure": "origin"}])]), "codex")[1]["Links"]
        self.assertIn("needs no link", origin["detail"])
        for state, configured, expected in (("off", True, "configured"), ("drift", True, "attention"), ("inherit", False, "inspect")):
            cells = [{"environmentId": "codex", "configuredState": state, "configured": configured}]
            native = self.features(self.inventory(nativeActivation={"cells": cells}), "codex")[1]["Native on/off"]
            self.assertEqual(native["state"], expected, state)

    def test_broken_links_need_attention_and_do_not_count(self):
        self.client("codex")
        managed = {"environment_id": "codex", "exposure": "managed"}
        broken = self.row("lint", bindings=[managed], link_issues={"codex": "Link is missing"}, link_integrity="needs attention")
        good = self.row(bindings=[managed], linked_targets=["codex"])
        for library, usable, text in (([broken], 0, "1 of 1"), ([good, broken], 1, "1 of 2")):
            client, features = self.features(self.inventory(library=library), "codex")
            self.assertEqual(client["links"], {"usable": usable, "broken": 1})
            self.assertEqual((features["Links"]["state"], features["Links"]["action"]), ("attention", "repair"))
            self.assertIn(text, features["Links"]["detail"])
        # A verified link to a client that is gone cannot complete the step.
        (self.bin / "codex").unlink()
        client, _ = self.features(self.inventory(library=[good]), "codex")
        self.assertEqual((client["group"], client["links"]), ("missing", {"usable": 0, "broken": 0}))

    def test_legacy_copies_do_not_count_as_linked_originals(self):
        self.client("codex")
        copy = self.row(mode="copy", bindings=[{"environment_id": "codex", "exposure": "legacy-copy"}])
        client, features = self.features(self.inventory(library=[copy]), "codex")
        self.assertEqual(client["links"], {"usable": 0, "broken": 0})
        self.assertEqual((features["Links"]["state"], features["Links"]["action"]), ("available", "link"))
        self.assertIn("1 legacy copy remains", features["Links"]["detail"])
        original = self.row("lint", mode="link", bindings=[{"environment_id": "codex", "exposure": "managed"}], linked_targets=["codex"])
        client, features = self.features(self.inventory(library=[copy, original]), "codex")
        self.assertEqual((client["links"], features["Links"]["state"]), ({"usable": 1, "broken": 0}, "configured"))
        self.assertTrue(features["Links"]["detail"].startswith("1 catalog skill is assigned"))
        self.assertIn("1 legacy copy remains", features["Links"]["detail"])
        copy["assignment_issues"] = {"codex": "Modified"}
        client, features = self.features(self.inventory(library=[copy]), "codex")
        self.assertEqual((client["links"], features["Links"]["action"]), ({"usable": 0, "broken": 1}, "repair"))

    def test_discovered_legacy_copies_are_named_apart_from_originals(self):
        managed, alias, original = self.home / "managed/review", self.home / "alias", self.home / "originals/review"
        for path in (managed, original):
            path.mkdir(parents=True)
        alias.symlink_to(managed.parent)
        paths = [str(path / "SKILL.md") for path in (managed, alias / "review", original)]
        inventory = self.inventory(skills=[{"path": path} for path in paths], deployments=[{"kind": "legacy-copy", "path": str(managed)}])
        self.assertEqual(setup_guide.describe(inventory)["legacyCopies"], paths[:2])
        managed.rmdir()
        managed.symlink_to(original)
        self.assertEqual(setup_guide.describe(inventory)["legacyCopies"], [])

    def test_originals_count_beside_a_broken_sibling_link(self):
        self.client("codex")
        origin = {"environment_id": "codex", "exposure": "origin"}
        sibling = {"claude": "Link is missing"}
        row = self.row(bindings=[origin], link_issues=sibling, link_integrity="needs attention")
        self.assertEqual(self.features(self.inventory(library=[row]), "codex")[0]["links"], {"usable": 1, "broken": 0})
        # A failed source check repeats one message for every assignment.
        row = self.row(bindings=[origin], link_issues=sibling, link_integrity="needs attention", warnings=["Link is missing"])
        self.assertEqual(self.features(self.inventory(library=[row]), "codex")[0]["links"], {"usable": 0, "broken": 1})

    def test_link_action_needs_a_supported_folder_in_this_scope(self):
        self.client("codex")
        t3 = InstanceSpec("t3-work", Client.T3, provider_instance="codex", execution_client=Client.CODEX, executable=self.bin / "codex")
        links = self.features(self.inventory([t3]), "t3-work")[1]["Links"]
        self.assertEqual((links["state"], links["action"]), ("unsupported", ""))
        self.assertIn("Link skills to Codex CLI", links["detail"])
        self.assertEqual(self.features(self.inventory(), "codex", "project")[1]["Links"]["action"], "")
        project = self.home / "project"
        project.mkdir()
        self.ctx = Context(self.home, self.ctx.config, self.ctx.data, project=project)
        self.assertEqual(self.features(self.inventory(), "codex", "project")[1]["Links"]["action"], "link")

    def test_profile_inspection_is_offered_only_where_it_can_succeed(self):
        for name in ("pi", "omp"):
            self.client(name)
        self.assertEqual(self.profile()["action"], "profile")
        self.assertIn("/skills", self.profile()["detail"])
        self.assertIn("/firstpick-skills", self.profile("omp")["detail"])
        named = InstanceSpec("pi-work", Client.PI, profile="work")
        rpc = InstanceSpec("pi-rpc", Client.PI, mode=Mode.RPC)
        store = InstanceSpec("pi-store", Client.PI, policy_store=self.home / "other.json")
        t3 = InstanceSpec("t3-work", Client.T3, provider_instance="pi", execution_client=Client.PI)
        cases = {
            "project": (self.profile(scope="project"), "Switch to user-wide"),
            "webui": (self.profile(candidates=("pi", "omp", "pi-webui")), "Pi WebUI"),
            "t3": (self.profile(instances=[t3]), "T3 Code (t3-work)"),
            "named sibling": (self.profile(instances=[named]), "Pi (pi-work)"),
            "named": (self.profile("pi-work", ("pi", "pi-work"), instances=[named]), "default local terminal profile"),
            "mode": (self.profile("pi-rpc", ("pi", "pi-rpc"), instances=[rpc]), "default local terminal profile"),
            "store": (self.profile("pi-store", ("pi", "pi-store"), instances=[store]), "default local terminal profile"),
            "omp profile": (self.profile("omp", environ={"OMP_PROFILE": "work"}), "default local terminal profile"),
            "override": (self.profile(overrides=["OMP_PROFILE"]), "OMP_PROFILE"),
        }
        for name, (feature, text) in cases.items():
            with self.subTest(name):
                self.assertEqual((feature["state"], feature["action"]), ("unsupported", ""))
                self.assertIn(text, feature["detail"])
        self.assertEqual(self.profile(instances=[store])["action"], "profile", "Another store has no shared consumers")

    def test_launch_overrides_come_from_the_running_process(self):
        with patch.dict(os.environ, {"OMP_PROFILE": "work"}):
            profiles = Bridge(self.ctx).handle({"action": "list"})["runtimeProfiles"]
        self.assertIn("OMP_PROFILE", profiles["launchOverrides"])

    def test_symlinked_folders_name_their_other_readers(self):
        for name in ("claude", "codex"):
            self.client(name)
        (self.home / ".agents/skills").mkdir(parents=True)
        (self.home / ".claude").mkdir()
        self.assertNotIn("Codex CLI (codex)", self.features(self.inventory(), "claude")[0]["shared"])
        (self.home / ".claude/skills").symlink_to(self.home / ".agents/skills")
        self.assertIn("Codex CLI (codex)", self.features(self.inventory(), "claude")[0]["shared"])

    def test_retained_profiles_get_guidance_that_fits_them(self):
        instances = [InstanceSpec("t3-work", Client.T3, provider_instance="codex", execution_client=Client.CODEX),
                     InstanceSpec("codex-far", Client.CODEX, host="lab"),
                     InstanceSpec("codex-own", Client.CODEX, executable=self.home / "own/codex")]
        for identity, text in (("t3-work", "runs Codex CLI"), ("codex-far", "another computer (lab)"), ("codex-own", str(self.home / "own/codex"))):
            install = self.features(self.inventory(instances), identity)[0]["install"]
            self.assertIn(text, install)
            self.assertNotIn("PATH", install)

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

    def test_preference_keeps_other_values_and_refuses_unrelated_files(self):
        path = self.ctx.config / "sync-agent-skills/setup.json"
        path.parent.mkdir(parents=True)
        path.write_text('{"other": [1], "autoOpen": true}')
        path.chmod(0o640)
        setup_guide.save_auto_open(self.ctx, False)
        self.assertEqual(json.loads(path.read_text()), {"other": [1], "autoOpen": False})
        self.assertEqual(path.stat().st_mode & 0o777, 0o640)
        for content in (b"my notes", b"[1]", b"\xff"):
            path.write_bytes(content)
            with self.assertRaisesRegex(SkillError, "was not saved"):
                setup_guide.save_auto_open(self.ctx, True)
            self.assertEqual(path.read_bytes(), content)
        self.assertEqual([item.name for item in path.parent.iterdir()], ["setup.json"])

    def test_preference_refuses_to_outgrow_the_reader(self):
        path = self.ctx.config / "sync-agent-skills/setup.json"
        target = self.home / "dotfiles/setup.json"
        for folder in (path.parent, target.parent):
            folder.mkdir(parents=True)
        path.symlink_to(target)
        limit = 64 * 1024
        saved = len(json.dumps({"pad": "", "autoOpen": False}) + "\n")
        full = json.dumps({"pad": ""})
        # The first file is itself at the limit, as in the reported failure.
        for content in (json.dumps({"pad": "x" * (limit - len(full))}), json.dumps({"pad": "x" * (limit - saved + 1)})):
            self.assertLessEqual(len(content), limit)
            target.write_text(content)
            target.chmod(0o640)
            before = target.stat()
            with self.assertRaisesRegex(SkillError, "was not saved.*65536 bytes"):
                setup_guide.save_auto_open(self.ctx, False)
            self.assertEqual(target.read_text(), content)
            self.assertEqual((target.stat().st_ino, target.stat().st_mtime_ns, target.stat().st_mode), (before.st_ino, before.st_mtime_ns, before.st_mode))
            self.assertTrue(setup_guide.auto_open(self.ctx))
        pad = "x" * (limit - saved)
        target.write_text(json.dumps({"pad": pad}))
        self.assertEqual(setup_guide.save_auto_open(self.ctx, False), {"autoOpen": False})
        self.assertEqual(target.stat().st_size, limit)
        self.assertEqual(json.loads(target.read_text()), {"pad": pad, "autoOpen": False})
        self.assertFalse(setup_guide.auto_open(self.ctx))
        self.assertTrue(path.is_symlink())
        self.assertEqual([item.name for item in target.parent.iterdir()], ["setup.json"])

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


class AssignmentTests(GuideSandbox):
    """Setup counts against a real catalog, before and after a change outside the app."""

    def setUp(self):
        super().setUp()
        environment = patch.dict(os.environ, {"PATH": str(self.bin)}, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        self.client("claude")
        self.root = self.home / ".claude/skills"
        self.source = self.skill(self.home / "sources/demo")
        storage.apply(catalog.initialize(self.ctx))

    def skill(self, folder, file="SKILL.md", text="Read the guide."):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / file).write_text(f"---\nname: demo\ndescription: A useful skill.\n---\n\n{text}\n")
        return folder

    def register(self, path, *clients):
        storage.apply(catalog.register(self.ctx, [path], list(clients or ["claude"])))
        return list(catalog.load(self.ctx)["sources"])

    def exposures(self):
        return {value["environment_id"]: value["exposure"] for value in catalog.load(self.ctx)["bindings"].values()}

    def check(self, usable, broken, identity="claude"):
        before = snapshot(self.home, links=True)
        inventory = manager.inventory(self.ctx)
        self.assertEqual(snapshot(self.home, links=True), before, "Inventory must not write")
        self.assertFalse(self.ran.exists())
        client, features = self.features(inventory, identity)
        self.assertEqual(client["links"], {"usable": usable, "broken": broken})
        self.assertEqual(features["Links"]["state"], "attention" if broken else "configured")
        return inventory["library"][0], features["Links"]

    def redirect(self, link, folder):
        folder.mkdir(parents=True, exist_ok=True)
        if link.is_symlink():
            link.unlink()
        link.symlink_to(folder)

    def test_original_stops_counting_when_the_client_folder_leads_elsewhere(self):
        self.root.parent.mkdir()
        first, second = self.home / "first", self.home / "second"
        self.redirect(self.root, first)
        ids = self.register(self.skill(first / "demo"))
        self.assertEqual(self.exposures(), {"claude": "origin"})
        self.check(1, 0)
        self.redirect(self.root, second)
        row, links = self.check(0, 1)
        self.assertIn("demo", links["detail"])
        self.assertEqual((row["link_issues"], row["link_integrity"]), ({}, "linked"), "Library keeps its own link status")
        self.assertTrue(catalog.recheck(self.ctx, ids).changes, "Recheck offers the missing link")
        storage.apply(catalog.recheck(self.ctx, ids))
        self.check(1, 0)

    def test_original_still_counts_after_an_equal_alias_is_recreated(self):
        self.root.parent.mkdir()
        first, alias = self.home / "first", self.home / "alias"
        self.redirect(self.root, first)
        self.register(self.skill(first / "demo"))
        self.redirect(alias, first)
        self.redirect(self.root, alias)
        self.check(1, 0)

    def test_standalone_original_counts_only_in_its_native_folder(self):
        self.client("pi")
        root = self.home / ".pi/agent/skills"
        root.parent.mkdir(parents=True)
        first = self.home / "first"
        self.redirect(root, first)
        self.register(self.skill(first, "demo.md") / "demo.md", "pi")
        self.assertEqual(self.exposures(), {"pi": "origin"})
        self.check(1, 0, "pi")
        self.redirect(root, self.home / "second")
        self.check(0, 1, "pi")

    def test_borrowed_copy_stops_counting_when_its_contents_change(self):
        copy = self.skill(self.root / "demo")
        ids = self.register(self.source)
        self.assertEqual(self.exposures(), {"claude": "borrowed"})
        self.check(1, 0)
        self.skill(copy, text="Something unrelated.")
        self.check(0, 1)
        with self.assertRaisesRegex(SkillError, "Unowned destination collision"):
            catalog.recheck(self.ctx, ids)
        self.skill(copy)
        self.check(1, 0)
        (copy / "extra.txt").write_text("not in the original")
        self.check(0, 1)
        self.assertFalse(catalog.load(self.ctx)["deployments"], "A borrowed entry stays unowned")

    def test_borrowed_link_must_lead_to_the_original(self):
        self.root.mkdir(parents=True)
        link = self.root / "demo"
        link.symlink_to(self.source)
        self.register(self.source)
        self.assertEqual(self.exposures(), {"claude": "borrowed"})
        self.check(1, 0)
        for target in (self.skill(self.home / "other/demo"), self.home / "missing", link):
            link.unlink()
            link.symlink_to(target)
            self.check(0, 1)
        link.unlink()
        self.check(0, 1)

    def test_borrowed_copy_with_a_dangling_definition_does_not_count(self):
        # The same relative link text resolves beside the original only.
        self.skill(self.home / "sources", "shared.md")
        source, copy = self.home / "sources/linked", self.root / "demo"
        for folder in (source, copy):
            folder.mkdir(parents=True)
            (folder / "SKILL.md").symlink_to("../shared.md")
        self.skill(self.root, "shared.md")
        self.register(source)
        self.assertEqual(self.exposures(), {"claude": "borrowed"})
        self.check(1, 0)
        self.skill(self.root, "shared.md", "Something unrelated.")
        self.check(0, 1)
        (self.root / "shared.md").unlink()
        self.check(0, 1)

    def test_managed_link_must_be_in_the_folder_the_client_uses_now(self):
        self.register(self.source)
        self.assertEqual(self.exposures(), {"claude": "managed"})
        self.check(1, 0)
        with patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.home / "work")}):
            row, _ = self.check(0, 1)
        self.assertEqual(row["linked_targets"], ["claude"])
        self.check(1, 0)

    def test_failed_original_is_not_described_as_unmarked(self):
        self.register(self.skill(self.root / "demo"))
        (self.root / "demo/SKILL.md").unlink()
        row, links = self.check(0, 1)
        self.assertEqual(row["link_integrity"], "needs attention")
        self.assertNotIn("does not mark", links["detail"])

    def test_missing_client_folders_are_not_inspected(self):
        self.skill(self.root / "demo")
        self.register(self.source)
        (self.bin / "claude").unlink()
        with patch.object(catalog, "_verify_assignment", side_effect=AssertionError("inspected")):
            client, _ = self.features(manager.inventory(self.ctx), "claude")
        self.assertEqual((client["group"], client["links"]), ("missing", {"usable": 0, "broken": 0}))


if __name__ == "__main__":
    unittest.main()
