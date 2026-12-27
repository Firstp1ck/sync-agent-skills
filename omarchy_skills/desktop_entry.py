"""Add the application menu entry for a standalone installation that has none.

Only the desktop host calls this module. It creates one absent file and never
replaces, repairs or removes an existing entry.
"""
from __future__ import annotations

from contextlib import suppress
import os
import sys
import sysconfig
import tempfile
from dataclasses import dataclass
from pathlib import Path

APP_ID = "sync-agent-skills"
FILENAME = APP_ID + ".desktop"
IDENTITY = (
    ("Type", "Application"),
    ("Name", "SyncAgentSkills"),
    ("Comment", "Review and share unchanged local Agent Skills"),
    ("Exec", APP_ID),
    ("Icon", APP_ID),
    ("Terminal", "false"),
    ("Categories", "Development;"),
    ("Keywords", "AI;Agent;Skills;"),
    ("StartupNotify", "true"),
)


class EntryError(Exception):
    pass


@dataclass(frozen=True)
class Result:
    """`status` is created, present, removed or failed."""

    status: str
    path: str
    message: str


def _base(environ, key: str, default: Path) -> Path:
    # The XDG specification says relative values are invalid and must be ignored.
    value = environ.get(key, "")
    return Path(value) if os.path.isabs(value) else default


def application_dirs(environ=None, home: Path | None = None) -> tuple[Path, list[Path]]:
    """Return the user's applications directory and the system ones."""
    environ = os.environ if environ is None else environ
    home = Path.home() if home is None else home
    user = _base(environ, "XDG_DATA_HOME", home / ".local/share") / "applications"
    values = [value for value in environ.get("XDG_DATA_DIRS", "").split(":") if os.path.isabs(value)]
    return user, [Path(value) / "applications" for value in values or ["/usr/local/share", "/usr/share"]]


def _checked(value: str, label: str) -> str:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise EntryError(f"The {label} path is not valid UTF-8, so a menu entry cannot name it") from None
    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        raise EntryError(f"The {label} path contains a control character, so a menu entry cannot name it")
    return value


def _string(value: str) -> str:
    return value.replace("\\", "\\\\")


def _argument(value: str) -> str:
    quoted = "".join("\\" + character if character in '"`$\\' else character for character in value)
    # Exec is unescaped twice: as a desktop string first, then as a quoted argument.
    return _string('"' + quoted.replace("%", "%%") + '"')


def launch_command(argv0: str | None = None) -> list[str]:
    """Find the absolute command that starts this installation again."""
    checkout = Path(__file__).resolve().parent.parent / "bin" / APP_ID
    if checkout.is_file():
        # The checkout launcher uses `env python3`, which would leave a virtual environment.
        if not sys.executable:
            raise EntryError("Python did not report its own path, so no menu command could be built")
        return [sys.executable, str(checkout)]
    started = Path(os.path.abspath(sys.argv[0] if argv0 is None else argv0))
    for script in (started, Path(sysconfig.get_path("scripts")) / APP_ID):
        if script.name == APP_ID and script.is_file() and os.access(script, os.X_OK):
            return [str(script)]
    raise EntryError(f"No {APP_ID} launcher was found for this installation")


def render(command: list[str], icon: Path) -> str:
    for part in command:
        _checked(part, "launcher")
    if "=" in command[0] or "%" in command[0]:
        raise EntryError(f"Menu entries cannot start a program whose path contains '=' or '%': {command[0]}")
    values = dict(IDENTITY)
    values["Exec"] = " ".join(_argument(part) for part in command)
    values["Icon"] = _string(_checked(str(icon), "icon"))
    lines = [f"{key}={value}" for key, value in values.items()]
    if os.access(command[-1], os.X_OK):
        # Menus hide the entry once a moved or deleted installation makes it useless.
        lines.append("TryExec=" + _string(command[-1]))
    return "\n".join(["[Desktop Entry]", *lines, ""])


def _publish(path: Path, content: str) -> bool:
    """Create `path` with complete content. Return False when it already exists."""
    descriptor, name = tempfile.mkstemp(prefix=f".{APP_ID}-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(content.encode("utf-8"))
            stream.flush()
            os.fchmod(stream.fileno(), 0o644)
            os.fsync(stream.fileno())
        # A hard link fails when the name exists, unlike a rename, which would replace it.
        os.link(name, path)
        return True
    except FileExistsError:
        return False
    finally:
        os.unlink(name)


def _marker(environ, home: Path) -> Path:
    return _base(environ, "XDG_CONFIG_HOME", home / ".config") / APP_ID / "menu-entry"


def register(*, force=False, environ=None, home: Path | None = None, argv0: str | None = None, icon: Path | None = None) -> Result:
    """Create the user's menu entry if no entry exists.

    A marker records the creation, so a user who deletes the entry keeps it
    deleted. `force` is the user's explicit request to add it again.
    """
    environ = os.environ if environ is None else environ
    path = None
    try:
        home = Path.home() if home is None else home
        user, system = application_dirs(environ, home)
        path = user / FILENAME
        for candidate in (path, *(directory / FILENAME for directory in system)):
            # lexists also honors a dangling link, which can be a deliberate choice.
            if os.path.lexists(candidate):
                return Result("present", str(candidate), "The application menu already has a SyncAgentSkills entry.")
        marker = _marker(environ, home)
        if not force and os.path.lexists(marker):
            return Result("removed", str(path), "You removed the menu entry earlier, so it was not added again.")
        content = render(launch_command(argv0), icon or Path(__file__).resolve().parent / "qml" / (APP_ID + ".svg"))
        user.mkdir(parents=True, exist_ok=True)
        if not _publish(path, content):
            return Result("present", str(path), "The application menu already has a SyncAgentSkills entry.")
    except (EntryError, OSError, RuntimeError, ValueError) as exc:
        reason = exc.strerror if isinstance(exc, OSError) and exc.strerror else str(exc)
        where = f" at {path}" if path else ""
        return Result("failed", str(path or ""), f"Could not add the menu entry{where}: {reason}. The app still works. Fix the cause, then add the entry from Setup.")
    message = "SyncAgentSkills was added to your application menu."
    try:
        # Only its existence counts. An existing name may be a link to a file the user owns.
        if not os.path.lexists(marker):
            marker.parent.mkdir(parents=True, exist_ok=True)
            with suppress(FileExistsError), marker.open("x", encoding="utf-8") as stream:
                stream.write(f"{path}\n")
    except OSError as exc:
        message += f" Its record could not be saved ({exc.strerror}), so a deleted entry will be added again on the next start."
    return Result("created", str(path), message)
