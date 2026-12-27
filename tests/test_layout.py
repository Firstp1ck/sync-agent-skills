from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "omarchy_skills/qml"
SPEC = importlib.util.spec_from_file_location("qml_linter", ROOT / "scripts/lint_qml.py")
linter = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(linter)


class LayoutContractTests(unittest.TestCase):
    def test_field_accessibility_uses_names_not_path_examples(self):
        files = {
            "omarchy_skills/qml/SkillContent.qml": ["Search skills", "Skill name", "New directory path", "Description", "Skill folder or Markdown file path"],
            "omarchy_skills/qml/Workspace.qml": ["Project directory", "Collection folder to scan"],
            "omarchy_skills/qml/ShareDialog.qml": ["Original skill path"],
        }
        for name, labels in files.items():
            text = (ROOT / name).read_text()
            for label in labels:
                with self.subTest(file=name, label=label):
                    self.assertIn(f'Accessible.name: "{label}"', text)

    def test_accessible_actions_and_selection_states(self):
        button = (QML / "ActionButton.qml").read_text()
        browser = (QML / "Browser.qml").read_text()
        self.assertIn("Accessible.onPressAction: if (root.enabled) root.clicked()", button)
        selector = (QML / "EnvironmentSelector.qml").read_text()
        self.assertIn("Accessible.role: Accessible.CheckBox", selector)
        self.assertIn("Accessible.checked: primary", selector)
        self.assertIn('Accessible.name: environment.spec.client + " · " + environment.spec.instance_id', selector)
        self.assertIn("Accessible.onToggleAction: if (enabled) clicked()", selector)
        self.assertIn("Accessible.role: invalid ? Accessible.Button : Accessible.CheckBox", browser)
        self.assertIn("Accessible.checkable: !invalid", browser)
        self.assertIn("Accessible.onPressAction: view.host.pick(modelData, !chosen)", browser)

    def test_metadata_exception_requires_the_exact_verified_token(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "View.qml"
            path.write_text("font.pixelSize: Style.font.body\n")
            warning = 'Warning: View.qml:1:27: Member "body" not found on type "QObject" [missing-property]'
            self.assertTrue(linter.known_metadata_warning(root, warning))
            path.write_text("font.pixelSize: unrelated.body\n")
            self.assertFalse(linter.known_metadata_warning(root, warning))
            path.write_text("font.pixelSize: Style.font.nonexistent\n")
            self.assertFalse(linter.known_metadata_warning(root, warning.replace('"body"', '"nonexistent"')))

    def test_screen_metadata_exception_requires_the_verified_property_and_wrapper(self):
        warning = 'Warning: SkillManager.qml:1:49: Member "name" not found on type "QuickshellScreenInfo" [missing-property]'
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "SkillManager.qml"
            path.write_text('screen: panel.screen ? panel.screen.name : ""\n')
            self.assertTrue(linter.known_metadata_warning(root, warning))
            self.assertFalse(linter.known_metadata_warning(root, warning.replace('"name"', '"missing"')))
            self.assertFalse(linter.known_metadata_warning(root, warning.replace('SkillManager.qml', 'Other.qml')))
            path.write_text('screen: unrelated.name\n')
            self.assertFalse(linter.known_metadata_warning(root, warning))

    def test_workspace_commits_only_after_successful_inventory(self):
        main = (QML / "SkillContent.qml").read_text()
        load = main.split("function loadWorkspace(", 1)[1].split("function refresh(", 1)[0]
        self.assertNotIn("project = nextProject", load)
        self.assertIn('root.project = result.project || ""', main)
        self.assertIn("root.sourceRoot = root.requestedSource", main)


if __name__ == "__main__":
    unittest.main()
