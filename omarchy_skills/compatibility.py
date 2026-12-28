"""Read-only compatibility notes for skill reviews. See TECHNICAL.md for client docs."""
from __future__ import annotations

import os
import re
import shutil
import stat
import sys
from dataclasses import dataclass, replace
from pathlib import Path

import yaml

from .common import Context, SkillError, clean, digest, node_bytes, read_bytes

_MAX_REFERENCES = 16
_MAX_POLICY_BYTES = 64 * 1024
_MAX_LABEL = 240
_VARIABLE_CONTEXT = 160
_HOME = r"(?:~|\$HOME|\$\{HOME\}|/home/[^/\s]+)/"
_DIRECTORY_KEYS = r"(?:XDG_(?:CONFIG|DATA|CACHE|STATE)_HOME|CODEX_HOME|PI_CODING_AGENT_DIR|CLAUDE_CONFIG_DIR)"
_REFERENCE = re.compile(
    rf'(?P<default>(?P<delimiter>")?(?P<expression>\$\{{(?P<key>{_DIRECTORY_KEYS}):-(?:\$HOME|\$\{{HOME\}})'
    r'(?P<base>/(?(delimiter)[^{}"\\\n$`]*|[\w./-]*))\}'
    r"""(?(delimiter)(?P<quoted_tail>/[^"\n]*)?|(?P<tail>/[^\s`'"),;|]*)?))"""
    r"""(?(delimiter)"|(?=$|[\s`'"),;|])))"""
    rf"|(?P<quoted>(?P<quote>[`'\"]){_HOME}[^`'\"\n]{{0,1024}}(?P=quote))"
    rf"|(?P<path>{_HOME}[^\s`'\"),;]+)"
    r"|(?P<env>\$\{?(?:CLAUDE|PI|CODEX)_\w+\}?)"
    r"|\b(?P<tool>(?:hyprwiki|archwiki|repo_explorer)_\w+|questionnaire|(?<![/\\])image_gen(?!\.\w))\b"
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
    references: tuple[str, ...] = ()
    line: int = 0
    migration: tuple[str, str] | None = None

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


def _policy_bytes(tree: dict | Path) -> bytes | None:
    # Discovery has no snapshot. Read just the policy on demand, keeping
    # linked agents folders and policy files opaque as in a captured tree.
    if isinstance(tree, Path):
        try:
            folder = os.open(tree / "agents", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                policy = Path("openai.yaml")
                if not stat.S_ISREG(os.stat(policy, dir_fd=folder, follow_symlinks=False).st_mode):
                    raise ValueError
                return read_bytes(policy, _MAX_POLICY_BYTES, dir_fd=folder)
            finally:
                os.close(folder)
        except FileNotFoundError:
            return None
    agents = tree["entries"].get("agents")
    if agents is None:
        return None
    if agents["kind"] != "dir":
        raise ValueError
    file = agents["entries"].get("openai.yaml")
    if file is None:
        return None
    if file["kind"] != "file" or len(file["data"]) > 4 * ((_MAX_POLICY_BYTES + 2) // 3):
        raise ValueError
    return node_bytes(file)


def codex_note(tree: dict | Path) -> Check:
    missing = Check("Codex", "Manual policy missing",
                    {"Codex": "No manual-only setting found. Set policy.allow_implicit_invocation to false in agents/openai.yaml."}, True)
    unknown = Check("Codex", "Policy unverified",
                    {"Codex": "Unverified. Check policy.allow_implicit_invocation in agents/openai.yaml."}, True)
    try:
        raw = _policy_bytes(tree)
        if raw is None:
            return missing
        if len(raw) > _MAX_POLICY_BYTES:
            return unknown
        loader = yaml.SafeLoader(raw.decode("utf-8"))
        try:
            policy = _field(loader.get_single_node(), "policy")
            flag = _field(policy, "allow_implicit_invocation") if policy is not None else None
        finally:
            loader.dispose()
    except (OSError, SkillError, ValueError, yaml.YAMLError, RecursionError):
        return unknown
    if flag is None:
        return missing
    if flag.tag == "tag:yaml.org,2002:bool" and flag.value == "false":
        return Check("Manual use", "Set in Codex", {"Codex": "Manual only in agents/openai.yaml (allow_implicit_invocation: false)."})
    if flag.tag == "tag:yaml.org,2002:bool" and flag.value == "true":
        return Check("Codex", "Automatic selection allowed",
                     {"Codex": "Automatic selection allowed in agents/openai.yaml (allow_implicit_invocation: true)."}, True)
    return unknown


def _reference_target(path: Path, home: Path, *, allow_external_folder: bool) -> Path | None:
    """Stop at the first external hop, except for a directly named folder link."""
    pending = list(reversed(path.relative_to(home).parts))
    scope = current = home
    require_folder = False
    hops = 0
    while pending:
        part = pending.pop()
        if part == "..":
            if current == scope:
                return None
            current = current.parent
            continue
        candidate = current / part
        if scope != home and candidate == home:
            return None
        info = candidate.lstat()
        if not stat.S_ISLNK(info.st_mode):
            if pending and not stat.S_ISDIR(info.st_mode):
                raise NotADirectoryError
            current = candidate
            continue
        hops += 1
        if hops > 40:
            raise OSError("Too many symbolic links")
        link_text = os.readlink(candidate)
        raw = Path(link_text)
        if not raw.is_absolute():
            # Only leading parent steps can be collapsed before checking for more links.
            parents = 0
            for step in raw.parts:
                if step != "..":
                    break
                current = current.parent
                parents += 1
            target = current.joinpath(*raw.parts[parents:])
            if not current.is_relative_to(home) and target.is_relative_to(home):
                return None
        else:
            target = raw
        if not target.is_relative_to(scope):
            if pending or not allow_external_folder or info.st_uid != os.getuid() or ".." in target.parts:
                return None
            # Walk drive aliases one hop at a time so a redirect back home
            # cannot be hidden by another link leading out again.
            scope = Path("/")
        # Path strips a trailing slash or /. but the kernel requires a directory.
        if not pending and link_text.endswith(("/", "/.")):
            require_folder = True
        pending.extend(reversed(target.relative_to(scope).parts))
        current = scope
    if require_folder and not stat.S_ISDIR(current.lstat().st_mode):
        raise NotADirectoryError
    return current


_PI_TOOL = re.compile(
    r"""^[ \t]*pi\.registerTool(?:<[^>\n]{1,256}>)?\s*\(\s*\{\s*name\s*:\s*(["'])(\w{1,240})\1\s*[,}]""",
    re.MULTILINE,
)


class PiToolIndex:
    """Look for literal registrations once per review, without loading any extensions."""

    def __init__(self, ctx: Context):
        self.context = ctx
        self.home = ctx.home
        self.root = ctx.pi / "extensions"
        self.names: dict[str, str] | None = None

    def source(self, name: str) -> str | None:
        if self.names is None:
            self.names = {}
            try:
                self._scan()
            except (OSError, ValueError):
                pass  # No local evidence. Never report an absent or disabled tool.
        return self.names.get(name)

    def _scan(self):
        if not self.root.is_relative_to(self.home) or ".." in self.root.parts:
            return
        root = _reference_target(self.root, self.home, allow_external_folder=False)
        if root is None:
            return
        remaining = 4 * 1024 * 1024
        with os.scandir(root) as entries:
            for index, entry in enumerate(entries):
                if index >= 256 or remaining <= 0:
                    break
                if entry.name.startswith(".") or entry.name == "node_modules" or not re.fullmatch(r"[\w.-]{1,100}", entry.name):
                    continue
                path = root / entry.name
                files = [path] if path.suffix in (".ts", ".js") else [path / "index.ts", path / "index.js"]
                for file in files:
                    try:
                        target = _reference_target(file, self.home, allow_external_folder=False)
                        if target is None or target.suffix not in (".ts", ".js") or not stat.S_ISREG(target.lstat().st_mode):
                            continue
                        raw = read_bytes(target, min(remaining, 256 * 1024))
                        remaining -= len(raw)
                        text = raw.decode("utf-8")
                    except (SkillError, OSError, ValueError):
                        continue
                    for match in _PI_TOOL.finditer(text):
                        self.names.setdefault(match[2], str(file.relative_to(root)))


def _path_note(label: str, home: Path, *, explicit: bool = True) -> Check:
    prefix, _, relative = label.partition("/")
    root = home
    if label.startswith("/"):
        root = Path("/")
    elif prefix.startswith("${") and prefix != "${HOME}":
        # Only simple, recognized directory defaults can produce this prefix.
        root = Path(os.environ.get(prefix[2:-1], ""))
    parts = Path(relative).parts
    boundary = next((i for i, part in enumerate(parts) if any(c in part for c in "*?$[]{}<>|")), len(parts))
    template = boundary < len(parts)
    path = root.joinpath(*parts[:boundary])
    outside = Check("Outside home", label, {"Outside home": label}, True)
    if not path.is_relative_to(home) or ".." in path.parts or ".." in parts:
        return outside
    try:
        target = _reference_target(path, home, allow_external_folder=explicit and not template)
        if target is None:
            return outside
        linked = not target.is_relative_to(home)
        info = target.lstat()
        folder = stat.S_ISDIR(info.st_mode)
        if linked and (not folder or info.st_uid != os.getuid()):
            return outside
        if (template or label.endswith("/")) and not folder:
            return Check("Wrong type", label, {"Expected a folder": label}, True)
        if not folder and not stat.S_ISREG(info.st_mode):
            return Check("Special file", label, {"Special file": label}, True)
        if not os.access(target, os.R_OK | (os.X_OK if folder else 0)):
            raise PermissionError
        if template:
            return Check("Base found", label, {"Base folder found": label})
        kind = "Linked folder" if linked else "Folder" if folder else "File"
        name = label.rstrip("/").rsplit("/", 1)[-1]
        return Check("Available", name + ("/" if folder else ""), {"Available here": f"{kind} {label}"})
    except (FileNotFoundError, NotADirectoryError):
        if template:
            return Check("Base missing", label, {"Base folder missing": label}, True)
        return Check("Missing", label, {"Missing here": label}, True)
    except PermissionError:
        return Check("Inaccessible", label, {"Inaccessible here": label}, True)
    except (OSError, ValueError, RuntimeError):
        return Check("Path error", label, {"Cannot resolve path": label}, True)


def link_notes(links: list[Path], directory: Path, home: Path | None) -> Check:
    """Check local metadata only. Never import linked resources into the snapshot."""
    if home is None:
        return Check("Unverified", "Check linked files", {"Resource symlinks": "Targets were not inspected."}, True)
    problems = []
    directories = {}
    for path in links[:32]:
        try:
            target = _reference_target(path, home, allow_external_folder=False)
            if target is None:
                state = "Outside home"
            else:
                mode = target.lstat().st_mode
                if not stat.S_ISREG(mode) and not stat.S_ISDIR(mode):
                    state = "Special file"
                elif not os.access(target, os.R_OK | (os.X_OK if stat.S_ISDIR(mode) else 0)):
                    state = "Inaccessible"
                else:
                    if stat.S_ISDIR(mode):
                        directories[path] = target
                    continue
        except (FileNotFoundError, NotADirectoryError):
            state = "Missing"
        except (OSError, ValueError):
            state = "Unresolved or cyclic"
        problems.append((state, clean(str(path.relative_to(directory)))[:120]))
    # A directory link reaches every other link below its target. Only use
    # known paths in the bounded set, never walk a new tree through a link.
    for origin, target in directories.items():
        pending = [target]
        seen = set()
        while pending:
            folder = pending.pop()
            if folder in seen:
                continue
            seen.add(folder)
            if origin.parent.is_relative_to(folder):
                problems.append(("Unresolved or cyclic", clean(str(origin.relative_to(directory)))[:120]))
                break
            pending.extend(dest for path, dest in directories.items() if path.parent.is_relative_to(folder))
    if len(links) > 32:
        problems.append(("Unverified", "More than 32 links"))
    if problems:
        summary = "Missing" if any(s == "Missing" for s, _ in problems) else "Unverified"
        return Check(summary, "Check linked files", {"Resource symlinks": "\n".join(f"{s} · {p}" for s, p in problems)}, True)
    return Check("Available", "Linked resources readable", {"Resource symlinks": f"{len(links)} readable here. Keep the original paths available."})


def _indirect_expansions(text: str) -> set[int]:
    """Mark shell expressions whose execution depends on quoting or an outer expansion."""
    indirect = set()
    depth = 0
    quote = fence = None
    tokens = re.compile(r"""^[ \t]*(?P<fence>`{3,}|~{3,})|\\.|\$\{|['"}`]""", re.MULTILINE)
    for token in tokens.finditer(text):
        part = token[0]
        if marker := token["fence"]:
            if fence and not marker.startswith(fence):
                continue
            fence = None if fence else marker
            quote = None
            depth = 0
        elif not fence and part == "`":
            # Inline code starts with fresh quoting. A newline inside a shell
            # string, on the other hand, does not close that string.
            quote = None
            depth = 0
        elif part == quote:
            quote = None
        elif part in ("'", '"') and not quote:
            if (not fence and part == "'" and token.start() and text[token.start() - 1].isalnum()
                    and text[token.end():token.end() + 1] not in ('"', '$')):
                continue
            quote = part
        elif part == r"\$":
            indirect.add(token.start() + 1)
        elif part == "${":
            if quote == "'" or depth:
                indirect.add(token.start())
            if quote != "'":
                depth += 1
        elif part == "}" and quote != "'" and depth:
            depth -= 1
    return indirect


def _variable_use(match: re.Match, indirect: set[int], codex: bool = False, fenced=False) -> tuple[str, str | None]:
    """Classify explicit instructions only. Never expand or display a shell word."""
    if match.lastgroup == "default":
        if match.start("expression") in indirect:
            return "Unknown", None
        if os.environ.get(match["key"]):
            return "Configured", None
        return "Using default", "~" + match["base"]
    token = match[0]
    name = token.strip("${}")
    before = match.string[max(0, match.start() - _VARIABLE_CONTEXT):match.start()]
    after = match.string[match.end():match.end() + _VARIABLE_CONTEXT]
    expansion = token.startswith("${") and not token.endswith("}")
    if expansion and match.start() in indirect:
        return ("Configured", None) if name in os.environ else ("Unknown", None)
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
    # Codex resolves this location internally. A shell expanding the variable
    # in a command still needs an export or an explicit shell fallback.
    if codex and name == "CODEX_HOME" and match.start() not in indirect:
        if (not fenced and re.search(r"\b(?:into|from|under|default|create discoverable skills in) $", left, re.I)
                and not re.search(r"\b(?:run|execute|invoke|echo|export)\b", left, re.I)
                and re.match(r"/(?:skills|generated_images|\*)(?:[/`\s.]|$)", after)):
            return "Using default", "~/.codex"
        if fenced or after.startswith("/") or before.rsplit("\n", 1)[-1].count("`") % 2:
            return "Shell expansion", None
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


@dataclass
class _Variable:
    spellings: list[str]
    uses: set[tuple[str, str | None]]
    line: int


def _variable_status(uses: set[tuple[str, str | None]], home: Path) -> tuple[str, str | None]:
    # A skill may mention the same variable first in prose and later in a command.
    # Conflicting instructions cannot establish a single requirement.
    if ("Shell expansion", None) in uses:
        return ("Missing", None) if ("Missing", None) in uses else ("Unknown", None)
    if len(uses) > 1:
        uses.discard(("Unknown", None))
    status, fallback = next(iter(uses)) if len(uses) == 1 else ("Unknown", None)
    if fallback and fallback.startswith("~/"):
        path = fallback + "/" if fallback == "~/.codex" else fallback
        if clean(fallback) != fallback or _path_note(path, home, explicit=False).label != "Available":
            return "Unknown", None
    return status, fallback


def _combine_defaults(notes: list[Check | _Variable], home: Path) -> list[Check]:
    # A long Unicode path repeated for each variable can exceed the desktop reply limit.
    # Keep the full path once per group and each original spelling as a filter key.
    defaults: dict[str, list[_Variable]] = {}
    result = []
    for item in notes:
        if isinstance(item, Check):
            result.append(item)
            continue
        status, fallback = _variable_status(item.uses, home)
        if fallback:
            defaults.setdefault(fallback, []).append(item)
        else:
            label = item.spellings[0]
            result.append(Check(status, label, {status: label}, status in ("Unknown", "Missing"),
                                references=tuple(item.spellings), line=item.line))
    for fallback, variables in defaults.items():
        labels = ", ".join(variable.spellings[0] for variable in variables)
        refs = tuple(label for variable in variables for label in variable.spellings)
        result.append(Check("Using default", labels, {"Using default": f"{labels} → {fallback}"},
                            references=refs, line=variables[0].line))
    return result


def has_references(text: str) -> bool:
    return _REFERENCE.search(text) is not None


def _trim_prose(label: str) -> str:
    label = label.removesuffix(":")
    return label if label.endswith("..") else label.removesuffix(".")


def _references(text: str, indirect: set[int]):
    position = 0
    while match := _REFERENCE.search(text, position):
        position = match.end()
        kind = match.lastgroup
        label = match.group(kind)
        if kind == "default":
            variable = "${" + match["key"] + "}"
            yield "env", variable, variable, match
            if match.start("expression") in indirect:
                # A literal double quote inside a single-quoted word cannot
                # delimit a path. Resume after the expansion to keep later references.
                if match["delimiter"]:
                    position = match.end("base") + 1
                continue
            root = variable if os.environ.get(match["key"]) else "~" + match["base"]
            if match["delimiter"]:
                yield "path", root + (match["quoted_tail"] or ""), match["expression"], match
            else:
                yield "path", root + _trim_prose(match["tail"] or ""), _trim_prose(label), match
        else:
            if kind == "quoted":
                label = label[1:-1]
            elif kind == "path":
                label = _trim_prose(label)
            elif kind == "env" and label.startswith("${") and not label.endswith("}"):
                label += "}"
            yield kind, label, label, match


def _usage(kind, label, match):
    """Only explicit local cues can weaken a requirement. Prose alone isn't a tool call."""
    before = match.string[max(0, match.start() - 180):match.start()].split("\n")[-1].lower()
    after = match.string[match.end():match.end() + 100].split("\n")[0].lower()
    if sys.platform.startswith("linux") and re.search(
            r"\b(?:on |for )?(?:macos|windows)\s*:\s*(?:(?:run|use|read) )?`?$", before):
        return "Not applicable"
    if re.search(r"\boptional(?:ly)?(?: file| path)?\s*[:,-]?\s*(?:use |read |run |set )?`?$", before):
        return "Optional"
    if kind == "tool" and label == "questionnaire":
        if not (before.endswith("`") or re.match(r"`?\s+(tool|extension)\b", after)
                or re.search(r"\b(use|call|invoke|run|required:|optional:)\s+`?$", before)
                or re.search(r"\b(?:use|call) [\w, ]+ and $", before)):
            return "prose"
        if re.search(r"\bif (?:the |your )?(?:host|client) (?:has|provides|supports) (?:a )?`?$", before):
            return "Optional"
        if (re.search(r"\bwhen using pi.s `?$", before)
                or re.match(r" extension [^.;]*(?:if installed|or ordinary conversation)\b", after)):
            return "Optional"
    if kind in ("path", "quoted"):
        if re.search(r"\b(?:downloads? to|export(?:s|ed)? to|writes? (?:the )?(?:output|report|results?) to|generated (?:at|in))\s*$", before):
            return "Generated"
        if (sys.platform.startswith("linux") and label.startswith("~/Library/Application Support/")
                and "$xdg_state_home/" in before and "%localappdata%" in after):
            return "Not applicable"
    return "required"


def _fallback(tool, text, directory, home):
    if tool == "questionnaire" and re.search(
            r"If the `questionnaire` tool is not available, ask .*?(?:in normal text|in chat)", text, re.I):
        return "Use the numbered questions in chat."
    if tool.startswith(("archwiki_", "hyprwiki_")) and shutil.which("rg"):
        location = "/usr/share/doc/arch-wiki/html/en" if tool.startswith("archwiki_") else "~/.hyprwiki/content"
        if not re.search(r"Without them[^:\n]*:\s*```(?:bash|sh)\s+rg [^\n]*" + re.escape(location) + r"\s", text):
            return None
        folder = Path(location) if location.startswith("/") else _reference_target(
            home / location[2:], home, allow_external_folder=False)
        if folder and folder.is_dir() and os.access(folder, os.R_OK | os.X_OK):
            with os.scandir(folder) as entries:
                if next(entries, None):
                    return "Search the local docs with rg in " + location
    if tool == "repo_explorer_explore" and directory and shutil.which("python3"):
        _, _, fallback = text.partition("Without that tool")
        scripts = re.findall(r"\bpython3 (scripts/[^\s`'\"]+)", fallback)
        if 0 < len(scripts) <= 16 and all(re.fullmatch(r"scripts/[\w.-]+\.py", s) for s in scripts):
            for script in scripts:
                path = _reference_target(directory / script, home, allow_external_folder=False)
                if not path or not path.is_file() or not os.access(path, os.R_OK):
                    return None
            return "Python 3 and the documented fallback scripts are available."


def _tool_note(tool, text, directory, home, pi_tools, client):
    if tool == "image_gen":
        return Check("Unverified", tool, {"Check session": "image_gen requires image generation access in this session."}, True)
    entry = pi_tools.source(tool) if pi_tools and client in (None, "pi") else None
    try:
        fallback = _fallback(tool, text, directory, home)
    except (ValueError, OSError):
        fallback = None
    if fallback:
        evidence = f"{tool} · {fallback}"
        if entry:
            evidence += f" Pi source: {entry}"
        return Check("Fallback available", tool, {"Fallback available": evidence})
    if entry:
        return Check("Pi source match", tool, {"Check Pi session": f"{tool} · Found in {entry}"}, True)
    return Check("Unverified", tool, {"Client tool unverified": tool}, True)


def _registry_note(home, directory, label):
    if (not directory or directory.parts[-2:] != ("skills", "t3-environment-setup")
            or label != "~/.config/t3-environment-setup/environments.env"):
        return None
    override = os.environ.get("T3_ENVIRONMENTS_FILE")
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if override or (xdg and Path(xdg) != home / ".config"):
        path = Path(override) if override else Path(xdg) / "t3-environment-setup/environments.env"
        if str(path).startswith("~/"):
            path = home / str(path)[2:]
        state = "Configuration needed"
        if path.is_relative_to(home) and ".." not in path.parts:
            check = _path_note("~/" + str(path.relative_to(home)), home, explicit=False)
            if check.label == "Available" and "File " in check.detail:
                state = "Configured"
        key = "T3_ENVIRONMENTS_FILE" if override else "XDG_CONFIG_HOME"
        return Check(state, label, {state: f"Registry override via {key}"}, state != "Configured")
    if (home / label[2:]).is_symlink() or _path_note(label, home, explicit=False).label != "Missing":
        return None
    legacy = directory.parent.parent / ".env"
    if not legacy.is_relative_to(home) or ".." in legacy.parts:
        return None
    old = "~/" + str(legacy.relative_to(home))
    if (legacy.parent / "package.json").is_file() and _path_note(old, home, explicit=False).detail.startswith("Available here · File "):
        return Check("Configuration needed", label, {"Configuration needed": f"{label} absent. Legacy registry found at {old}."},
                     True, migration=(old, label))


def reference_notes(text: str, home: Path, pi_tools: PiToolIndex | None = None, *,
                    directory: Path | None = None, client: str | None = None) -> list[Check]:
    """Check references only for selected sources. Never run commands or show variable values."""
    notes = []
    seen = set()
    variables: dict[str, _Variable] = {}
    indirect = _indirect_expansions(text) if "${" in text else set()
    truncated = False
    codex = client == "codex" or (client is None and directory is not None
                                 and directory.is_relative_to(home / ".codex/skills/.system"))
    uses = {}
    fence_end = 0
    fenced = False
    for kind, label, reference, match in _references(text, indirect):
        usage = _usage(kind, label, match)
        if usage == "prose":
            continue
        if kind == "env":
            name = label.strip("${}")
            if codex and name == "CODEX_HOME":
                fenced ^= text.count("```", fence_end, match.start()) % 2 == 1
                fence_end = match.end()
            if name in variables:
                if usage != "required":
                    continue
                variable = variables[name]
                if label not in variable.spellings:
                    variable.spellings.append(label)
                use = _variable_use(match, indirect, codex, fenced)
                if use[0] in ("Shell expansion", "Missing") and use not in variable.uses:
                    variable.line = text.count("\n", 0, match.start()) + 1
                variable.uses.add(use)
                continue
        pos = len(notes)
        if reference in seen:
            if reference not in uses or usage != "required":
                continue
            pos = uses.pop(reference)
        elif len(seen) == _MAX_REFERENCES:
            truncated = True
            # Later uses can contradict a requirement already in the preview.
            if variables or uses:
                continue
            break
        seen.add(reference)
        if pos == len(notes):
            notes.append(None)
        line = text.count("\n", 0, match.start()) + 1
        if len(reference) > _MAX_LABEL or clean(reference) != reference:
            # Keep abbreviated menu entries distinct even for identical basenames.
            suffix = "… " + digest({"reference": reference})[:12]
            short = clean(reference[:_MAX_LABEL - len(suffix)]) + suffix
            if clean(reference) != reference:
                check = Check("Invalid text", short, {"Nonprinting characters": short}, True)
            elif kind in ("path", "quoted") and len(label) <= 4096:
                full = _path_note(label, home)
                check = replace(full, value=short, rows={key: short for key in full.rows})
            else:
                check = Check("Too long", short, {"Reference too long": short}, True)
            reference = short
        elif usage != "required":
            uses[reference] = pos
            evidence = {"Optional": "The instructions make this conditional.",
                        "Generated": "The instructions describe an output.",
                        "Not applicable": "This instruction applies to another operating system."}
            detail = f"{label} · {evidence[usage]}"
            if usage != "Not applicable":
                if kind in ("path", "quoted"):
                    detail += " " + _path_note(label, home).label + " here."
                elif kind in ("pi", "command"):
                    detail += " Found on PATH." if shutil.which(label) else " Absent from PATH."
                elif kind == "env":
                    detail += " Configured." if name in os.environ else " Unset here."
            check = Check(usage, label, {usage: detail})
        elif kind == "tool":
            check = _tool_note(label, text, directory, home, pi_tools, client)
        elif kind == "env":
            variable = _Variable([label], {_variable_use(match, indirect, codex, fenced)}, line)
            variables[name] = variable
            notes[pos] = variable
            continue
        elif kind in ("pi", "command"):
            status = "Available" if shutil.which(label) else "Missing"
            check = Check(status, label, {status + " on PATH": label}, status == "Missing")
        else:
            check = _path_note(label, home)
            if check.label == "Missing" or os.environ.get("T3_ENVIRONMENTS_FILE") or os.environ.get("XDG_CONFIG_HOME"):
                check = _registry_note(home, directory, label) or check
        notes[pos] = replace(check, references=(reference,), line=line)
    if variables:
        notes = _combine_defaults(notes, home)
    if truncated:
        more = f"See SKILL.md for more references beyond the first {_MAX_REFERENCES}."
        notes.append(Check("Check limit", "Additional references", {"Check limit": more}, True))
    return notes
