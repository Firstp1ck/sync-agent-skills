"""Expose application menu registration to the desktop window."""
from __future__ import annotations

from PySide6.QtCore import QObject, Property, Signal, Slot

from . import desktop_entry


class MenuEntry(QObject):
    changed = Signal()

    def __init__(self, backend, parent=None):
        super().__init__(parent)
        self._result = desktop_entry.Result("pending", "", "")
        self._backend = backend
        backend.completed.connect(self._started)

    def _started(self, result):
        # An inventory proves that this installation works, so its launcher is worth keeping.
        if isinstance(result, dict) and "skills" in result:
            self._backend.completed.disconnect(self._started)
            self._set(desktop_entry.register())

    def _set(self, result):
        self._result = result
        self.changed.emit()

    @Property(str, notify=changed)
    def status(self):
        return self._result.status

    @Property(str, notify=changed)
    def path(self):
        return self._result.path

    @Property(str, notify=changed)
    def message(self):
        return self._result.message

    @Slot()
    def add(self):
        self._set(desktop_entry.register(force=True))
