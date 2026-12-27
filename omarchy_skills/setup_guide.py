"""Describe per-client setup facts from an inventory that was already read.

This module runs no client, reads no client configuration and grants no
capability. Previews keep their own qualification.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile

from .common import SkillError
from .environments import _BINARIES, Client
from .native_qualification import PACKAGES

LABELS = {
    "pi": "Pi", "omp": "OMP", "codex": "Codex CLI", "chatgpt-local": "ChatGPT desktop", "chatgpt-account": "ChatGPT account",
    "claude": "Claude Code", "claude-code-desktop": "Claude Code desktop", "claude-app": "Claude app", "gemini": "Gemini CLI",
    "gemini-consumer": "Gemini account", "antigravity-app": "Antigravity", "antigravity-cli": "Antigravity CLI",
    "antigravity-ide": "Antigravity IDE", "cursor": "Cursor", "opencode": "OpenCode", "t3": "T3 Code",
}
PROFILE_CLIENTS = ("pi", "omp")


def _feature(name, state, detail, action=""):
    return {"name": name, "state": state, "detail": detail, "action": action}


def _links(item, bindings):
    if item["availability"] in ("cloud", "manual"):
        return _feature("Links", "unsupported", "This app has no supported local skill folder. Manage its skills in the app itself.")
    if bindings:
        count = len({binding["source_id"] for binding in bindings})
        detail = f"{count} catalog {'skill is' if count == 1 else 'skills are'} assigned to this client."
        if any(binding["exposure"] == "origin" for binding in bindings):
            detail += " A skill that is already in its folder needs no link."
        return _feature("Links", "configured", detail, "library")
    if item["availability"] != "local":
        return _feature("Links", "missing", "The client was not found. Install it before you link skills to it.")
    return _feature("Links", "available", "No catalog skill is linked yet.", "link")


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
    detail = f"{release} Inspect the version in Library, then preview. The preview refuses other releases and extra policy layers."
    if client in PROFILE_CLIENTS:
        detail += " Configured packages or extensions, including setup-skills, and a shared WebUI store also block it."
    return _feature("Native on/off", "inspect", detail, "native")


def _profile(item, candidates, node):
    client = item["spec"]["client"]
    if client not in PROFILE_CLIENTS:
        return _feature("Saved profile", "unsupported", "Saved profiles exist only for Pi and OMP.")
    needs = "Needs Node, setup-skills 0.3.1 and pi-utils 0.3.3, which you install and configure yourself."
    if item["availability"] != "local":
        return _feature("Saved profile", "missing", "The client was not found. " + needs)
    if not node:
        return _feature("Saved profile", "missing", "Node was not found in the system path. " + needs)
    if item["spec"]["instance_id"] not in candidates:
        return _feature("Saved profile", "unsupported", "This client profile is not a supported context for saved profiles.")
    return _feature("Saved profile", "inspect", needs + " Node was found. Inspect the profile to check the rest. A saved profile affects every project that uses its store.", "profile")


def _install(client):
    command = next(iter(_BINARIES.get(Client(client), ())), None)
    package = PACKAGES.get(client)
    if command is None:
        return ""
    text = f"Install {LABELS[client]} yourself, make sure the {command} command is in PATH, then recheck."
    if package:
        text += f" npm package: {package[0]}"
        text += f" (native on/off needs {package[1]})." if package[1] else "."
    return text


def _shared(item, configured):
    """Name configured clients that read the same skill folder."""
    def roots(value):
        return {root["evidence"]["path"] for root in value.get("roots", [])}

    own = roots(item)
    return sorted(LABELS.get(other["spec"]["client"], other["spec"]["client"]) + f" ({other['spec']['instance_id']})"
                  for other in configured if other is not item and own & roots(other))


def describe(inventory: dict) -> dict:
    """Return client facts with states missing, available, configured, unsupported, inspect, attention or unknown."""
    entries = (inventory.get("environments") or {}).get("environments", [])
    bindings = [binding for binding in inventory.get("bindings", []) if binding.get("exposure") != "detached"]
    cells = (inventory.get("nativeActivation") or {}).get("cells", [])
    candidates = {value["environmentId"] for value in (inventory.get("runtimeProfiles") or {}).get("candidates", [])}
    # Saved profiles look Node up on this same fixed path, not in the user's PATH.
    node = shutil.which("node", path=os.defpath) is not None
    configured = [item for item in entries if item["configured"] and item["availability"] == "local"]
    clients = []
    for item in entries:
        identity, client = item["spec"]["instance_id"], item["spec"]["client"]
        local = item["availability"] == "local"
        group = "detected" if local else "separate" if item["availability"] in ("cloud", "manual") else "missing"
        clients.append({
            "id": identity, "client": client, "label": LABELS.get(client, client), "group": group,
            "retained": item["configured"] and not local,
            "install": "" if local or item["availability"] == "cloud" else _install(client) if group == "missing" else "",
            "shared": _shared(item, configured) if local else [],
            "features": [
                _links(item, [value for value in bindings if value["environment_id"] == identity]),
                _native(item, [value for value in cells if value["environmentId"] == identity]),
                _profile(item, candidates, node),
                _feature("Active in session", "unknown" if group != "missing" else "missing",
                         "Files cannot show what a session loaded. Start a new session and check its skill list."
                         if group != "missing" else "The client was not found."),
            ],
        })
    return {"clients": clients, "node": node}


def _preference(ctx):
    return ctx.config / "sync-agent-skills" / "setup.json"


def auto_open(ctx) -> bool:
    try:
        with _preference(ctx).open("rb") as stream:
            value = json.loads(stream.read(4096))
    except (OSError, ValueError, RecursionError):
        return True
    return not (isinstance(value, dict) and value.get("autoOpen") is False)


def save_auto_open(ctx, value) -> dict:
    """Save the user's choice for later starts. The only write that needs no preview, because it is app state."""
    if type(value) is not bool:
        raise SkillError("Invalid setup preference")
    # Resolving keeps a preference file that the user manages through a symlink.
    path = _preference(ctx).resolve(strict=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix=".setup-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump({"autoOpen": value}, stream)
            stream.write("\n")
        os.replace(name, path)
    except BaseException:
        os.unlink(name)
        raise
    return {"autoOpen": value}
