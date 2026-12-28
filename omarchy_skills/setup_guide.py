"""Describe per-client setup facts from an inventory that was already read.

This module runs no client, reads no client configuration and grants no
capability. Previews keep their own qualification.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile

from .catalog import LINK_CLIENTS, spec_from_dict
from .common import SkillError
from .environments import _BINARIES, Client
from .native_qualification import PACKAGES
from .runtime_policy import default_launch

LABELS = {
    "pi": "Pi", "omp": "OMP", "codex": "Codex CLI", "chatgpt-local": "ChatGPT desktop", "chatgpt-account": "ChatGPT account",
    "claude": "Claude Code", "claude-code-desktop": "Claude Code desktop", "claude-app": "Claude app", "gemini": "Gemini CLI",
    "gemini-consumer": "Gemini account", "antigravity-app": "Antigravity", "antigravity-cli": "Antigravity CLI",
    "antigravity-ide": "Antigravity IDE", "cursor": "Cursor", "opencode": "OpenCode", "t3": "T3 Code",
}
PROFILE_CLIENTS = ("pi", "omp")
MAX_PREFERENCE = 64 * 1024


def _feature(name, state, detail, action=""):
    return {"name": name, "state": state, "detail": detail, "action": action}


def _name(item):
    client = item["spec"]["client"]
    return f"{LABELS.get(client, client)} ({item['spec']['instance_id']})"


def _usable(row, binding, identity):
    """Whether the catalog's own checks support this assignment."""
    issues = row.get("link_issues") or {}
    # The catalog applies its own recheck rules to entries without a link issue.
    if identity in issues or identity in (row.get("assignment_issues") or {}):
        return False
    if identity in (row.get("linked_targets") or []):
        return True
    if binding is None or binding["exposure"] == "managed":
        return False
    # Entries without a managed link have no issue of their own. A failed source
    # check repeats its message in `warnings`; a broken sibling link does not.
    if row.get("link_integrity") == "needs attention" and set(issues.values()) <= set(row.get("warnings") or []):
        return False
    return True


def _assignments(library, identity):
    """Return usable, broken and legacy copy counts, whether one is an original, and broken skills Library does not mark."""
    usable = broken = legacy = 0
    unmarked = []
    origin = False
    for row in library:
        binding = next((value for value in row.get("bindings") or []
                        if value["environment_id"] == identity and value["exposure"] != "detached"), None)
        if binding is None and identity not in (row.get("linked_targets") or []) and identity not in (row.get("link_issues") or {}):
            continue
        if _usable(row, binding, identity):
            # A legacy copy cannot be linked or switched, so it completes no step.
            if row.get("mode") == "copy":
                legacy += 1
                continue
            usable += 1
            origin = origin or binding is not None and binding["exposure"] == "origin"
        else:
            broken += 1
            issue = (row.get("assignment_issues") or {}).get(identity)
            # A failed source check is a row warning, so Library marks it already.
            if issue is not None and issue not in (row.get("warnings") or []):
                unmarked.append(row["name"])
    return usable, broken, legacy, origin, unmarked


def _links(item, assignments, scope):
    usable, broken, legacy, origin, unmarked = assignments
    if item["availability"] in ("cloud", "manual"):
        return _feature("Links", "unsupported", "This app has no supported local skill folder. Manage its skills in the app itself.")
    if item["availability"] != "local":
        return _feature("Links", "missing", "The client was not found. Install it before you link skills to it.")
    if broken:
        detail = f"{broken} of {usable + broken + legacy} assigned skills {'needs' if broken == 1 else 'need'} attention. Select each affected skill in Library. For links, use Recheck links to restore a missing link or see why it is refused. For legacy copies, open Details."
        if unmarked:
            names = ", ".join(unmarked[:3]) + (f" and {len(unmarked) - 3} more" if len(unmarked) > 3 else "")
            detail += f" Library does not mark these for this client: {names}."
        return _feature("Links", "attention", detail, "repair")
    copies = f" {legacy} legacy {'copy remains' if legacy == 1 else 'copies remain'} in its folder. To replace one, choose Legacy cleanup in Library first, then link its original." if legacy else ""
    if usable:
        detail = f"{usable} catalog {'skill is' if usable == 1 else 'skills are'} assigned to this client."
        if origin:
            detail += " A skill that is already in its folder needs no link."
        return _feature("Links", "configured", detail + copies, "library")
    # The same choice as catalog._candidate, which decides again in the preview.
    destination = next((root for root in item["roots"] if root["destination_candidate"] and root["scope"] == scope), None)
    if item["spec"]["client"] not in LINK_CLIENTS or destination is None:
        engine = item["spec"].get("execution_client")
        step = f"Link skills to {LABELS.get(engine, engine)} instead, then check them in a new session." if engine else "Manage its skills in the client itself, or change the scope."
        return _feature("Links", "unsupported", "SyncAgentSkills has no supported link folder for this client in this scope. " + step)
    if destination["evidence"]["error"]:
        return _feature("Links", "attention", f"The skill folder cannot be read: {destination['evidence']['path']}. Check its permissions, then recheck.")
    return _feature("Links", "available", "No catalog skill is linked yet." + copies, "link")


def _native(item, cells):
    client = item["spec"]["client"]
    if client not in PACKAGES:
        return _feature("Native on/off", "unsupported", "SyncAgentSkills has no inspected native setting for this client.")
    if item["availability"] != "local":
        return _feature("Native on/off", "missing", "The client was not found.")
    if any(cell["configuredState"] == "drift" for cell in cells):
        return _feature("Native on/off", "attention", "A recorded native setting changed outside SyncAgentSkills. Review it in Library.", "native")
    if any(cell["configured"] for cell in cells):
        return _feature("Native on/off", "configured", "A native setting is saved. Running sessions may not use it yet.", "native")
    version = PACKAGES[client][1]
    release = f"Only release {version} is qualified." if version else "The preview checks the installed release."
    detail = f"{release} Preview the change in Library. The preview reads the installed package and tells you if it also needs a version inspection. It refuses other releases and extra policy layers."
    if client in PROFILE_CLIENTS:
        detail += " Configured packages or extensions, including setup-skills, and a shared WebUI store also block it."
    return _feature("Native on/off", "inspect", detail, "native")


def _default(item):
    return default_launch(spec_from_dict(item["spec"]), item["profile"])


def _profile_blockers(item, entries, candidates):
    """Name known consumers of the same saved-profile store that inspection always refuses."""
    store = item["runtime"]["store"]["physical"]
    names = [_name(other) for other in entries
             if other is not item and other["configured"] and other.get("runtime") and other["runtime"]["store"]["physical"] == store
             and (other["availability"] != "local" or not _default(other))]
    return names + (["Pi WebUI"] if "pi-webui" in candidates else [])


def _profile(item, entries, candidates, overrides, node, scope):
    client = item["spec"]["client"]
    if client not in PROFILE_CLIENTS:
        return _feature("Saved profile", "unsupported", "Saved profiles exist only for Pi and OMP.")
    command = "/skills" if client == "pi" else "/firstpick-skills"
    if scope != "user":
        return _feature("Saved profile", "unsupported", "Saved profiles are user-wide. Switch to user-wide in Scope & sources to inspect one.")
    needs = (f"Install these yourself: Node, @firstpick/pi-extension-setup-skills 0.3.1 and, in the same installation, @firstpick/pi-utils 0.3.3. "
             f"Configure the extension in {LABELS[client]}, run {command} there once to create the saved selection, then recheck.")
    if item["availability"] != "local":
        return _feature("Saved profile", "missing", "The client was not found. " + needs)
    manual = f"Use {command} in {LABELS[client]} to choose skills."
    if overrides:
        return _feature("Saved profile", "unsupported", f"This app was started with a custom setting: {', '.join(overrides)}. Start it without that setting to inspect the default profile. " + manual)
    if item["spec"]["instance_id"] not in candidates or not _default(item):
        return _feature("Saved profile", "unsupported", "Only the default local terminal profile is supported, without custom paths, modes or a custom store. " + manual)
    blockers = _profile_blockers(item, entries, candidates)
    if blockers:
        return _feature("Saved profile", "unsupported", f"The saved profile is shared with {', '.join(blockers)}, which is missing or not supported here. {manual}")
    if not node:
        return _feature("Saved profile", "missing", "Node was not found in the system path. " + needs)
    return _feature("Saved profile", "inspect", "Node was found. " + needs + " Inspect the profile to check the rest. A saved profile affects every project that uses its store.", "profile")


def _install(item):
    spec = item["spec"]
    client = spec["client"]
    if spec["host"] != "local":
        return f"This profile belongs to another computer ({spec['host']}), which is not checked from here. Open SyncAgentSkills there."
    if spec["execution_client"]:
        engine = LABELS.get(spec["execution_client"], spec["execution_client"])
        return f"{LABELS[client]} has no command to look for, so check this profile in {LABELS[client]} yourself. It runs {engine}: link skills to {engine}, then start a new {LABELS[client]} session."
    if spec["executable"]:
        return f"This profile uses its own program: {spec['executable']}. It is missing or cannot be run. Restore it yourself, then recheck."
    command = next(iter(_BINARIES.get(Client(client), ())), None)
    package = PACKAGES.get(client)
    if command is None:
        return f"Install {LABELS[client]} yourself, then recheck."
    text = f"Install {LABELS[client]} yourself, make sure the {command} command is in PATH, then recheck."
    if package:
        text += f" npm package: {package[0]}"
        text += f" (native on/off needs {package[1]})." if package[1] else "."
    return text


def _shared(item, configured):
    """Name configured clients that read the same skill folder."""
    def roots(value):
        # A symlinked folder has another path but the same readers.
        return {root["evidence"]["physical"] or root["evidence"]["path"] for root in value.get("roots", [])}

    own = roots(item)
    return sorted(_name(other) for other in configured if other is not item and own & roots(other))


def _legacy_copies(inventory):
    """Return discovered skill paths that are managed legacy copies, so Setup does not offer them as originals."""
    # A copy that was replaced by a link leads to an original, which stays on offer.
    owned = {value["path"] for value in inventory.get("deployments") or [] if value["kind"] == "legacy-copy" and not os.path.islink(value["path"])}
    return [row["path"] for row in inventory.get("skills") or [] if os.path.realpath(os.path.dirname(row["path"])) in owned] if owned else []


def describe(inventory: dict, scope: str = "user") -> dict:
    """Return client facts with states missing, available, configured, unsupported, inspect, attention or unknown."""
    entries = (inventory.get("environments") or {}).get("environments", [])
    library = inventory.get("library") or []
    cells = (inventory.get("nativeActivation") or {}).get("cells", [])
    profiles = inventory.get("runtimeProfiles") or {}
    candidates = {value["environmentId"] for value in profiles.get("candidates", [])}
    # Saved profiles look Node up on this same fixed path, not in the user's PATH.
    node = shutil.which("node", path=os.defpath) is not None
    configured = [item for item in entries if item["configured"] and item["availability"] == "local"]
    clients = []
    for item in entries:
        identity, client = item["spec"]["instance_id"], item["spec"]["client"]
        local = item["availability"] == "local"
        assignments = _assignments(library, identity)
        group = "detected" if local else "separate" if item["availability"] in ("cloud", "manual") else "missing"
        clients.append({
            "id": identity, "client": client, "label": LABELS.get(client, client), "group": group,
            "retained": item["configured"] and not local,
            "install": _install(item) if group == "missing" else "",
            "links": {"usable": assignments[0] if local else 0, "broken": assignments[1] if local else 0},
            "shared": _shared(item, configured) if local else [],
            "features": [
                _links(item, assignments, scope),
                _native(item, [value for value in cells if value["environmentId"] == identity]),
                _profile(item, entries, candidates, profiles.get("launchOverrides") or [], node, scope),
                _feature("Active in session", "unknown" if group != "missing" else "missing",
                         "Files cannot show what a session loaded. Start a new session and check its skill list."
                         if group != "missing" else "The client was not found."),
            ],
        })
    return {"clients": clients, "node": node, "legacyCopies": _legacy_copies(inventory)}


def _preference(ctx):
    return ctx.config / "sync-agent-skills" / "setup.json"


def _saved(path):
    """Return the saved preferences, or raise when the file holds anything else."""
    if not os.path.lexists(path):
        return {}
    if not path.is_file():
        raise ValueError("not a file")
    with path.open("rb") as stream:
        content = stream.read(MAX_PREFERENCE + 1)
    if len(content) > MAX_PREFERENCE:
        raise ValueError("too large")
    value = json.loads(content) if content.strip() else {}
    if not isinstance(value, dict):
        raise ValueError("not an object")
    return value


def auto_open(ctx) -> bool:
    try:
        return _saved(_preference(ctx)).get("autoOpen") is not False
    except (OSError, ValueError, RecursionError):
        return True


def save_auto_open(ctx, value) -> dict:
    """Save the user's choice for later starts. The only write that needs no preview, because it is app state."""
    if type(value) is not bool:
        raise SkillError("Invalid setup preference")
    # Resolving keeps a preference file that the user manages through a symlink.
    path = _preference(ctx).resolve(strict=False)
    try:
        saved = _saved(path)
        mode = path.stat().st_mode & 0o777 if path.exists() else 0o600
    except (OSError, ValueError, RecursionError) as exc:
        raise SkillError(f"The start choice was not saved, because {path} does not hold readable Setup preferences. Move or repair that file, then try again.") from exc
    content = (json.dumps({**saved, "autoOpen": value}) + "\n").encode("utf-8")
    if len(content) > MAX_PREFERENCE:
        raise SkillError(f"The start choice was not saved, because {path} would grow beyond {MAX_PREFERENCE} bytes and could not be read again. Shorten that file, then try again.")
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix=".setup-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(content)
            os.fchmod(stream.fileno(), mode)
        os.replace(name, path)
    except BaseException:
        os.unlink(name)
        raise
    return {"autoOpen": value}
