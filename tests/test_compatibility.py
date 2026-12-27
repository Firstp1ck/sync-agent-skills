import os
from unittest.mock import patch

from test_catalog_v2 import CatalogSandbox
from omarchy_skills import catalog
from omarchy_skills.common import snapshot
from omarchy_skills.gui import Bridge
from omarchy_skills.skills import discover


class CompatibilityTests(CatalogSandbox):
    def notes(self, body="", extra=""):
        self.skill(self.source, extra=extra)
        entry = self.source / "SKILL.md"
        entry.write_text(entry.read_text() + body)
        before = snapshot(self.home, links=True)
        result = catalog.register(self.ctx, [self.source]).preview()
        self.assertEqual(snapshot(self.home, links=True), before)
        return result["catalogSources"][0]["notes"]

    def test_manual_request_and_codex_policy(self):
        agents = self.source / "agents"
        agents.mkdir()
        policy = agents / "openai.yaml"
        policy.write_text("policy:\n  allow_implicit_invocation: false\n")
        notes = self.notes(extra="disable-model-invocation: true\nargument-hint: name\n")
        manual = next(note for note in notes if "disable-model-invocation" in note)
        self.assertIn("Claude Code", manual)
        self.assertIn("Cursor", manual)
        self.assertIn("Pi", manual)
        self.assertIn("OMP", manual)
        self.assertIn("OpenCode V2", manual)
        self.assertIn("Gemini CLI", manual)
        self.assertIn("Antigravity", manual)
        self.assertIn("Other tools may ignore argument-hint.", notes)
        self.assertEqual(sum("disable-model-invocation" in note for note in notes), 1)
        self.assertIn("Codex · Manual only in agents/openai.yaml (allow_implicit_invocation: false).", notes)

    def test_catalog_groups_available_items_and_keeps_problems_first(self):
        (self.home / "modules").mkdir()
        (self.home / "guide.md").touch()
        self.notes("~/modules/ ~/guide.md ~/absent", "compatibility: Needs a GPU\n")
        row = catalog.register(self.ctx, [self.source]).preview()["catalogSources"][0]
        self.assertEqual(row["overview"], [
            {"label": "Missing", "items": ["~/absent"], "attention": True},
            {"label": "Available", "items": ["modules/", "guide.md"], "attention": False},
        ])
        self.assertEqual(row["otherNotes"], ["Declared compatibility: Needs a GPU"])

    def test_missing_conflicting_and_ambiguous_policies(self):
        extra = "disable-model-invocation: true\nmetadata:\n  opencode/autoinvoke: true\n"
        notes = self.notes(extra=extra)
        self.assertIn("Automatic selection allowed by opencode", " ".join(notes))
        self.assertIn("No manual-only setting", " ".join(notes))
        agents = self.source / "agents"
        agents.mkdir()
        for value, status in (("true", "Automatic"), ('"false"', "Unverified"),
                              ("false, allow_implicit_invocation: true", "Unverified"), ("[", "Unverified")):
            with self.subTest(value=value):
                (agents / "openai.yaml").write_text("policy: {allow_implicit_invocation: " + value + "}")
                self.assertIn("Codex · " + status, " ".join(self.notes(extra=extra)))

    def test_local_paths_visible_even_when_all_readable(self):
        (self.home / "modules").mkdir()
        (self.home / "my guide.md").touch()
        body = "Read `~/modules/`, then `~/my guide.md`. See ~/modules/ again."
        notes = self.notes(body)
        self.assertEqual(notes, ["Available here · Folder ~/modules/", "Available here · File ~/my guide.md"])
        (self.home / "my guide.md").unlink()
        info = Bridge(self.ctx).handle({"action": "validate", "path": str(self.source)})["validation"]
        self.assertIn("Missing here · ~/my guide.md", info["warnings"])
        self.assertIn("Available here · Folder ~/modules/", info["warnings"])

    def test_unresolved_references_and_tools_do_not_run_or_expose_values(self):
        tool = self.home / "pi"
        tool.write_text("#!/bin/sh\ntouch " + str(self.home / "ran") + "\n")
        tool.chmod(0o755)
        with patch.dict(os.environ, {"PATH": str(self.home), "PI_KEY": "private"}):
            notes = self.notes("Use pi install, archwiki_search, $PI_KEY, ${CODEX_HOME} and ~/src/*.")
        joined = " ".join(notes)
        for phrase in ("Available on PATH · pi", "Client tool unverified · archwiki_search",
                       "Set here · $PI_KEY", "Unset here · ${CODEX_HOME}", "Unchecked · ~/src/*"):
            self.assertIn(phrase, joined)
        self.assertNotIn("private", joined)
        self.assertFalse((self.home / "ran").exists())

    def test_reference_checks_are_bounded_and_only_on_request(self):
        body = " ".join("~/reference-" + str(i) for i in range(100))
        notes = self.notes(body)
        self.assertIn("more references", notes[-1])
        with patch("omarchy_skills.compatibility.os.access", side_effect=AssertionError):
            discover(self.ctx, [self.source])

    def test_linked_policy_and_outside_paths_stay_unverified(self):
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "openai.yaml").write_text("policy: {allow_implicit_invocation: false}")
        (self.source / "agents").symlink_to(outside)
        (self.home / "linked").symlink_to(outside)
        notes = self.notes("~/linked/openai.yaml ~/../outside/openai.yaml", "disable-model-invocation: true\n")
        self.assertIn("Codex · Unverified", " ".join(notes))
        self.assertIn("Unchecked · ~/linked/openai.yaml", notes)
        self.assertIn("Unchecked · ~/../outside/openai.yaml", notes)

    def test_inaccessible_and_missing_are_distinct(self):
        (self.home / "present").touch()
        with patch("omarchy_skills.compatibility.os.access", return_value=False):
            notes = self.notes("~/present ~/absent `git diff`")
        self.assertIn("Inaccessible here · ~/present", notes)
        self.assertIn("Missing here · ~/absent", notes)
        self.assertIn("Missing on PATH · git", notes)
