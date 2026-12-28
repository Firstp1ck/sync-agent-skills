import json
import os
from unittest.mock import patch

from test_catalog_v2 import CatalogSandbox
from omarchy_skills import catalog
from omarchy_skills.common import snapshot
from omarchy_skills.gui import Bridge
from omarchy_skills.skills import discover


class CompatibilityTests(CatalogSandbox):
    def test_catalog_filters_use_exact_references_and_distinguish_manual_from_other_notes(self):
        for folder in ("one", "two"):
            (self.home / folder).mkdir()
            (self.home / folder / "guide.md").touch()
        self.notes("Read ~/one/guide.md ~/two/guide.md ~/absent ~/absent and `git diff`.",
                   "disable-model-invocation: true\nmetadata:\n  opencode/autoinvoke: true\n")
        row = catalog.register(self.ctx, [self.source]).preview()["catalogSources"][0]
        self.assertTrue(row["manualUse"])
        self.assertEqual(row["otherNotes"], [])
        refs = [group for group in row["details"] if "referenceState" in group]
        self.assertEqual([item for group in refs for item in group["items"]],
                         ["~/one/guide.md", "~/two/guide.md", "~/absent", "git"])
        self.assertEqual({group["referenceState"] for group in refs}, {"Available", "Missing"})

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
                       "Configured · $PI_KEY", "Unknown · ${CODEX_HOME}", "Unchecked · ~/src/*"):
            self.assertIn(phrase, joined)
        self.assertNotIn("private", joined)
        self.assertFalse((self.home / "ran").exists())

    def test_variable_filters_keep_exact_names_and_hide_values(self):
        with patch.dict(os.environ, {"PI_KEY": "private"}):
            self.notes("Use $PI_KEY and $CLAUDE_EXAMPLE.\n"
                       "Required: `$CODEX_TOKEN`\n"
                       "Run `echo ${PI_MODE:-quiet}`.")
            row = catalog.register(self.ctx, [self.source]).preview()["catalogSources"][0]
        self.assertEqual({group["referenceState"]: group["items"] for group in row["details"]}, {
            "Configured": ["$PI_KEY"], "Unknown": ["$CLAUDE_EXAMPLE"],
            "Missing": ["$CODEX_TOKEN"], "Using default": ["${PI_MODE}"],
        })
        self.assertEqual({group["label"] for group in row["overview"] if group["attention"]},
                         {"Unknown", "Missing"})
        self.assertNotIn("private", json.dumps(row))
        self.assertNotIn("quiet", json.dumps(row))
        self.assertEqual(row["otherNotes"], [])

    def test_documented_pi_fallbacks_are_specific_to_the_skill(self):
        (self.home / ".pi/agent").mkdir(parents=True)
        for text in ("In Pi, `$PI_CODING_AGENT_DIR` or `~/.pi/agent/`; ask if unknown.",
                     "Default: in Pi, `~/.pi/agent/drafts/skills/<name>` (or `$PI_CODING_AGENT_DIR/drafts/skills/<name>`)."):
            self.assertIn("Using default · $PI_CODING_AGENT_DIR → ~/.pi/agent/", self.notes(text))
        self.assertIn("Using default · $PI_AGENT_DIR → patch-md state directory", self.notes(
            "Store in `$PI_AGENT_DIR/patch-state` if set; otherwise the OS user state directory."))
        self.assertIn("Using default · $CLAUDE_ROOT → ~/.pi/agent/", self.notes(
            "`$CLAUDE_ROOT` defaults to `~/.pi/agent/`."))
        self.assertIn("Unknown · $PI_CODING_AGENT_DIR", self.notes("Example: $PI_CODING_AGENT_DIR"))
        (self.home / ".pi/agent").rmdir()
        notes = self.notes("Use `$PI_CODING_AGENT_DIR` or `~/.pi/agent/`.")
        self.assertIn("Unknown · $PI_CODING_AGENT_DIR", notes)
        self.assertIn("Missing here · ~/.pi/agent/", notes)

    def test_ambiguous_or_conditional_variable_instructions_stay_unknown(self):
        for text in ("$PI_MODE is required only on Linux.", "`$PI_MODE` is optional.",
                     "Required: $PI_MODE\nUse ${PI_MODE:-quiet}.", "$PI_MODE is not required.",
                     "On Linux, $PI_MODE is required.", "Use $PI_MODE or $PI_OTHER."):
            self.assertIn("Unknown · $PI_MODE", self.notes(text))
        self.assertIn("Missing · ${PI_MODE}", self.notes("Use ${PI_MODE:?choose a mode}"))
        self.assertIn("Missing · $PI_MODE", self.notes("$PI_MODE is required."))
        self.assertIn("Unknown · ${PI_MODE}", self.notes("Use ${PI_MODE:-$OTHER}"))
        with patch.dict(os.environ, {"PI_MODE": ""}):
            self.assertIn("Missing · ${PI_MODE}", self.notes("Use ${PI_MODE:?required}"))
            self.assertIn("Using default · ${PI_MODE} → Shell fallback", self.notes("${PI_MODE:-quiet}"))
            self.assertIn("Configured · ${PI_MODE}", self.notes("${PI_MODE-quiet}"))

    def test_reference_checks_are_bounded_and_only_on_request(self):
        body = " ".join("~/reference-" + str(i) for i in range(100))
        notes = self.notes(body)
        self.assertIn("more references", notes[-1])
        with patch("omarchy_skills.compatibility.os.access", side_effect=AssertionError):
            discover(self.ctx, [self.source])

    def test_long_references_remain_filterable_when_the_visible_parts_match(self):
        paths = ["~/" + "a" * 240 + letter + "/guide.md" for letter in "ab"]
        self.notes(" ".join(paths + paths))
        row = catalog.register(self.ctx, [self.source]).preview()["catalogSources"][0]
        group, = row["details"]
        self.assertEqual(group["referenceState"], "Unchecked")
        self.assertEqual(len(set(group["items"])), 2)
        self.assertEqual(group["items"], row["overview"][0]["items"])
        self.assertTrue(all(len(label) <= 240 for label in group["items"]))

    def test_filter_data_fits_desktop_reply_for_large_unicode_batch(self):
        # Each non-BMP character expands to a surrogate pair on the JSON wire.
        # Keep every component below the filesystem's 255-byte name limit.
        prefix = "~/" + ("\U00010400" * 57 + "/") * 4
        paths = []
        for i in range(170):
            name = f"skill-{i}"
            folder = self.skill(self.home / name, name)
            with (folder / "SKILL.md").open("a") as entry:
                for j in range(16):
                    entry.write(f"\n{prefix}{i:03}-{j:02}")
            paths.append(folder)
        preview = catalog.register(self.ctx, paths).preview()
        for row in preview["catalogSources"]:
            self.assertEqual(len(row["details"][0]["items"]), 16)
        response = json.dumps({"id": 1, "result": {"preview": preview}}, ensure_ascii=True, separators=(",", ":"))
        self.assertLess(len(response), 32 * 1024 * 1024)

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
