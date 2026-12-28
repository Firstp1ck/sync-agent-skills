"""Live light or dark preference for the standalone window.

The XDG portal comes first because Qt's own value depends on the platform theme
plugin, so one app could start light from a menu and dark from a terminal.
"""
from __future__ import annotations

from PySide6.QtCore import QObject, Property, Qt, QTimer, Signal, Slot

try:
    from PySide6.QtCore import SLOT
    from PySide6.QtDBus import QDBusConnection, QDBusMessage, QDBusPendingCallWatcher, QDBusVariant
except ImportError:  # QtDBus is absent on some platforms and minimal builds.
    QDBusConnection = None

SERVICE = "org.freedesktop.portal.Desktop"
PATH = "/org/freedesktop/portal/desktop"
INTERFACE = "org.freedesktop.portal.Settings"
NAMESPACE, KEY = "org.freedesktop.appearance", "color-scheme"
PORTAL_TIMEOUT_MS = 3000


class Appearance(QObject):
    lightChanged = Signal()

    def __init__(self, hints, parent=None, *, bus=None):
        super().__init__(parent)
        self._hints = hints
        self._portal = 0
        self._light = False
        self._bus = None
        hints.colorSchemeChanged.connect(self._update)
        self._update()
        if QDBusConnection is not None:
            bus = QDBusConnection.sessionBus() if bus is None else bus
            if bus.isConnected():
                self._bus = bus
                bus.connect(SERVICE, PATH, INTERFACE, "SettingChanged", self, SLOT("portalChanged(QString,QString,QDBusVariant)"))
                # Read is deprecated but every portal version has it; ReadOne needs version 2.
                # Qt queues host registration during startup. An earlier settings
                # call would bind this connection to an anonymous app ID.
                QTimer.singleShot(0, self, lambda: self._read("ReadOne", fallback="Read"))

    @Property(bool, notify=lightChanged)
    def light(self):
        return self._light

    def _read(self, method, fallback=None):
        message = QDBusMessage.createMethodCall(SERVICE, PATH, INTERFACE, method)
        message.setArguments([NAMESPACE, KEY])
        watcher = QDBusPendingCallWatcher(self._bus.asyncCall(message, PORTAL_TIMEOUT_MS), self)

        def finished():
            reply = watcher.reply()
            if reply.type() == QDBusMessage.MessageType.ReplyMessage and reply.arguments():
                self._accept(reply.arguments()[0])
            elif fallback:
                self._read(fallback)
            watcher.deleteLater()

        watcher.finished.connect(finished)

    @Slot(str, str, "QDBusVariant")
    def portalChanged(self, namespace, key, value):
        if (namespace, key) == (NAMESPACE, KEY):
            self._accept(value)

    def _accept(self, value):
        for _ in range(3):  # Read wraps its variant in a second one.
            if not isinstance(value, QDBusVariant):
                break
            value = value.variant()
        if type(value) is int and value in (0, 1, 2):
            self._portal = value
            self._update()

    def _update(self, *_):
        if self._portal:
            light = self._portal == 2
        else:
            scheme = self._hints.colorScheme()
            if scheme == Qt.ColorScheme.Unknown:
                return  # Keep the last valid value; an unknown preference is not light.
            light = scheme == Qt.ColorScheme.Light
        if light != self._light:
            self._light = light
            self.lightChanged.emit()
