#!/usr/bin/env python3
"""Ocean Beach 1985 – a laptop-háttér neonjai a Spotify zenéjére lüktetnek.

Működés:
  * Csak akkor dolgozik, ha a Spotify éppen lejátszik (playerctl) ÉS a háttér
    már a kimerevített feliratos képen áll (mpv eof-reached).
  * A Spotify saját hangfolyamát figyeli (parec --monitor-stream), így más
    hangok nem zavarják be; ha azt nem találja, a hangkimenet monitorát használja.
  * Lábdob (35–100 Hz ütés)        → az autó alatti neon és a tükröződése (overlay 1)
  * Pergő (150–300 Hz test + 1,8–7 kHz zörej egyszerre) → az "1985" fénye (overlay 2)
  * Ének, gitár (300–3000 Hz: hangerő + a hangok/szótagok kezdete) → a karosszéria
    csíkjai, matricája (overlay 3) – lágyan hullámzik, nem villog
  * Az overlay-képek előre renderelt fényerőszintek: ~/.local/share/ocean-beach

Indítás: a hyprland.lua indítja; leállítás: pkill -f ocean-beat.py
"""
import json
import math
import os
import select
import socket
import subprocess
import sys
import threading
import time

import numpy as np

SOCK = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "mpvpaper.sock")
DATA = os.path.expanduser("~/.local/share/ocean-beach")
WALLS = os.path.expanduser("~/Pictures/wallpapers")
STILL = "ocean_beach_1985_still30.mp4"   # 30 fps-es álló kép (a fények is 30 Hz-cel frissülnek)
LEVELS = 16
DRAW_HZ = 30           # fényfrissítés / mp (a CPU-terhelés ezzel arányos)
RATE = 22050
HOP = 128              # ~6 ms – legalább ennyi új minta kell egy frissítéshez
FFT_N = 1024           # ~46 ms elemzőablak (a hangkésleltetés miatt belefér; a mély hangokhoz kell)
SNARE_THRESHOLD = 0.24 # pergő érzékenység (0–1; nagyobb = csak az erős pergőütésre villan)
KICK_THRESHOLD = 0.30  # lábdob érzékenység (0–1; nagyobb = csak az erős lábdobra pumpál)
VIDEO_W = 1920         # az overlay-koordináták ebben a szélességben vannak (mindkét kijelzőnél)
SOCK_HDMI = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "mpvpaper-hdmi.sock")
STILL_HDMI = "ocean_beach_monitor_still30.mp4"   # a külső monitor 4K álló képe (30 fps – a 4K-s újrarajzolás drága)
HDMI_OUT = "HDMI-A-1"

# ---------- mpv IPC ----------------------------------------------------------

class Mpv:
    def __init__(self, sock=SOCK):
        self.sock = sock
        self.s = None
        self.buf = b""
        self.rid = 0

    def connect(self):
        if self.s:
            return True
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.settimeout(0.5)
            s.connect(self.sock)
            self.s, self.buf = s, b""
            return True
        except OSError:
            self.s = None
            return False

    def close(self):
        if self.s:
            try:
                self.s.close()
            except OSError:
                pass
        self.s = None

    def cmd(self, *args, wait=False):
        if not self.connect():
            return None
        self.rid += 1
        rid = self.rid
        try:
            self.s.sendall((json.dumps({"command": list(args), "request_id": rid}) + "\n").encode())
            if not wait:
                self._drain()
                return None
            end = time.time() + 0.5
            while time.time() < end:
                for msg in self._lines():
                    if msg.get("request_id") == rid:
                        return msg
                try:
                    chunk = self.s.recv(65536)
                except socket.timeout:
                    continue
                if not chunk:
                    raise OSError("closed")
                self.buf += chunk
        except OSError:
            self.close()
        return None

    def _lines(self):
        out = []
        while b"\n" in self.buf:
            line, self.buf = self.buf.split(b"\n", 1)
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
        return out

    def _drain(self):
        self.s.setblocking(False)
        try:
            while True:
                chunk = self.s.recv(65536)
                if not chunk:
                    raise OSError("closed")
                self.buf += chunk
        except BlockingIOError:
            pass
        finally:
            self.s.settimeout(0.5)
        self._lines()

    def prop(self, name):
        r = self.cmd("get_property", name, wait=True)
        return r.get("data") if r and r.get("error") == "success" else None


# ---------- overlay layers ---------------------------------------------------

class Layer:
    def __init__(self, oid, sub):
        self.oid = oid
        self.dir = os.path.join(DATA, sub)
        with open(os.path.join(self.dir, "geom")) as f:
            self.w, self.h, self.x, self.y = map(int, f.read().split())
        self.level = 0

    def show(self, mpv, level, scale):
        level = max(0, min(LEVELS, level))
        if level == self.level:
            return
        # holtsáv: az 1 szintnyi apró változás nem ér egy újrarajzolást (az a drága rész),
        # kivéve a felfutást (villanás) és a teljes kialvást
        if (self.level is not None and self.level >= 0 and abs(level - self.level) < 2
                and level < self.level and level != 0):
            return
        self.level = level
        if level == 0:
            mpv.cmd("overlay-remove", self.oid)
            return
        path = os.path.join(self.dir, "%02d.raw" % level)
        mpv.cmd("overlay-add", self.oid,
                round(self.x * scale), round(self.y * scale), path, 0, "bgra",
                self.w, self.h, self.w * 4,
                round(self.w * scale), round(self.h * scale))

    def clear(self, mpv):
        self.level = -1
        self.show(mpv, 0, 1)


# ---------- audio ------------------------------------------------------------

import ocean_player


def spotify_stream_index():
    try:
        out = subprocess.run(["pactl", "-f", "json", "list", "sink-inputs"],
                             capture_output=True, text=True, timeout=2).stdout
        for si in json.loads(out or "[]"):
            p = si.get("properties", {})
            names = " ".join(str(p.get(k, "")) for k in
                             ("application.name", "application.process.binary", "node.name")).lower()
            if ocean_player.is_winamp_stream(names):
                return "winamp"          # több folyama is lehet: a késleltetett kimenet monitorát figyeljük
            if "spotify" in names:
                return si.get("index")
    except Exception:
        pass
    return None


def start_capture():
    # kis puffer = kis késleltetés
    base = ["parec", "--format=s16le", "--channels=1", "--rate=%d" % RATE,
            "--latency-msec=10", "--process-time-msec=5", "--raw", "--client-name=ocean-beat"]
    idx = spotify_stream_index()
    if idx == "winamp":
        args = base + ["--device=%s.monitor" % DELAY_SINK]
    elif idx is not None:
        args = base + ["--monitor-stream=%d" % idx]
    else:
        args = base + ["--device=@DEFAULT_MONITOR@"]
    return subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)


DELAY_FILE = os.path.expanduser("~/.config/ocean-beach/delay_ms")
OFF_FLAG = os.path.expanduser("~/.config/ocean-beach/lights_off")   # ha létezik: nincs villogás
DELAY_SINK = "ocean_delay"
DEFAULT_DELAY_MS = 80


def read_delay_ms():
    try:
        with open(DELAY_FILE) as f:
            return max(0, min(500, int(float(f.read().strip()))))
    except (OSError, ValueError):
        return DEFAULT_DELAY_MS


def pactl_json(*what):
    out = subprocess.run(["pactl", "-f", "json", "list", *what],
                         capture_output=True, text=True, timeout=2).stdout
    return json.loads(out or "[]")


class SpotifyWatch(threading.Thread):
    """Külön szálon:
      * figyeli, hogy a Spotify lejátszik-e (playerctl),
      * fenntart egy késleltetett virtuális hangkimenetet (pipewire-pulse modulok), és a Spotify
        hangját arra irányítja. A fényvezérlő a késleltetés ELŐTT hallja a hangot,
        így a villanásnak van ideje pontosan a hanggal egyszerre megjelenni.
        A késés: ~/.config/ocean-beach/delay_ms (ocean-sync paranccsal állítható)."""
    def __init__(self):
        super().__init__(daemon=True)
        self.playing = False
        self.loop_delay = None
        self.last_mod_check = 0.0
        self.last_route = 0.0

    # A késleltetett kimenetet a hangszerver (pipewire-pulse) tartja fenn, két modullal:
    #   1) egy virtuális hangkimenet (null-sink) "ocean_delay" – ide szól a Spotify,
    #   2) egy loopback, ami ennek a hangját késleltetve a rendes hangszóróra küldi.
    # Ezek a program újraindulásakor sem tűnnek el, így a Spotify nem áll meg
    # (ha a kimenete megszűnik, a Spotify szünetre vált). Késés-állításkor csak a
    # loopback cserélődik, a Spotify kimenete marad – legfeljebb egy pillanatnyi hangszünet.
    def _modules(self):
        # a JSON-lista nem tartalmazza a modul sorszámát, ezért a rövid listát olvassuk
        try:
            out = subprocess.run(["pactl", "list", "short", "modules"], capture_output=True,
                                 text=True, timeout=2).stdout
        except Exception:
            return []
        mods = []
        for line in out.splitlines():
            parts = line.split("\t")
            if len(parts) >= 2:
                mods.append({"index": parts[0], "name": parts[1],
                             "argument": parts[2] if len(parts) > 2 else ""})
        return mods

    def ensure_loopback(self):
        d = read_delay_ms()
        # 5 mp-enként (vagy késés-változáskor) ellenőrzi, hogy megvannak-e a modulok
        if d == self.loop_delay and time.time() - self.last_mod_check < 5:
            return
        self.last_mod_check = time.time()
        mods = self._modules()
        if not any(m.get("name") == "module-null-sink" and
                   "sink_name=%s" % DELAY_SINK in (m.get("argument") or "") for m in mods):
            subprocess.run(["pactl", "load-module", "module-null-sink", "sink_name=%s" % DELAY_SINK,
                            "sink_properties='device.description=Ocean_Beach_kesleltetett "
                            "node.virtual=true priority.session=1'"],
                           capture_output=True, timeout=3)
            self.last_route = 0.0
        loops = [m for m in mods if m.get("name") == "module-loopback" and
                 "source=%s.monitor" % DELAY_SINK in (m.get("argument") or "")]
        want = "latency_msec=%d" % d
        good = [m for m in loops if want in (m.get("argument") or "").split()]
        keep = good[0] if good else None
        for m in loops:
            if m is not keep:
                subprocess.run(["pactl", "unload-module", str(m["index"])], capture_output=True, timeout=3)
        if not good:
            subprocess.run(["pactl", "load-module", "module-loopback",
                            "source=%s.monitor" % DELAY_SINK, want, "source_dont_move=true"],
                           capture_output=True, timeout=3)
        self.loop_delay = d

    def stop_loopback(self):
        # szándékosan nem bontjuk le: a zene a program leállása után is szóljon
        pass

    def route_spotify(self):
        sinks = {si["name"]: si["index"] for si in pactl_json("sinks")}
        target = sinks.get(DELAY_SINK)
        if target is None:
            return
        for si in pactl_json("sink-inputs"):
            p = si.get("properties", {})
            names = " ".join(str(p.get(k, "")) for k in
                             ("application.name", "application.process.binary", "node.name")).lower()
            if ocean_player.is_music_stream(names) and si.get("sink") != target:
                subprocess.run(["pactl", "move-sink-input", str(si["index"]), DELAY_SINK],
                               capture_output=True, timeout=2)

    def keep_monitor_wallpaper(self):
        """Ha a külső monitor be van dugva, de nincs rajta háttér (pl. visszadugás után),
        elindítja a monitor-wallpaper.sh-t."""
        try:
            mons = json.loads(subprocess.run(["hyprctl", "monitors", "-j"], capture_output=True,
                                             text=True, timeout=2).stdout or "[]")
        except Exception:
            return
        if not any(m.get("name") == HDMI_OUT for m in mons):
            return
        for pid in subprocess.run(["pgrep", "-x", "mpvpaper"], capture_output=True,
                                  text=True).stdout.split():
            try:
                with open("/proc/%s/cmdline" % pid, "rb") as f:
                    if HDMI_OUT.encode() in f.read().split(b"\0"):
                        return
            except OSError:
                pass
        subprocess.Popen([os.path.expanduser("~/.local/bin/monitor-wallpaper.sh"), HDMI_OUT],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

    def run(self):
        last_mon = 0.0
        while True:
            if time.time() - last_mon > 3.0:
                last_mon = time.time()
                self.keep_monitor_wallpaper()
            try:
                r = subprocess.run(["playerctl", "-p", ocean_player.active_player(), "status"],
                                   capture_output=True, text=True, timeout=1)
                self.playing = r.stdout.strip() == "Playing"
                if r.stdout.strip() in ("Playing", "Paused"):
                    self.ensure_loopback()
                    if time.time() - self.last_route > 2.0:
                        self.last_route = time.time()
                        self.route_spotify()
            except Exception:
                self.playing = False
            time.sleep(0.4)


# ---------- main loop --------------------------------------------------------

class Onset:
    """Egy frekvenciasáv hirtelen felfutása (ütés), önállóan normalizálva."""
    def __init__(self, bins, hist=4):
        self.bins, self.hist_n, self.hist, self.peak = bins, hist, [], 1e-9

    def __call__(self, spec, dt):
        e = float(np.mean(spec[self.bins] ** 2))
        self.hist.append(e)
        if len(self.hist) > self.hist_n:
            self.hist.pop(0)
        f = max(0.0, e - min(self.hist))
        self.peak = max(f, self.peak * math.exp(-dt / 5.0), 1e-9)
        return f / self.peak


class Level:
    """Egy sáv hangereje 0–1 között, a dal saját dinamikájához igazítva
    (lassan követett alsó és felső határ, logaritmikus skálán)."""
    def __init__(self, bins):
        self.bins, self.lo, self.hi = bins, None, None

    def __call__(self, spec, dt):
        v = math.log10(float(np.mean(spec[self.bins] ** 2)) + 1e-12)
        if self.lo is None:
            self.lo, self.hi = v - 1.0, v
        # néhány másodperces ablakhoz igazodik: a frázisok erősödése/halkulása látszik,
        # nem csak az, hogy "szól-e a gitár" (sűrű rocknál az mindig szól)
        self.hi = max(v, self.hi - dt * 0.35)
        self.lo = min(v, self.lo + dt * 0.35)
        if self.hi - self.lo < 0.6:
            self.lo = self.hi - 0.6
        return max(0.0, min(1.0, (v - self.lo) / (self.hi - self.lo)))


def env_step(env, target, dt, attack, release):
    """Valósághű fény: gyors felfutás, lassabb kihunyás (időállandók mp-ben)."""
    tau = attack if target > env else release
    return env + (target - env) * (1.0 - math.exp(-dt / tau)) if tau > 0 else target


class Screen:
    """Egy kijelző háttérlejátszója a saját fényrétegeivel.
    kick/snare/melody: Layer-ek, amelyek a lábdobra / pergőre / dallamra reagálnak."""
    def __init__(self, name, sock, still, kick, snare, melody, eof_counts):
        self.name, self.still, self.eof_counts = name, still, eof_counts
        self.mpv = Mpv(sock)
        self.kick, self.snare, self.melody = kick, snare, melody
        self.layers = (kick, snare, melody)
        self.active = False
        self.scale = 1.0

    def on_still(self):
        if not self.mpv.connect():
            return False
        if not self.eof_counts:
            return True      # a monitoron mindig az álló kép megy (aktiváláskor betöltjük)
        path = self.mpv.prop("path") or ""
        return path.endswith(self.still) or self.mpv.prop("eof-reached") is True

    def activate(self):
        osd_w = self.mpv.prop("osd-width") or VIDEO_W
        self.scale = osd_w / VIDEO_W
        # A megállított képet az mpv csak rendszertelenül rajzolja újra (akár 1 mp késés),
        # ezért zene alatt egy 60 fps-es, ismétlődő álló videó fut ugyanarról a kockáról.
        self.mpv.cmd("set_property", "loop-file", "inf")
        if not (self.mpv.prop("path") or "").endswith(self.still):
            self.mpv.cmd("loadfile", os.path.join(WALLS, self.still), "replace")
        self.mpv.cmd("set_property", "pause", False)
        for l in self.layers:
            l.level = -1
        self.active = True

    def deactivate(self):
        if self.mpv.connect():
            for l in self.layers:
                l.clear(self.mpv)
            if (self.mpv.prop("path") or "").endswith(self.still):
                # a kör végén megáll és kimerevedik (keep-open) – nem pörög feleslegesen
                self.mpv.cmd("set_property", "loop-file", "no")
        self.active = False

    def draw(self, ek, es, em):
        if not self.active:
            return
        self.kick.show(self.mpv, int(round(ek * LEVELS)), self.scale)
        self.snare.show(self.mpv, int(round(es * LEVELS)), self.scale)
        self.melody.show(self.mpv, int(round(em * LEVELS)), self.scale)


def run():
    screens = [
        # laptop: lábdob → autó alatti neon, pergő → "1985", dallam → karosszéria
        Screen("laptop", SOCK, STILL,
               Layer(1, "under"), Layer(2, "g85"), Layer(3, "body"), eof_counts=True),
        # külső monitor: lábdob → pálmák neoncsövei, pergő → feliratok, dallam → homlokzatok
        Screen("monitor", SOCK_HDMI, STILL_HDMI,
               Layer(1, "monitor/palm"), Layer(2, "monitor/sign"), Layer(3, "monitor/facade"),
               eof_counts=False),
    ]
    SCREENS[:] = screens
    global WATCH
    spot = SpotifyWatch()
    WATCH = spot
    spot.start()
    win = np.hanning(FFT_N).astype(np.float32)
    freqs = np.fft.rfftfreq(FFT_N, 1.0 / RATE)
    kick = Onset((freqs >= 35) & (freqs <= 100))                 # lábdob
    snare_body = Onset((freqs >= 150) & (freqs <= 300))          # pergő teste
    snare_noise = Onset((freqs >= 1800) & (freqs <= 7000))       # pergő zörej (rugók)
    mel_bins = (freqs >= 300) & (freqs <= 3000)
    melody = Level(mel_bins)                                     # ének, gitár, szintik: hangerő
    mel_on = Onset(mel_bins, hist=6)                             # ... és a hangok/szótagok kezdete

    cap = None
    pending = b""
    ring = np.zeros(FFT_N, dtype=np.float32)
    e_kick = e_snare = e_mel = 0.0
    last_t = 0.0
    last_draw = 0.0
    last_check = 0.0
    active = False

    def stop():
        nonlocal cap
        if cap:
            cap.kill()
            cap.wait()
        cap = None

    def draw():
        for sc in screens:
            sc.draw(e_kick, e_snare, e_mel)

    while True:
        now = time.time()
        if now - last_check > 0.5 or not active:
            last_check = now
            lights_on = not os.path.exists(OFF_FLAG)   # Super+Alt+F kapcsolja (ocean-lights)
            for sc in screens:
                want = lights_on and spot.playing and sc.on_still()
                if want and not sc.active:
                    sc.activate()
                elif not want and sc.active:
                    sc.deactivate()
            any_on = any(sc.active for sc in screens)
            if any_on and not active:
                cap = start_capture()
                pending = b""
                active = True
            elif not any_on and active:
                stop()
                active = False
                e_kick = e_snare = e_mel = 0.0
            if not active:
                time.sleep(0.2)
                continue

        # olvasás időkorláttal: szünetnél a folyam nem ad adatot, ilyenkor halványítunk
        ready, _, _ = select.select([cap.stdout], [], [], 0.1)
        if not ready:
            e_kick *= 0.7
            e_snare *= 0.7
            e_mel *= 0.85
            draw()
            continue
        # mindent kiolvasunk, ami összegyűlt – lemaradás esetén csak a legfrissebb számít
        chunk = os.read(cap.stdout.fileno(), 1 << 16)
        if not chunk:
            # a Spotify-folyam megszűnt (pl. újraindult a Spotify) – új rögzítés
            stop()
            cap = start_capture()
            pending = b""
            continue
        pending += chunk
        if len(pending) < HOP * 2:
            continue
        usable = len(pending) - (len(pending) % 2)
        data, pending = pending[:usable], pending[usable:]

        x = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0
        x = x[-FFT_N:]
        ring = np.roll(ring, -len(x))
        ring[-len(x):] = x
        spec = np.abs(np.fft.rfft(ring * win))

        t = time.time()
        dt = min(0.1, t - last_t) if last_t else 0.01
        last_t = t

        # --- felismerés ---
        k = kick(spec, dt)
        sb, sn = snare_body(spec, dt), snare_noise(spec, dt)
        # pergő: a test ÉS a zörej együtt fut fel (a lábdob/cin önmagában nem elég)
        sn_hit = math.sqrt(sb * sn)
        # lábdob: mély ütés, de ha közben erős zörej is van, az inkább pergő
        k_hit = k * (1.0 - 0.6 * sn)
        m = melody(spec, dt)
        mo = mel_on(spec, dt)

        def gate(v, thr, gain):
            return min(1.0, max(0.0, (v - thr) / (1.0 - thr)) * gain)

        # --- valósághű fény: mindegyik a maga tempójában ---
        # alsó neon: ütésre felpumpál, ~0,2 mp alatt visszahalványul egy halvány alapfényre
        e_kick = env_step(e_kick, max(0.12, gate(k_hit, KICK_THRESHOLD, 1.5)), dt, 0.005, 0.20)
        # 1985: éles villanás a pergőre, gyors kihunyás
        e_snare = env_step(e_snare, gate(sn_hit, SNARE_THRESHOLD, 1.6), dt, 0.005, 0.14)
        # karosszéria: nem villog – lágyan együtt hullámzik az énekkel/gitárral
        e_mel = env_step(e_mel, min(1.0, 0.08 + 0.35 * m ** 2 + 0.75 * gate(mo, 0.30, 1.2)),
                         dt, 0.04, 0.28)

        # fényfrissítés 30 Hz-cel: minden frissítés újrarajzoltatja a fényréteget az mpv-vel,
        # ez a drága rész (60 Hz-en kb. kétszer annyi CPU), szemmel nem látszik különbség
        if t - last_draw < 1.0 / DRAW_HZ:
            continue
        last_draw = t
        draw()
        if DEBUG:
            l = screens[0]
            print("kick %2d  snare %2d  melody %2d" % (l.kick.level, l.snare.level, l.melody.level), flush=True)


DEBUG = os.environ.get("OCEAN_BEAT_DEBUG") == "1"
WATCH = None
SCREENS = []

if __name__ == "__main__":
    import signal
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        run()
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        # a virtuális kimenet megszűnik, a Spotify magától visszakerül a rendes kimenetre
        if WATCH:
            WATCH.stop_loopback()
        for sc in SCREENS:
            try:
                sc.deactivate()
            except Exception:
                pass
