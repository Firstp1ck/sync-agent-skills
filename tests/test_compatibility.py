import io
import json
import os
from pathlib import Path
from unittest.mock import patch

from test_catalog_v2 import CatalogSandbox
from omarchy_skills import catalog
from omarchy_skills.common import snapshot
from omarchy_skills.gui import Bridge, serve
from omarchy_skills.skills import discover, inspect_source


class CompatibilityTests(CatalogSandbox):
    def test_details_use_the_original_policy_directory_during_a_rename(self):
        from omarchy_skills import compatibility
        agents = self.source / "agents"
        agents.mkdir()
        (agents / "openai.yaml").write_text("policy: {allow_implicit_invocation: false}")
        separate = self.home / "separate"
        separate.mkdir()
        (separate / "openai.yaml").write_text("policy: {allow_implicit_invocation: true}")
        read = compatibility.read_bytes

        def change_folder(*args, **kwargs):
            agents.rename(self.source / "original")
            agents.symlink_to(separate)
            return read(*args, **kwargs)

        with patch.object(compatibility, "read_bytes", side_effect=change_folder):
            self.assertIn("Manual only in agents", compatibility.codex_note(self.source).detail)

    def test_discovery_details_check_manual_policy_on_demand_without_following_links(self):
        self.notes(extra="disable-model-invocation: true\n")
        bridge = Bridge(self.ctx)
        self.addCleanup(bridge.close)
        row = bridge.handle({"action": "list", "sources": [str(self.source)]})["skills"][0]
        self.assertTrue(row["referencesPending"])
        request = {"action": "references", "path": row["path"], "manualPolicy": row["manualPolicyPending"]}
        self.assertIn("No manual-only setting", bridge.handle(request)["referenceNotes"][0])
        agents = self.source / "agents"
        agents.mkdir()
        policy = agents / "openai.yaml"
        policy.write_text("policy:\n  allow_implicit_invocation: false\n")
        self.assertIn("Manual only in agents", bridge.handle(request)["referenceNotes"][0])
        agents.rename(self.home / "elsewhere")
        agents.symlink_to(self.home / "elsewhere")
        self.assertIn("Unverified", bridge.handle(request)["referenceNotes"][0])

    def test_markdown_about_client_fields_is_not_an_execution_rule(self):
        notes = self.notes("This skill needs no allowed-tools: declaration.\nExample: `context: fork`")
        self.assertFalse(any("receiving client" in message for message in notes))
        linked = inspect_source(self.source, ["pi"])
        self.assertFalse(any("Claude-specific" in message for message in linked.warnings))

    def test_equal_reference_messages_are_each_covered_once(self):
        (self.home / "file").touch()
        self.notes("Use `${CODEX_HOME:-$HOME/file}` or `~/file`.")
        bridge = Bridge(self.ctx)
        self.addCleanup(bridge.close)
        result = bridge.handle({"action": "references", "path": str(self.source)})
        matched = [topic for topic in result["referenceTopics"] if topic["label"] == "Available here"]
        self.assertEqual([item["index"] for item in matched], [0, 1])

    def test_note_topics_preserve_messages_and_keep_informational_items_separate(self):
        self.notes("", "compatibility: Needs Python\nargument-hint: path\ncontext: fork\nallowed-tools: Read\n")
        entry = self.source / "SKILL.md"
        entry.write_text(entry.read_text().split("# Instructions")[0])
        (self.source / "resource").symlink_to(self.home / "unavailable")
        row, = catalog.register(self.ctx, [self.source]).preview()["catalogSources"]
        topics = {topic["label"]: topic for topic in row["warningTopics"]}
        self.assertEqual(set(topics), {"Instructions", "Execution rules", "Client fields", "Compatibility", "Resource links"})
        self.assertEqual({key for key, item in topics.items() if item["attention"]},
                         {"Instructions", "Execution rules", "Resource links"})
        self.assertEqual(topics["Client fields"]["summary"], "argument-hint, context")
        self.assertEqual(row["notes"][topics["Compatibility"]["index"]], "Declared compatibility: Needs Python")
        self.assertEqual(len(row["notes"]), len(topics))

    def test_pi_tool_evidence_is_local_lazy_and_refreshed_per_preview(self):
        root = self.ctx.pi / "extensions"
        root.mkdir(parents=True)
        package = self.home / "my-extension"
        package.mkdir()
        (root / "wiki").symlink_to(package)
        file = package / "index.ts"
        file.write_text('pi.registerTool({name: "archwiki_search", execute: neverRun});\n')
        (root / "questions.js").write_text('pi.registerTool<T>({\n  name: "questionnaire", execute: neverRun});')
        external = self.root / "external.js"
        external.write_text('pi.registerTool({name: "hyprwiki_read"});')
        (root / "outside.js").symlink_to(external)
        self.notes("Use archwiki_search, hyprwiki_read and questionnaire.")
        second = self.skill(self.home / "also", "also")
        with (second / "SKILL.md").open("a") as stream:
            stream.write("Use archwiki_search.")
        from omarchy_skills.compatibility import PiToolIndex
        scans = []
        scan = PiToolIndex._scan
        with patch.object(PiToolIndex, "_scan", lambda obj: scans.append(obj.root) or scan(obj)):
            discover(self.ctx, [self.source])
            self.assertEqual(scans, [])
            rows = catalog.register(self.ctx, [self.source, second]).preview()["catalogSources"]
            self.assertEqual(scans, [root])
        groups = {group["referenceState"]: group for group in rows[0]["details"]}
        self.assertEqual(groups["Unverified"]["items"], ["hyprwiki_read"])
        self.assertEqual(groups["Pi source match"]["items"], ["archwiki_search", "questionnaire"])
        self.assertIn("wiki/index.ts", groups["Pi source match"]["displayItems"][0])
        self.assertNotIn("neverRun", json.dumps(rows))
        file.write_text('// pi.registerTool({name: "archwiki_search"});')
        again = catalog.register(self.ctx, [second]).preview()["catalogSources"][0]
        self.assertEqual(again["details"][0]["referenceState"], "Unverified")

    def test_pi_source_matching_respects_custom_roots_and_skips_outside_home(self):
        from dataclasses import replace
        for base in (self.root / "external", self.home / "local"):
            root = base / "extensions"
            root.mkdir(parents=True)
            (root / "test.ts").write_text('pi.registerTool({name: "questionnaire"});')
            self.notes("Use questionnaire.")
            ctx = replace(self.ctx, pi_agent=base)
            bridge = Bridge(ctx)
            self.addCleanup(bridge.close)
            result = bridge.handle({"action": "references", "path": str(self.source)})
            self.assertEqual("test.ts" in str(result), base.is_relative_to(self.home))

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

    def test_templates_check_the_fixed_directory_only(self):
        (self.home / "jobs").mkdir()
        (self.home / "file").touch()
        notes = self.notes("`~/jobs/<cwd basename>/<id>/` `~/absent/<id>.md` ~/file/*")
        self.assertIn("Base folder found · ~/jobs/<cwd basename>/<id>/", notes)
        self.assertIn("Base folder missing · ~/absent/<id>.md", notes)
        self.assertIn("Expected a folder · ~/file/*", notes)

    def test_terminal_directory_link_can_be_checked_without_probing_children(self):
        target = self.root / "other-drive"
        target.mkdir()
        (self.home / "archive").symlink_to(target)
        (self.root / "drive").symlink_to(target)
        (self.home / "relative").symlink_to("../drive")
        (self.home / "broken").symlink_to(self.root / "gone")
        notes = self.notes("~/archive ~/broken ~/archive/private ~/relative")
        self.assertIn("Available here · Linked folder ~/archive", notes)
        self.assertIn("Available here · Linked folder ~/relative", notes)
        self.assertIn("Missing here · ~/broken", notes)
        self.assertIn("Outside home · ~/archive/private", notes)
        self.assertNotIn(str(target), " ".join(notes))

    def test_home_defaults_check_active_path_and_keep_override_private(self):
        for folder in (".codex/skills", ".config/hypr", "custom/skills"):
            (self.home / folder).mkdir(parents=True)
        body = 'ls "${XDG_CONFIG_HOME:-$HOME/.config}/hypr/" "${CODEX_HOME:-$HOME/.codex}/skills"'
        notes = self.notes(body)
        self.assertIn("Available here · Folder ~/.config/hypr/", notes)
        self.assertIn("Available here · Folder ~/.codex/skills", notes)
        self.assertIn("Using default · ${CODEX_HOME} → ~/.codex", notes)
        self.assertNotIn("Unknown", " ".join(notes))
        with patch.dict(os.environ, {"CODEX_HOME": str(self.home / "custom")}):
            notes = self.notes(body)
            self.assertIn("Configured · ${CODEX_HOME}", notes)
            self.assertIn("Available here · Folder ${CODEX_HOME}/skills", notes)
            self.assertNotIn("custom", " ".join(notes))
            self.assertNotIn(".codex", " ".join(notes))

    def test_quoted_default_keeps_spaces_and_literal_punctuation(self):
        (self.home / ".codex").mkdir()
        for name in ("My Skills", "File.", "File:", "A, B"):
            (self.home / ".codex" / name).touch()
            notes = self.notes('ls "${CODEX_HOME:-$HOME/.codex}/' + name + '"')
            self.assertIn("Available here · File ~/.codex/" + name, notes)
        base = self.home / "My Skills:"
        base.mkdir()
        (base / "File.").touch()
        notes = self.notes('ls "${CODEX_HOME:-$HOME/My Skills:}/File."')
        self.assertIn("Available here · File ~/My Skills:/File.", notes)
        self.assertIn("Using default · ${CODEX_HOME} → ~/My Skills:", notes)

    def test_quoted_default_accepts_literal_shell_punctuation(self):
        base = self.home / "Config+Files & Notes;"
        base.mkdir()
        (base / "File.").touch()
        notes = self.notes('ls "${CODEX_HOME:-$HOME/Config+Files & Notes;}/File."')
        self.assertIn("Available here · File ~/Config+Files & Notes;/File.", notes)

    def test_concatenated_literal_does_not_hide_later_paths(self):
        (self.home / "real").touch()
        notes = self.notes("""printf '%s' prefix'"${CODEX_HOME:-$HOME/.codex}/sample' ~/real 'trailing"'""")
        self.assertEqual(notes, ["Unknown · ${CODEX_HOME}", "Available here · File ~/real"])

    def test_default_filter_keeps_source_spelling_with_and_without_override(self):
        default = "${XDG_CONFIG_HOME:-$HOME/.config}/hypr"
        literal = "~/.config/hypr"
        (self.home / ".config/hypr").mkdir(parents=True)
        for value in ("", str(self.home / ".config")):
            with patch.dict(os.environ, {"XDG_CONFIG_HOME": value}):
                self.notes(f'ls "{default}" {literal}')
                row, = catalog.register(self.ctx, [self.source]).preview()["catalogSources"]
                refs = [item for group in row["details"] if group.get("referenceState") == "Available"
                        for item in group["items"]]
                self.assertEqual(refs, [default, literal])

    def test_shell_defaults_do_not_probe_literal_examples_or_external_overrides(self):
        example = "${CODEX_HOME:-$HOME/.codex}/skills"
        self.assertEqual(self.notes("echo '" + example + "'"), ["Unknown · ${CODEX_HOME}"])
        (self.home / "real").touch()
        notes = self.notes("""printf '%s' '"${CODEX_HOME:-$HOME/.codex}/sample' ~/real 'trailing"'""")
        self.assertEqual(notes, ["Unknown · ${CODEX_HOME}", "Available here · File ~/real"])
        with patch.dict(os.environ, {"CODEX_HOME": str(self.root / "private")}):
            notes = self.notes(example)
            self.assertIn("Outside home · ${CODEX_HOME}/skills", notes)
            self.assertNotIn("private", " ".join(notes))

    def test_external_link_checks_reject_files_and_do_not_inspect_descendants(self):
        target = self.root / "external"
        target.mkdir()
        (target / "entry").touch()
        (self.home / "link").symlink_to(target)
        (self.home / "file-link").symlink_to(target / "entry")
        notes = self.notes("~/link/entry ~/link/<id> ~/file-link")
        self.assertEqual(notes, ["Outside home · ~/link/entry", "Outside home · ~/link/<id>",
                                 "Outside home · ~/file-link"])

    def test_link_descendants_stop_before_any_external_metadata_lookup(self):
        external = self.root / "external"
        external.mkdir()
        (external / "back").symlink_to(self.home)
        (self.home / "gone").symlink_to(external / "missing")
        (self.home / "via").symlink_to(external / "back")
        (self.home / "local").symlink_to("via")
        (self.home / "relative").symlink_to("../external/back")
        (self.home / "file").touch()

        def guard(original):
            def guarded(path, *args, **kwargs):
                if not isinstance(path, int):
                    self.assertFalse(Path(path).is_relative_to(external), path)
                return original(path, *args, **kwargs)
            return guarded

        paths = ["~/gone/file", "~/gone/<id>", "~/via/file", "~/local/file", "~/relative/file"]
        with patch.object(os, "lstat", guard(os.lstat)), patch.object(os, "stat", guard(os.stat)):
            self.assertEqual(self.notes(" ".join(paths)), ["Outside home · " + p for p in paths])
            self.assertIn("Outside home · ~/via/file", self.notes('ls "${CODEX_HOME:-$HOME/via}/file"'))
        self.assertEqual(self.notes("~/via"), ["Outside home · ~/via"])

    def test_link_target_directory_marker_is_preserved(self):
        (self.home / "file").touch()
        for name, target in (("slash", "file/"), ("dot", "file/.")):
            os.symlink(target, self.home / name)
            self.assertEqual(self.notes("~/" + name), ["Missing here · ~/" + name])

    def test_terminal_directory_alias_can_end_with_a_slash(self):
        target = self.root / "drive"
        target.mkdir()
        (self.home / "drive").symlink_to(target)
        os.symlink("drive/", self.home / "alias")
        self.assertEqual(self.notes("~/alias"), ["Available here · Linked folder ~/alias"])

    def test_terminal_alias_cannot_return_through_home_and_leave_again(self):
        external = self.root / "drive"
        external.mkdir()
        (external / "back").symlink_to(self.home)
        (self.home / "exit").symlink_to(external)
        (self.home / "alias").symlink_to(external / "back/exit")
        self.assertEqual(self.notes("~/alias"), ["Outside home · ~/alias"])

    def test_details_check_references_on_demand_for_discovery_and_library(self):
        self.notes("Read ~/available.txt or ~/missing.txt")
        self.register()
        bridge = Bridge(self.ctx)
        self.addCleanup(bridge.close)
        listing = bridge.handle({"action": "list", "sources": [str(self.source)]})
        (self.home / "available.txt").touch()
        for row in (listing["skills"][0], listing["library"][0]):
            self.assertTrue(row["referencesPending"])
            self.assertNotIn("Unchecked", " ".join(row["warnings"]))
            result = bridge.handle({"action": "references", "path": row.get("path") or row["source"]})
            self.assertIn("Available here · File ~/available.txt", result["referenceNotes"])
            self.assertIn("Missing here · ~/missing.txt", result["referenceNotes"])

    def test_unresolved_references_and_tools_do_not_run_or_expose_values(self):
        tool = self.home / "pi"
        tool.write_text("#!/bin/sh\ntouch " + str(self.home / "ran") + "\n")
        tool.chmod(0o755)
        with patch.dict(os.environ, {"PATH": str(self.home), "PI_KEY": "private"}):
            notes = self.notes("Use pi install, archwiki_search, $PI_KEY, ${CODEX_HOME} and ~/src/*.")
        joined = " ".join(notes)
        for phrase in ("Available on PATH · pi", "Client tool unverified · archwiki_search",
                       "Configured · $PI_KEY", "Unknown · ${CODEX_HOME}", "Base folder missing · ~/src/*"):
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

    def _registration_batch(self, instructions):
        paths = []
        for i in range(1000):
            folder = self.home / f"source-{i}"
            folder.mkdir()
            (folder / "SKILL.md").write_text(
                f"---\nname: skill-{i}\ndescription: Sample.\n---\n{instructions}\n")
            paths.append(folder)
        return paths

    def test_shared_defaults_fit_desktop_reply_at_registration_limit(self):
        fallback = "~/" + ("\U00010400" * 43 + "/") * 3
        (self.home / fallback[2:]).mkdir(parents=True)
        variables = [f"$PI_MODE_{i}" for i in range(15)]
        instructions = "\n".join(f"`{var}` defaults to `{fallback}`." for var in variables)
        paths = self._registration_batch(instructions)
        preview = catalog.register(self.ctx, paths).preview()
        self.assertEqual(len(preview["catalogSources"]), 1000)
        reply = json.dumps({"id": 1, "result": {"preview": preview}}, ensure_ascii=True, separators=(",", ":"))
        self.assertLess(len(reply), 32 * 1024 * 1024)
        for row in preview["catalogSources"]:
            group, = [g for g in row["details"] if g.get("referenceState") == "Using default"]
            self.assertEqual(group["items"], variables)
            self.assertEqual(" ".join(group["displayItems"]).count(fallback), 1)

    def test_distinct_unicode_defaults_fit_the_desktop_wire_format(self):
        prefix = "~/" + ("\U00010400" * 43 + "/") * 3
        fallbacks = [f"{prefix}{i}/" for i in range(8)]
        for fallback in fallbacks:
            (self.home / fallback[2:]).mkdir(parents=True)
        body = "\n".join(f"`$PI_MODE_{i}` defaults to `{path}`." for i, path in enumerate(fallbacks))
        paths = [str(path) for path in self._registration_batch(body)]
        bridge = Bridge(self.ctx)
        self.addCleanup(bridge.close)
        request = {"id": 1, "action": "preview", "operation": "register", "paths": paths}
        output = io.StringIO()
        serve(bridge, io.BytesIO(json.dumps(request).encode()), output)
        wire = output.getvalue().encode("utf-8")
        self.assertLess(len(wire), 32 * 1024 * 1024)
        sources = json.loads(wire)["result"]["preview"]["catalogSources"]
        self.assertEqual(len(sources), 1000)
        for path in fallbacks:
            self.assertIn(path, "\n".join(sources[-1]["notes"]))

    def test_markdown_quotes_do_not_change_shell_requirements(self):
        for prefix in ("It's optional. Run ", "The users' steps include ", "Use "):
            self.assertIn("Using default · ${PI_MODE} → Shell fallback",
                          self.notes(prefix + "`echo ${PI_MODE:-quiet}`."))
            self.assertIn("Missing · ${PI_MODE}", self.notes(prefix + "`echo ${PI_MODE:?required}`."))
        for fence in ("```", "~~~", ""):
            self.assertIn("Unknown · ${PI_MODE}", self.notes(
                fence + "\necho 'prefix\n${PI_MODE:?required}'\n" + fence))

    def test_literal_and_conditional_shell_references_are_not_requirements(self):
        required = "${PI_FALLBACK:?required}"
        with patch.dict(os.environ, {"PI_MODE": "already set"}):
            for text in ("echo '${PI_FALLBACK:?required}'", "echo \\" + required,
                         "echo ${PI_MODE:-" + required + "}",
                         "echo ${PI_MODE:-" + "a" * 200 + required + "}"):
                with self.subTest(text=text):
                    self.assertIn("Unknown · ${PI_FALLBACK}", self.notes(text))
            self.assertIn("Missing · ${PI_FALLBACK}", self.notes('echo "' + required + '"'))

    def test_reference_limit_does_not_hide_conflicting_variable_evidence(self):
        for n in (15, 16, 100):
            paths = " ".join(f"~/item-{i}" for i in range(n))
            for first, last in (("${PI_MODE:?required}", "${PI_MODE:-quiet}"),
                                ("${PI_MODE:-quiet}", "${PI_MODE:?required}")):
                notes = self.notes(f"{first} {paths} {last}")
                self.assertIn("Unknown · ${PI_MODE}", notes)
                self.assertEqual(len(notes), 16 + (n > 15))
                if n > 15:
                    self.assertIn("more references", notes[-1])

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
        self.assertEqual(group["referenceState"], "Missing")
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
        self.assertIn("Outside home · ~/linked/openai.yaml", notes)
        self.assertIn("Outside home · ~/../outside/openai.yaml", notes)

    def test_inaccessible_and_missing_are_distinct(self):
        (self.home / "present").touch()
        with patch("omarchy_skills.compatibility.os.access", return_value=False):
            notes = self.notes("~/present ~/absent `git diff`")
        self.assertIn("Inaccessible here · ~/present", notes)
        self.assertIn("Missing here · ~/absent", notes)
        self.assertIn("Missing on PATH · git", notes)
