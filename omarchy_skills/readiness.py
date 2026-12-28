"""Read-only skill checks for a selected client. No client or skill code runs."""
from __future__ import annotations

import os
import re
from pathlib import Path

from .common import MAX_DEPTH, MAX_FILES, Context, SkillError, clean
from .compatibility import PiToolIndex, _reference_target, codex_note, link_notes, reference_notes
from .skills import _validate

PRIORITY = ("Incompatible", "Missing", "Configuration needed", "Unverified",
            "Fallback available", "Using default", "Optional", "Generated", "Available", "Not applicable")
REVIEW = frozenset(PRIORITY[:4])
ADVICE = {
    "Incompatible": "Use the original client or choose a portable skill.",
    "Missing": "Provide the required file or command, then recheck.",
    "Configuration needed": "Check the client configuration and recheck.",
    "Unverified": "Confirm the requirement in the target session before relying on it.",
    "Fallback available": "Use the documented alternative if the native tool is unavailable.",
    "Using default": "Keep the default or configure the variable for a different location.",
    "Optional": "Skip this step if the optional integration is unavailable.",
    "Generated": "Run the documented export or generation step when needed.",
    "Not applicable": "Use the instructions for this operating system.",
    "Available": "No local change needed.",
    "Configured": "Verify that the client inherits the setting.",
}


def _instruction(lines, check):
    """Quote the matching instruction without showing arguments or variable values."""
    reference = ", ".join(check.references) or check.value
    if not check.line or len(check.references) != 1:
        return reference
    line = lines[check.line - 1]
    prefix, found, _ = line.partition(reference)
    if not found:
        return reference
    action = re.search(
        r"\b(?:(?:on |for )?(?:macos|windows):|optional:|required:|(?:the file )?downloads? to|"
        r"generated (?:at|in)|writes? (?:the )?(?:output|report|results?) to|export(?:s|ed)? to|"
        r"(?:if (?:the |your )?(?:host|client) (?:has|provides|supports) (?:a )?)|"
        r"(?:use|read|check|call|invoke|run|install into|installs into|echo|open|search)(?: the)?(?: built-in)?)"
        r"\s*[`'\"]?$", prefix[-120:], re.I)
    return (action[0].rstrip("`'\"") if action else "") + reference


def _links(file):
    # Unlike a catalog operation, this report never snapshots resource contents.
    remaining = MAX_FILES
    folders, links = [(file.parent, 0)], []
    while folders:
        folder, depth = folders.pop()
        if depth > MAX_DEPTH:
            raise SkillError("Resource tree too deep.")
        with os.scandir(folder) as entries:
            for entry in entries:
                remaining -= 1
                if remaining < 0:
                    raise SkillError("Resource check reached the file limit.")
                if not depth and file.name != "SKILL.md" and entry.name != file.name:
                    if entry.name == "SKILL.md" or (entry.is_dir(follow_symlinks=False)
                                                     and (Path(entry.path) / "SKILL.md").is_file()):
                        continue
                if entry.is_symlink():
                    links.append(Path(entry.path))
                elif entry.is_dir(follow_symlinks=False):
                    folders.append((entry.path, depth + 1))
    return links


def review(path: Path, ctx: Context, client: str, index: PiToolIndex) -> dict:
    findings = []

    def add(status, instruction, evidence, line=0, advice=None, migration=None, summary=None):
        item = {"status": status, "line": line, "instruction": clean(instruction)[:260],
                "evidence": clean(evidence)[:1100], "resolution": advice or ADVICE[status],
                "attention": status in REVIEW}
        if migration:
            item["migration"] = {"from": migration[0], "to": migration[1]}
        if summary:
            item["summary"] = summary
        findings.append(item)

    try:
        file = path / "SKILL.md" if path.is_dir() else path
        target = (_reference_target(file, ctx.home, allow_external_folder=False)
                  if file.is_relative_to(ctx.home) else file.resolve(strict=True))
        if target is None or (not file.is_relative_to(ctx.home) and file.is_symlink()):
            raise SkillError("Cannot verify an external entry link.")
        info, manual, text = _validate(file, entry_target=target, context=ctx)
        if info["errors"]:
            raise SkillError("Cannot validate this Markdown skill. Check the entry and frontmatter.")
        file = Path(info["path"])
        directory = file.parent.resolve(strict=True)
        lines = text.split("\n")
        for topic in info.get("warningTopics", []):
            label = topic["label"]
            message = info["warnings"][topic["index"]]
            if label == "Codex plugin":
                if client == "codex":
                    add("Unverified", info["pluginManifest"], "Plugin source found. Runtime access is unknown.",
                        advice="Enable the original plugin in Codex and check its tools in the session.",
                        summary="Check Codex plugin access")
                else:
                    add("Incompatible", info["pluginManifest"], "Standalone links cannot supply the Codex plugin runtime.",
                        advice="Keep this skill with its original Codex plugin.", summary="Requires its Codex plugin")
                continue
            line = topic.get("line", 0)
            if label == "Execution rules" and not line:
                command = re.search(r"(?m)^!`", text)
                if command:
                    line = text.count("\n", 0, command.start()) + 1
            status = "Unverified" if topic["attention"] else "Information"
            if label == "Instructions":
                status = "Configuration needed"
            origin = topic.get("field", label)
            add(status, origin, message, line, {
                "Instructions": "Add instructions below the frontmatter.",
                "Execution rules": "Check the client's tool permissions and command support.",
                "Skill name": "Check the client's accepted names before linking.",
                "Client fields": "Review client-specific options before reuse.",
                "Folder name": "Use the declared name when linking.",
                "Compatibility": "Compare the author's requirements with this client's environment.",
            }.get(label, "Check the original instructions."))
        if manual:
            instruction = "disable-model-invocation: true"
            if client == "codex":
                policy = codex_note(directory)
                status = ("Unverified" if policy.value == "Policy unverified" else
                          "Configuration needed" if policy.attention else "Available")
                add(status, instruction, policy.rows["Codex"], manual.line,
                    "Check policy.allow_implicit_invocation in agents/openai.yaml." if policy.attention else None)
            elif client in ("claude", "cursor", "pi", "omp"):
                add("Available", instruction, "Hidden from the model's list." if client == "omp"
                    else "The client supports explicit invocation.", manual.line,
                    "Invoke this skill explicitly.")
            elif client == "opencode" and manual.attention:
                add("Configuration needed", instruction, manual.rows["OpenCode V2"], manual.line,
                    "Review metadata.opencode/autoinvoke before sharing.")
            else:
                add("Unverified", instruction, "OpenCode V2 hides this skill. Other versions may differ."
                    if client == "opencode" else "Manual-only behavior is unconfirmed for this client.",
                    manual.line, "Check automatic selection in this client.")
        for check in reference_notes(text, ctx.home, index, client=client, directory=directory):
            status = check.label
            if status in ("Base found", "Configured"):
                status = "Available"
            elif status == "Base missing":
                status = "Missing"
            elif status not in ADVICE:
                status = "Unverified"
            advice = ADVICE.get(check.label, ADVICE[status])
            if check.label == "Pi source match":
                advice = "Confirm that the extension is enabled in this Pi session."
            elif check.label == "Unknown":
                advice = "Check whether the client sets the variable or the instructions provide a fallback."
            if check.migration:
                advice = "Review the migration preview or pass the legacy file explicitly with --env-file."
            if check.value == "image_gen":
                advice = "Check for the image generation tool in this session before using the skill."
            if check.label == "Unknown" and client == "codex" and "CODEX_HOME" in check.value:
                advice = "Codex defaults to ~/.codex. Shell commands need an export or their own fallback."
            evidence = check.detail
            summary = None
            if check.migration:
                evidence = "The default registry is missing. A previous registry exists at " + check.migration[0]
                summary = "Legacy registry found"
            elif check.value == "image_gen":
                summary = "Check image generation access"
            add(status, _instruction(lines, check), evidence, check.line, advice, check.migration, summary)
        links = _links(directory / file.name)
        if links:
            check = link_notes(links, directory, ctx.home)
            add(check.label, "Linked resources", check.detail, advice="Repair the link or keep its source available."
                if check.attention else "Keep the original targets accessible to this client.")
    except (SkillError, OSError, RuntimeError, ValueError) as exc:
        add("Unverified", path.name, str(exc) if isinstance(exc, SkillError) else "Could not inspect the skill files.",
            advice="Check the skill files and recheck.")
    findings.sort(key=lambda row: not row["attention"])
    statuses = {item["status"] for item in findings}
    status = next((key for key in PRIORITY if key in statuses), "Available")
    return {"path": str(path), "status": status, "attention": status in REVIEW, "findings": findings}
