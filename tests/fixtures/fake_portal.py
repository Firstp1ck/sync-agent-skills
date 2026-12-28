"""Settings portal stand-in for a private bus: each stdin line sets the next value."""
import sys
import threading

from gi.repository import Gio, GLib

LEGACY = "--legacy" in sys.argv
XML = """<node><interface name="org.freedesktop.portal.Settings">
<method name="ReadOne"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/></method>
<method name="Read"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/></method>
<signal name="SettingChanged"><arg type="s"/><arg type="s"/><arg type="v"/></signal></interface></node>"""
PATH, NAME = "/org/freedesktop/portal/desktop", "org.freedesktop.portal.Settings"
value = GLib.Variant.parse(None, sys.stdin.readline().strip(), None, None)
loop = GLib.MainLoop()


def called(connection, sender, path, interface, method, parameters, invocation):
    if method == "ReadOne" and LEGACY:
        invocation.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", "old portal")
    else:
        reply = GLib.Variant("v", value) if method == "Read" else value
        invocation.return_value(GLib.Variant("(v)", (reply,)))


def acquired(connection, name):
    connection.register_object(PATH, Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0], called, None, None)

    def changed(line):
        global value
        value = GLib.Variant.parse(None, line, None, None)
        connection.emit_signal(None, PATH, NAME, "SettingChanged",
                               GLib.Variant("(ssv)", ("org.freedesktop.appearance", "color-scheme", value)))

    def read():
        for line in sys.stdin:
            GLib.idle_add(changed, line.strip())
        GLib.idle_add(loop.quit)

    threading.Thread(target=read, daemon=True).start()


Gio.bus_own_name(Gio.BusType.SESSION, "org.freedesktop.portal.Desktop", Gio.BusNameOwnerFlags.NONE,
                 acquired, lambda *_: print("ready", flush=True), lambda *_: loop.quit())
loop.run()
