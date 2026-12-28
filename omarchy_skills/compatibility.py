"""Read-only compatibility notes for skill reviews. See TECHNICAL.md for client docs."""
from __future__ import annotations

import os
import re
import shutil
import stat
from dataclasses import dataclass, replace
from pathlib import Path

import yaml

from .common import clean, digest, node_bytes

_MAX_REFERENCES = 16
_MAX_POLICY_BYTES = 64 * 1024
_MAX_LABEL = 240
_VARIABLE_CONTEXT = 160
_HOME = r"(?:~|\$HOME|\$\{HOME\}|/home/[^/\s]+)/"
_REFERENCE = re.compile(
    rf"(?P<quoted>(?P<quote>[`'\"]){_HOME}[^`'\"\n]{{0,1024}}(?P=quote))"
    rf"|(?P<path>{_HOME}[^\s`'\"),;]+)"
    r"|(?P<env>\$\{?(?:CLAUDE|PI|CODEX)_\w+\}?)"
    r"|\b(?P<tool>(?:hyprwiki|archwiki|repo_explorer)_\w+|questionnaire)\b"
    r"|\b(?P<pi>pi)(?=\s+install\b)"
    r"|`(?P<command>git|wc|node|npm|npx|bun|python3?|uv|pip3?|curl|jq|rg|gh|docker)(?=[ \t]+[-a-z])"
)


@dataclass(frozen=True)
class Check:
    label: str
    value: str
    rows: dict[str, str]
    attention: bool = False
    manual_use: bool = False
    reference: str | None = None

    @property
    def detail(self) -> str:
        return "\n".join(f"{label} · {value}" for label, value in self.rows.items())


def manual_note(data: dict) -> Check:
    meta = data.get("metadata")
    override = meta.get("opencode/autoinvoke") if isinstance(meta, dict) else None
    has_override = override not in (None, "false")
    rows = {
        "Skill setting": "disable-model-invocation: true (manual use)",
        "Manual only": "Claude Code, Cursor, Pi, Antigravity plugins",
        "Hidden from list": "OMP" if has_override else "OMP, OpenCode V2",
        "Unconfirmed": "Gemini CLI, standalone Antigravity skills",
    }
    if has_override:
        rows["OpenCode V2"] = ("Automatic selection allowed by opencode/autoinvoke: true"
                               if override == "true" else "Check opencode/autoinvoke in metadata")
        return Check("Invocation", "Manual use requested · Check OpenCode override", rows, True, manual_use=True)
    return Check("Manual use", "Requested by skill", rows, manual_use=True)


def _field(mapping, key):
    if not isinstance(mapping, yaml.MappingNode):
        raise ValueError
    matches = [value for name, value in mapping.value if name.value == key]
    if len(matches) > 1:
        raise ValueError
    return matches[0] if matches else None


def codex_note(tree: dict) -> Check:
    # Inspect only captured bytes. A linked agents folder or policy stays opaque.
    missing = Check("Codex", "Manual policy missing",
                    {"Codex": "No manual-only setting found. Set policy.allow_implicit_invocation to false in agents/openai.yaml."}, True)
    unknown = Check("Codex", "Policy unverified",
                    {"Codex": "Unverified. Check policy.allow_implicit_invocation in agents/openai.yaml."}, True)
    agents = tree["entries"].get("agents")
    if agents is None:
        return missing
    if agents["kind"] != "dir":
        return unknown
    file = agents["entries"].get("openai.yaml")
    if file is None:
        return missing
    if file["kind"] != "file" or len(file["data"]) > 4 * ((_MAX_POLICY_BYTES + 2) // 3):
        return unknown
    try:
        raw = node_bytes(file)
        if len(raw) > _MAX_POLICY_BYTES:
            return unknown
        loader = yaml.SafeLoader(raw.decode("utf-8"))
        try:
            policy = _field(loader.get_single_node(), "policy")
            flag = _field(policy, "allow_implicit_invocation") if policy is not None else None
        finally:
            loader.dispose()
    except (ValueError, yaml.YAMLError, RecursionError):
        return unknown
    if flag is None:
        return missing
    if flag.tag == "tag:yaml.org,2002:bool" and flag.value == "false":
        return Check("Manual use", "Set in Codex", {"Codex": "Manual only in agents/openai.yaml (allow_implicit_invocation: false)."})
    if flag.tag == "tag:yaml.org,2002:bool" and flag.value == "true":
        return Check("Codex", "Automatic selection allowed",
                     {"Codex": "Automatic selection allowed in agents/openai.yaml (allow_implicit_invocation: true)."}, True)
    return unknown


def _path_note(label: str, home: Path) -> Check:
    unchecked = Check("Unchecked", label, {"Unchecked": label}, True)
    inaccessible = Check("Inaccessible", label, {"Inaccessible here": label}, True)
    path = Path(label) if label.startswith("/") else home / label.split("/", 1)[1]
    if not path.is_relative_to(home) or ".." in path.parts or any(c in str(path) for c in "*?$[]{}<>|"):
        return unchecked
    try:
        if not path.resolve().is_relative_to(home):
            return unchecked
        mode = path.stat().st_mode
        folder = stat.S_ISDIR(mode)
        if label.endswith("/") and not folder:
            return Check("Wrong type", label, {"Expected a folder": label}, True)
        if not folder and not stat.S_ISREG(mode):
            return unchecked
        if not os.access(path, os.R_OK | (os.X_OK if folder else 0)):
            return inaccessible
        return Check("Available", path.name + ("/" if folder else ""),
                     {"Available here": ("Folder " if folder else "File ") + label})
    except (FileNotFoundError, NotADirectoryError):
        return Check("Missing", label, {"Missing here": label}, True)
    except PermissionError:
        return inaccessible
    except (OSError, ValueError, RuntimeError):
        return unchecked


def _variable_use(match: re.Match) -> tuple[str, str | None]:
    """Classify explicit instructions only. Never expand or display a shell word."""
    token = match[0]
    name = token.strip("${}")
    before = match.string[max(0, match.start() - _VARIABLE_CONTEXT):match.start()]
    after = match.string[match.end():match.end() + _VARIABLE_CONTEXT]
    expansion = token.startswith("${") and not token.endswith("}")
    operator = re.match(r"(:?[-?])([^{}\n]*)\}", after) if expansion else None
    if name in os.environ and not (operator and operator[1].startswith(":") and not os.environ[name]):
        return "Configured", None
    if expansion:
        if operator and operator[1].endswith("?"):
            return "Missing", None
        if operator and re.fullmatch(r"[\w./-]+", operator[2]):
            return "Using default", "Shell fallback"
        return "Unknown", None

    left = before.rsplit("\n", 1)[-1].rstrip("`")
    right = after.split("\n", 1)[0].lstrip("`")
    line = (left + "$VAR" + right).strip()
    if re.fullmatch(r"(?:[-*] )?(?:required:\s*\$VAR|\$VAR is required)\.?", line, re.I):
        return "Missing", None
    default = re.fullmatch(r" defaults to `(~/[^`]+)`\.?\s*", right, re.I)
    if default:
        return "Using default", default[1]
    # The Pi instructions document both the default root and paths relative to it.
    if name == "PI_CODING_AGENT_DIR" and (
            re.match(r" or `?~/\.pi/agent/?(?:[` ;,.)]|$)", right)
            or re.search(r"~/\.pi/agent/[^\s`]+`? \(or $", left) and right.startswith("/")):
        return "Using default", "~/.pi/agent/"
    # patch-md can also reuse a legacy directory, so avoid promising a fixed path.
    if name == "PI_AGENT_DIR" and re.match(r"/patch-state`? if set[;,] otherwise the OS user state directory", right):
        if not (os.environ.get("PATCH_MD_STATE_DIR") or os.environ.get("PI_PATCH_STATE_DIR")):
            return "Using default", "patch-md state directory"
    return "Unknown", None


def _variable_note(label: str, uses: set[tuple[str, str | None]], home: Path) -> Check:
    # A skill may mention the same variable first in prose and later in a command.
    # Conflicting instructions cannot establish a single requirement.
    if len(uses) > 1:
        uses.discard(("Unknown", None))
    status, fallback = next(iter(uses)) if len(uses) == 1 else ("Unknown", None)
    if fallback and fallback.startswith("~/") and (clean(fallback) != fallback or _path_note(fallback, home).label != "Available"):
        status, fallback = "Unknown", None
    detail = f"{label} → {fallback}" if fallback else label
    return Check(status, label, {status: detail}, status in ("Unknown", "Missing"), reference=label)


def reference_notes(text: str, home: Path | None) -> list[Check]:
    """Check references only for selected sources. Never run commands or show variable values."""
    notes = []
    seen = set()
    variables: dict[str, tuple[int, set[tuple[str, str | None]]]] = {}
    for match in _REFERENCE.finditer(text):
        kind = match.lastgroup
        label = match.group(kind)
        if kind == "quoted":
            label = label[1:-1]
        elif kind == "path":
            label = label.removesuffix(":")
            if not label.endswith(".."):
                label = label.removesuffix(".")
        elif kind == "env" and home is not None:
            name = label.strip("${}")
            if name in variables:
                variables[name][1].add(_variable_use(match))
                continue
            if label.startswith("${") and not label.endswith("}"):
                label += "}"
        if label in seen:
            continue
        if len(seen) == _MAX_REFERENCES:
            more = f"See SKILL.md for more references beyond the first {_MAX_REFERENCES}."
            notes.append(Check("Unchecked", "Additional references", {"Unchecked": more}, True))
            break
        seen.add(label)
        if len(label) > _MAX_LABEL or clean(label) != label:
            # Keep abbreviated menu entries distinct even for identical basenames.
            suffix = "… " + digest({"reference": label})[:12]
            label = clean(label[:_MAX_LABEL - len(suffix)]) + suffix
            check = Check("Unchecked", label, {"Unchecked": label}, True)
        elif kind == "tool":
            check = Check("Unverified", label, {"Client tool unverified": label}, True)
        elif home is None:
            check = Check("Unchecked", label, {"Unchecked": label}, True)
        elif kind == "env":
            variables[label.strip("${}")] = (len(notes), {_variable_use(match)})
            check = Check("Unchecked", label, {"Unchecked": label})
        elif kind in ("pi", "command"):
            status = "Available" if shutil.which(label) else "Missing"
            check = Check(status, label, {status + " on PATH": label}, status == "Missing")
        else:
            check = _path_note(label, home)
        notes.append(replace(check, reference=label))
    for index, uses in variables.values():
        notes[index] = _variable_note(notes[index].value, uses, home)
    return notes
