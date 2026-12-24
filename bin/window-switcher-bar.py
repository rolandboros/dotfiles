#!/usr/bin/env python3
"""Ablakváltó sáv a képernyő alján (Hyprland, GTK4 layer-shell).

Mivel minden ablak teljes képernyőn nyílik (hyprland.lua: "all-windows-fullscreen"), az egy
munkaterületen lévő ablakok egymást takarják. Ha az aktuális munkaterületen legalább KÉT ablak
van, az adott monitor alján megjelenik egy keskeny sáv, egy gombbal ablakonként:
  * bal klikk   = átváltás arra az ablakra (a misc.on_focus_under_fullscreen = 1 miatt
                  az lesz a teljes képernyős)
  * középső klikk = az ablak bezárása (megerősítéssel, a confirm-close.sh-n át)
  * görgetés    = előző / következő ablak
Egy ablaknál a sáv eltűnik.

Indítás: a hyprland.lua indítja; leállítás: pkill -f window-switcher-bar.py
"""
import json
import os
import socket
import subprocess
import sys
import threading

# A gtk4-layer-shell-nek a GTK előtt kell betöltődnie, ezért LD_PRELOAD-dal újraindítjuk magunkat.
LIB = "/usr/lib/libgtk4-layer-shell.so"
if "libgtk4-layer-shell" not in os.environ.get("LD_PRELOAD", ""):
    os.environ["LD_PRELOAD"] = (LIB + " " + os.environ.get("LD_PRELOAD", "")).strip()
    os.execv(sys.executable, [sys.executable] + sys.argv)

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402
from gi.repository import Gtk4LayerShell as LayerShell  # noqa: E402

MIN_WINDOWS = 2          # ennyi ablaktól jelenik meg a sáv
MAX_TITLE = 38           # ennyi karakter után levágjuk a címet
CONFIRM_CLOSE = os.path.expanduser("~/.local/bin/confirm-close.sh")

CSS = b"""
window.switcher { background: transparent; }
.bar {
    background: rgba(26, 11, 46, 0.82);
    border-top: 1px solid rgba(255, 45, 149, 0.55);
    padding: 3px 8px;
}
.bar button {
    font-family: "Roboto Condensed";
    font-size: 12px;
    color: #cdb8ff;
    background: rgba(255, 255, 255, 0.04);
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 1px 10px;
    margin: 0 3px;
    min-height: 20px;
    box-shadow: none;
}
.bar button:hover { background: rgba(255, 45, 149, 0.18); color: #fff0fa; }
.bar button.active {
    color: #fff0fa;
    background: rgba(255, 45, 149, 0.32);
    border-color: rgba(255, 45, 149, 0.85);
}
.bar button image { margin-right: 6px; }
"""


def hyprctl_json(what):
    try:
        out = subprocess.run(["hyprctl", "-j", what], capture_output=True, text=True, timeout=3).stdout
        return json.loads(out)
    except Exception:
        return []


def dispatch(lua):
    subprocess.Popen(["hyprctl", "dispatch", lua], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def focus(addr):
    dispatch(f'hl.dsp.focus({{ window = "address:{addr}" }})')


class MonitorBar:
    """Egy sáv egy monitorhoz."""

    def __init__(self, app, gdk_monitor, name):
        self.name = name
        self.addrs = []
        self.win = Gtk.ApplicationWindow(application=app)
        self.win.add_css_class("switcher")
        self.win.set_decorated(False)
        LayerShell.init_for_window(self.win)
        LayerShell.set_namespace(self.win, "window-switcher")
        LayerShell.set_layer(self.win, LayerShell.Layer.OVERLAY)   # a teljes képernyős ablak fölött is látszik
        LayerShell.set_monitor(self.win, gdk_monitor)
        for edge in (LayerShell.Edge.BOTTOM, LayerShell.Edge.LEFT, LayerShell.Edge.RIGHT):
            LayerShell.set_anchor(self.win, edge, True)
        LayerShell.set_exclusive_zone(self.win, 0)
        LayerShell.set_keyboard_mode(self.win, LayerShell.KeyboardMode.NONE)

        self.box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.box.add_css_class("bar")
        self.box.set_halign(Gtk.Align.FILL)
        inner = Gtk.CenterBox()
        self.buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        inner.set_center_widget(self.buttons)
        inner.set_hexpand(True)
        self.box.append(inner)
        self.win.set_child(self.box)

        scroll = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
        scroll.connect("scroll", self.on_scroll)
        self.box.add_controller(scroll)
        self.active = None

    def on_scroll(self, _ctl, _dx, dy):
        if not self.addrs:
            return False
        i = self.addrs.index(self.active) if self.active in self.addrs else 0
        i = (i + (1 if dy > 0 else -1)) % len(self.addrs)
        focus(self.addrs[i])
        return True

    def update(self, windows, active_addr):
        if len(windows) < MIN_WINDOWS:
            self.addrs = []
            self.win.set_visible(False)
            return
        addrs = [w["address"] for w in windows]
        sig = [(w["address"], w["title"], w["class"]) for w in windows]
        self.active = active_addr if active_addr in addrs else None
        if getattr(self, "_sig", None) != sig:
            self._sig = sig
            self.addrs = addrs
            child = self.buttons.get_first_child()
            while child:
                nxt = child.get_next_sibling()
                self.buttons.remove(child)
                child = nxt
            for w in windows:
                self.buttons.append(self.make_button(w))
        child, i = self.buttons.get_first_child(), 0
        while child:
            if self.addrs[i] == self.active:
                child.add_css_class("active")
            else:
                child.remove_css_class("active")
            child, i = child.get_next_sibling(), i + 1
        self.win.set_visible(True)

    def make_button(self, w):
        title = w["title"] or w["class"] or "?"
        if len(title) > MAX_TITLE:
            title = title[: MAX_TITLE - 1] + "…"
        content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        icon = Gtk.Image.new_from_icon_name(icon_for(w["class"]))
        icon.set_pixel_size(16)
        content.append(icon)
        content.append(Gtk.Label(label=title))
        btn = Gtk.Button()
        btn.set_child(content)
        btn.set_tooltip_text(f'{w["title"]}\n({w["class"]})')
        addr = w["address"]
        btn.connect("clicked", lambda *_: focus(addr))
        middle = Gtk.GestureClick(button=2)
        middle.connect("released", lambda *_: self.close(addr))
        btn.add_controller(middle)
        return btn

    @staticmethod
    def close(addr):
        focus(addr)
        if os.access(CONFIRM_CLOSE, os.X_OK):
            GLib.timeout_add(120, lambda: subprocess.Popen([CONFIRM_CLOSE]) and False)
        else:
            dispatch(f'hl.dsp.window.close({{ window = "address:{addr}" }})')


_icon_cache = {}


def icon_for(cls):
    """Ikonnév az ablak osztálya alapján (desktop fájl Icon= sora, különben általános ikon)."""
    if cls in _icon_cache:
        return _icon_cache[cls]
    theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
    name = "application-x-executable"
    candidates = [cls, cls.lower(), cls.split(".")[-1].lower()]
    dirs = [os.path.expanduser("~/.local/share/applications"), "/usr/share/applications"]
    for d in dirs:
        for c in (cls, cls.lower()):
            path = os.path.join(d, c + ".desktop")
            if os.path.isfile(path):
                try:
                    for line in open(path, encoding="utf-8", errors="ignore"):
                        if line.startswith("Icon="):
                            candidates.insert(0, line[5:].strip())
                            break
                except OSError:
                    pass
    for c in candidates:
        if c and (theme.has_icon(c) or os.path.isfile(c)):
            name = c
            break
    _icon_cache[cls] = name
    return name


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="local.window-switcher-bar")
        self.bars = {}
        self._pending = False

    def do_activate(self):
        css = Gtk.CssProvider()
        css.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.hold()
        monitors = Gdk.Display.get_default().get_monitors()
        monitors.connect("items-changed", lambda *_: self.rebuild())
        self.rebuild()
        threading.Thread(target=self.listen, daemon=True).start()

    def rebuild(self):
        for bar in self.bars.values():
            bar.win.destroy()
        self.bars = {}
        monitors = Gdk.Display.get_default().get_monitors()
        for i in range(monitors.get_n_items()):
            m = monitors.get_item(i)
            name = m.get_connector()
            if name:
                self.bars[name] = MonitorBar(self, m, name)
        self.refresh()

    def schedule(self):
        if not self._pending:
            self._pending = True
            GLib.timeout_add(40, self.refresh)

    def refresh(self):
        self._pending = False
        monitors = hyprctl_json("monitors")
        clients = hyprctl_json("clients")
        active = hyprctl_json("activewindow")
        active_addr = active.get("address") if isinstance(active, dict) else None
        for m in monitors:
            bar = self.bars.get(m.get("name"))
            if not bar:
                continue
            ws = m.get("activeWorkspace", {}).get("id")
            special = (m.get("specialWorkspace") or {}).get("id") or 0
            if special:
                ws = special
            wins = [c for c in clients
                    if c.get("workspace", {}).get("id") == ws and c.get("mapped") and not c.get("hidden")
                    and (c.get("class") or c.get("title"))]
            wins.sort(key=lambda c: (len(str(c.get("stableId") or "")), str(c.get("stableId") or c["address"])))   # nyitási sorrend, nem ugrál
            bar.update(wins, active_addr)
        return False

    def listen(self):
        sock_path = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "hypr",
                                 os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", ""), ".socket2.sock")
        relevant = ("openwindow", "closewindow", "movewindow", "workspace", "focusedmon",
                    "activewindow", "windowtitle", "fullscreen", "changefloatingmode",
                    "activespecial", "monitoradded", "monitorremoved", "minimized")
        while True:
            try:
                s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                s.connect(sock_path)
                buf = b""
                while True:
                    data = s.recv(4096)
                    if not data:
                        break
                    buf += data
                    *lines, buf = buf.split(b"\n")
                    if any(l.split(b">>")[0].decode(errors="ignore").startswith(relevant) for l in lines):
                        GLib.idle_add(self.schedule)
            except OSError:
                pass
            threading.Event().wait(2)


if __name__ == "__main__":
    App().run([])
