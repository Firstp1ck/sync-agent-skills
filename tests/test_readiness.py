import json
import os
from unittest.mock import patch

from test_catalog_v2 import CatalogSandbox
from omarchy_skills import catalog
from omarchy_skills.gui import Bridge


class ReadinessTests(CatalogSandbox):
    def setUp(self):
        super().setUp()
        self.bridge = Bridge(self.ctx)
        self.addCleanup(self.bridge.close)

    def write(self, body, extra=""):
        self.skill(self.source, extra=extra)
        with (self.source / "SKILL.md").open("a") as f:
            f.write(body)

    def check(self, client="pi"):
        result = self.bridge.handle({"action": "compatibility", "client": client,
                                     "paths": [str(self.source / "SKILL.md")]})
        self.assertIsNone(self.bridge.pending)
        return result["compatibility"][0]

    def test_false_tool_hits_optional_and_required(self):
        self.write("Write a questionnaire with five questions.")
        self.assertEqual(self.check()["findings"], [])
        self.write("If the host has a questionnaire tool, use it.")
        self.assertEqual(self.check()["status"], "Optional")
        self.write("Use `questionnaire` to choose.\nIf it fails, ask in chat.")
        self.assertEqual(self.check()["status"], "Unverified")
        self.write("Optional: use `questionnaire`.\nRequired: `questionnaire`.")
        self.assertEqual(self.check()["status"], "Unverified")

    def test_default_is_for_codex_and_not_an_exported_variable(self):
        (self.home / ".codex/skills").mkdir(parents=True)
        self.write("Install into `$CODEX_HOME/skills`.")
        self.assertEqual(self.check("codex")["status"], "Using default")
        self.assertNotEqual(self.check("claude")["status"], "Using default")
        self.write("Required: $CODEX_HOME")
        self.assertEqual(self.check("codex")["status"], "Missing")
        self.write("`echo $CODEX_HOME/skills`")
        self.assertNotEqual(self.check("codex")["status"], "Using default")
        for command in ("`echo $CODEX_HOME/skills`", "Run `$CODEX_HOME/bin/tool`", "```sh\necho $CODEX_HOME\n```"):
            self.write("Install into `$CODEX_HOME/skills`.\n" + command)
            report = self.check("codex")
            self.assertEqual(report["status"], "Unverified")
            self.assertGreater(report["findings"][0]["line"], 6)

    def test_platform_output_optional_and_input(self):
        self.write("On macOS: `~/Library/Application Support/my-tool`\n"
                   "The file downloads to `~/Downloads/output.json`.\n"
                   "Optional: `~/local.conf`\nRead `~/Downloads/input.json`")
        with patch("sys.platform", "linux"):
            result = self.check()
        self.assertEqual({f["status"] for f in result["findings"]},
                         {"Not applicable", "Generated", "Optional", "Missing"})
        self.assertEqual(result["status"], "Missing")
        self.assertEqual(result["findings"][0]["instruction"], "Read ~/Downloads/input.json")
        self.assertTrue(any("downloads to" in f["instruction"] for f in result["findings"]))
        self.assertTrue(all(f["line"] and f["instruction"] and f["evidence"] and f["resolution"]
                            for f in result["findings"]))
        self.write("Optional: `~/file`.\nRead `~/file`.")
        self.assertEqual(self.check()["status"], "Missing")
        self.write("The file downloads to `~/Downloads/result.json`.")
        self.assertEqual(self.check()["status"], "Generated")

    def test_codex_plugins_need_native_host(self):
        (self.source / ".codex-plugin").mkdir()
        manifest = self.source / ".codex-plugin/plugin.json"
        manifest.write_text('{"name":"demo","skills":"./codex-skills"}')
        (self.source / "codex-skills").mkdir()
        self.assertEqual(self.check()["status"], "Available")
        manifest.write_text('{"name":"demo","skills":"."}')
        self.assertEqual(self.check()["status"], "Incompatible")
        self.assertEqual(self.check("codex")["status"], "Unverified")

    def test_quoted_frontmatter_and_conditional_commands(self):
        (self.source / "SKILL.md").write_text(
            '---\n  name: demo\n  description: Demo\n  "disable-model-invocation": true\n---\n'
            'disable-model-invocation: false\nOptional: run `python3 check.py`.\n'
            'On macOS: `node tool.js`.\nOptional: use $CODEX_HOME.\n')
        with patch("sys.platform", "linux"):
            report = self.check()
        self.assertFalse(report["attention"])
        self.assertEqual([(f["line"], f["status"]) for f in report["findings"]],
                         [(4, "Available"), (7, "Optional"), (8, "Not applicable"), (9, "Optional")])
        self.assertIn("Absent from PATH", report["findings"][1]["evidence"])
        self.assertIn("Unset here", report["findings"][3]["evidence"])
        with (self.source / "SKILL.md").open("a") as out:
            out.write("Required: $CODEX_HOME\nRun `python3 install.py`.\n")
        self.assertEqual(self.check()["status"], "Missing")

    def test_image_tool_is_not_confirmed_by_a_file(self):
        self.write("Run the `image_gen` tool.")
        self.assertEqual(self.check()["status"], "Unverified")
        self.write("Read scripts/image_gen.py and scripts/image_gen.js.")
        self.assertEqual(self.check()["status"], "Available")

    def test_entry_must_be_markdown_and_parse_errors_do_not_leak(self):
        entry = self.source / "SKILL.md"
        entry.write_text("---\nname: [PRIVATE_VALUE\n---\n")
        self.assertNotIn("PRIVATE_VALUE", json.dumps(self.check()))
        entry.rename(self.home / ".env")
        entry.symlink_to(self.home / ".env")
        with patch("omarchy_skills.skills.read_bytes", side_effect=AssertionError):
            self.assertEqual(self.check()["status"], "Unverified")

    def test_standalone_resource_links(self):
        entry = self.source / "standalone.md"
        (self.source / "SKILL.md").rename(entry)
        (self.source / "broken").symlink_to("absent")
        report, = self.bridge.handle({"action": "compatibility", "client": "pi",
                                      "paths": [str(entry)]})["compatibility"]
        self.assertEqual(report["status"], "Missing")

    def test_legacy_registry_is_only_previewed(self):
        self.source = self.home / "pkg/skills/t3-environment-setup"
        self.source.mkdir(parents=True)
        (self.home / "pkg/package.json").write_text("{}")
        legacy = self.home / "pkg/.env"
        legacy.write_text("PRIVATE_VALUE")
        self.write("Use `~/.config/t3-environment-setup/environments.env`.")
        result = self.check()
        self.assertEqual(result["status"], "Configuration needed")
        self.assertIn("pkg/.env", result["findings"][0]["migration"]["from"])
        self.assertNotIn("PRIVATE_VALUE", json.dumps(result))
        self.assertFalse((self.ctx.config / "t3-environment-setup/environments.env").exists())
        self.assertEqual(legacy.read_text(), "PRIVATE_VALUE")
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.home / ".config")}):
            self.assertIn("migration", self.check()["findings"][0])
        with patch.dict(os.environ, {"T3_ENVIRONMENTS_FILE": str(legacy)}):
            self.assertEqual(self.check()["status"], "Available")

    def test_healthy_entry_link_and_broken_resource(self):
        entry = self.source / "SKILL.md"
        entry.rename(self.home / "original.md")
        entry.symlink_to(self.home / "original.md")
        self.assertEqual(self.check()["status"], "Available")
        (self.source / "broken").symlink_to(self.home / "absent")
        self.assertEqual(self.check()["status"], "Missing")

    def test_mutual_directory_links_are_not_reported_as_healthy(self):
        for name in ("first", "second"):
            (self.source / name).mkdir()
        (self.source / "first/link").symlink_to("../second")
        self.assertEqual(self.check()["status"], "Available")
        (self.source / "second/link").symlink_to("../first")
        self.assertEqual(self.check()["status"], "Unverified")
        row, = catalog.register(self.ctx, [self.source]).preview()["catalogSources"]
        self.assertTrue(any("cyclic" in note for note in row["notes"]))

    def test_catalog_and_profiles_use_the_same_fallbacks(self):
        self.write("Use `repo_explorer_explore`.\nWithout that tool, run `python3 scripts/check.py`.")
        (self.source / "scripts/check.py").touch()
        with patch.dict(os.environ, {"PATH": os.defpath}):
            self.assertEqual(self.check()["status"], "Fallback available")
            row, = catalog.register(self.ctx, [self.source]).preview()["catalogSources"]
            self.assertFalse(any(item["attention"] for item in row["overview"]))
            self.write("Use `repo_explorer_explore`.\nWithout that tool, run `python3 scripts/check.py.disabled`.")
            self.assertEqual(self.check()["status"], "Unverified")
            self.write("Use `repo_explorer_explore`.\nWithout that tool, run `python3 scripts/check.py`.")
            (self.source / "scripts/check.py").unlink()
            self.assertEqual(self.check()["status"], "Unverified")
