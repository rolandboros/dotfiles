#!/usr/bin/env python3
"""Ocean Beach 1985 – a Spotify-n szóló dal szövege a háttérkép alján, a zenével szinkronban.

Működés:
  * playerctl-lel figyeli a Spotify-t (állapot, pozíció, dal).
  * Az időbélyeges (LRC) dalszöveget az LRCLIB-ről tölti le (lrclib.net, ingyenes, kulcs nélkül);
    csak az előadó, a cím, az album és a hossz megy el. A találatokat (és a "nincs szöveg"
    eredményt is) eltárolja: ~/.cache/ocean-beach/lyrics/
  * A szöveget az mpvpaper-lejátszókba rajzolja (mpv osd-overlay, ASS felirat), mindkét kijelzőre.
  * Figyelembe veszi az ocean-beat.py hangkésleltetését (~/.config/ocean-beach/delay_ms),
    így a szöveg a HALLOTT hanggal van szinkronban, és a villogással együtt fut.
  * Kézi finomhangolás: ~/.config/ocean-beach/lyrics_offset_ms (+ = később jelenik meg).
  * Ki/be: ~/.config/ocean-beach/lyrics_off (ocean-lyrics-toggle, Super+Alt+L).

Teszt (a stílus megnézéséhez, Spotify nélkül):  ocean-lyrics.py --test "Valami szöveg"
Indítás: a hyprland.lua indítja; leállítás: pkill -f ocean-lyrics.py
"""
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request

RUN = os.environ.get("XDG_RUNTIME_DIR", "/tmp")
CONF = os.path.expanduser("~/.config/ocean-beach")
CACHE = os.path.expanduser("~/.cache/ocean-beach/lyrics")
WALLS = os.path.expanduser("~/Pictures/wallpapers")
DELAY_FILE = os.path.join(CONF, "delay_ms")
OFFSET_FILE = os.path.join(CONF, "lyrics_offset_ms")
OFF_FLAG = os.path.join(CONF, "lyrics_off")
LIGHTS_OFF_FLAG = os.path.join(CONF, "lights_off")
OSD_ID = 42              # saját osd-overlay azonosító (az ocean-beat overlay-add rétegeitől független)
TICK = 0.05              # ennyi mp-enként nézzük, kell-e sort váltani
POLL = 0.5               # ennyi mp-enként kérdezzük a Spotify-t
DEBUG = os.environ.get("OCEAN_LYRICS_DEBUG") == "1"

# --- albumborító dalváltáskor: fnott-értesítés (ugyanaz a neon stílus, mint a többi értesítésé) ---
COVER_OFF_FLAG = os.path.join(CONF, "cover_off")     # ki/be: ocean-cover-toggle (Super+Alt+K)
COVER_CACHE = os.path.expanduser("~/.cache/ocean-beach/covers")
COVER_TIMEOUT_MS = 6000

# --- kinézet (ASS) -------------------------------------------------------------
# Színek ASS-ben: &HBBGGRR& (fordított sorrend!)
FONT = "Roboto Condensed"
CUR_COLOR = "&HFAF0FF&"     # #fff0fa – majdnem fehér, rózsás (mint az értesítések címe)
CUR_GLOW = "&H952DFF&"      # #ff2d95 – neon rózsaszín izzás
NEXT_COLOR = "&HFFB8CD&"    # #cdb8ff – halvány levendula (mint az értesítések szövege)
NEXT_GLOW = "&H2E0B1A&"     # #1a0b2e – sötétlila árnyék

SCREENS = [
    # (név, socket, álló kép, ASS-koordinátarendszer, a laptopon csak a felvezető videó után)
    ("laptop", os.path.join(RUN, "mpvpaper.sock"), "ocean_beach_1985_still30.mp4", (1920, 1200), True),
    ("monitor", os.path.join(RUN, "mpvpaper-hdmi.sock"), "ocean_beach_monitor_still30.mp4", (1920, 1080), False),
]


def log(*a):
    if DEBUG:
        print(*a, flush=True)


def read_int(path, default):
    try:
        with open(path) as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return default


# ---------- mpv IPC --------------------------------------------------------------

class Mpv:
    def __init__(self, sock):
        self.sock, self.s, self.buf = sock, None, b""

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

    def _send(self, obj, want_reply):
        if not self.connect():
            return None
        try:
            self.s.sendall((json.dumps(obj) + "\n").encode())
            if not want_reply:
                return None
            end = time.time() + 0.5
            while time.time() < end:
                while b"\n" in self.buf:
                    line, self.buf = self.buf.split(b"\n", 1)
                    try:
                        msg = json.loads(line)
                    except ValueError:
                        continue
                    if "event" in msg:
                        continue
                    return msg
                chunk = self.s.recv(65536)
                if not chunk:
                    raise OSError("closed")
                self.buf += chunk
        except OSError:
            self.close()
        return None

    def prop(self, name):
        r = self._send({"command": ["get_property", name]}, True)
        return r.get("data") if r and r.get("error") == "success" else None

    def cmd(self, *args):
        self._send({"command": list(args)}, True)

    def overlay(self, data, res):
        if data:
            self._send({"command": {"name": "osd-overlay", "id": OSD_ID, "format": "ass-events",
                                    "data": data, "res_x": res[0], "res_y": res[1], "z": 10}}, True)
        else:
            self._send({"command": {"name": "osd-overlay", "id": OSD_ID, "format": "none",
                                    "data": ""}}, True)


class Screen:
    def __init__(self, name, sock, still, res, eof_counts):
        self.name, self.still, self.res, self.eof_counts = name, still, res, eof_counts
        self.mpv = Mpv(sock)
        self.shown = None
        self.last_keep = 0.0

    def ready(self):
        """Látszik-e a háttér (fut-e a lejátszó, és a laptopon véget ért-e már a felvezető videó)."""
        if not self.mpv.connect():
            return False
        if not self.eof_counts:
            return True
        path = self.mpv.prop("path") or ""
        return path.endswith(self.still) or self.mpv.prop("eof-reached") is True

    def keep_redrawing(self):
        """Megállított képre az mpv nem rajzol újra, ezért szöveg alatt az ismétlődő álló videó fut
        (ugyanaz, amit az ocean-beat.py is használ a villogáshoz)."""
        now = time.time()
        if now - self.last_keep < 1.0:
            return
        self.last_keep = now
        if not (self.mpv.prop("path") or "").endswith(self.still):
            self.mpv.cmd("set_property", "loop-file", "inf")
            self.mpv.cmd("loadfile", os.path.join(WALLS, self.still), "replace")
        if self.mpv.prop("loop-file") != "inf":
            self.mpv.cmd("set_property", "loop-file", "inf")
        if self.mpv.prop("pause") is True:
            self.mpv.cmd("set_property", "pause", False)

    def show(self, data):
        if data == self.shown:
            return
        self.mpv.overlay(data, self.res)
        self.shown = data

    def release(self, music_playing):
        """Szöveg levétele. Ha a villogás sem fut, a háttér újra kimerevedhet (nem pörög feleslegesen)."""
        if not self.mpv.connect():
            self.shown = None
            return
        self.mpv.overlay(None, self.res)
        self.shown = None
        lights_running = music_playing and not os.path.exists(LIGHTS_OFF_FLAG)
        if not lights_running and (self.mpv.prop("path") or "").endswith(self.still):
            self.mpv.cmd("set_property", "loop-file", "no")


# ---------- dalszöveg -----------------------------------------------------------

LRC_TIME = re.compile(r"\[(\d+):(\d+(?:[.:]\d+)?)\]")


def parse_lrc(text):
    out = []
    for raw in (text or "").splitlines():
        stamps = LRC_TIME.findall(raw)
        if not stamps:
            continue
        words = LRC_TIME.sub("", raw).strip()
        for m, s in stamps:
            out.append((int(m) * 60 + float(s.replace(":", ".")), words))
    out.sort(key=lambda x: x[0])
    return out


def http_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "ocean-lyrics/1.0 (personal wallpaper script)"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def fetch_lyrics(artist, title, album, length_s):
    """Időbélyeges sorok listája, vagy [] ha nincs. Hálózati hibánál None (később újrapróbáljuk)."""
    key = hashlib.sha1(("%s\0%s\0%s" % (artist, title, album)).lower().encode()).hexdigest()
    path = os.path.join(CACHE, key + ".json")
    try:
        with open(path) as f:
            return parse_lrc(json.load(f).get("synced") or "")
    except (OSError, ValueError):
        pass
    synced = ""
    try:
        q = {"artist_name": artist, "track_name": title}
        if album:
            q["album_name"] = album
        if length_s:
            q["duration"] = str(int(round(length_s)))
        hit = http_json("https://lrclib.net/api/get?" + urllib.parse.urlencode(q))
        synced = (hit or {}).get("syncedLyrics") or ""
        if not synced:
            res = http_json("https://lrclib.net/api/search?" +
                            urllib.parse.urlencode({"artist_name": artist, "track_name": title})) or []
            # a hosszban legjobban egyező, időbélyeges találat
            res = [r for r in res if r.get("syncedLyrics")]
            if length_s:
                res.sort(key=lambda r: abs((r.get("duration") or 0) - length_s))
            if res and (not length_s or abs((res[0].get("duration") or 0) - length_s) < 8):
                synced = res[0]["syncedLyrics"]
    except Exception as e:
        log("LRCLIB hiba:", e)
        return None
    os.makedirs(CACHE, exist_ok=True)
    try:
        with open(path, "w") as f:
            json.dump({"artist": artist, "title": title, "album": album, "synced": synced}, f)
    except OSError:
        pass
    return parse_lrc(synced)


# ---------- albumborító ---------------------------------------------------------

def fetch_cover(url):
    """Letölti (és eltárolja) a borítóképet; a helyi fájl útja vagy None."""
    if not url:
        return None
    if url.startswith("file://"):
        p = urllib.parse.unquote(url[7:])
        return p if os.path.exists(p) else None
    # Az fnott összeomlik a Spotify 640 px-es JPG borítóitól (SIGSEGV), ezért kis PNG-t kap.
    path = os.path.join(COVER_CACHE, hashlib.sha1(url.encode()).hexdigest() + ".png")
    if os.path.exists(path):
        return path
    try:
        import io
        from PIL import Image
        req = urllib.request.Request(url, headers={"User-Agent": "ocean-lyrics/1.0"})
        with urllib.request.urlopen(req, timeout=8) as r:
            data = r.read()
        os.makedirs(COVER_CACHE, exist_ok=True)
        img = Image.open(io.BytesIO(data)).convert("RGB").resize((128, 128), Image.LANCZOS)
        img.save(path + ".tmp", "PNG")
        os.replace(path + ".tmp", path)
        return path
    except Exception as e:
        log("borító hiba:", e)
        return None


class CoverNotifier:
    """Dalváltáskor értesítés a borítóval. Gyors léptetésnél nem gyűlnek egymás alá:
    az új értesítés lecseréli az előzőt (notify-send --replace-id)."""
    def __init__(self):
        self.nid = None

    def show(self, title, artist, album, cover):
        def esc(s):
            return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        body = esc(artist)
        if album and album != title:
            body += "\n<i>%s</i>" % esc(album)
        cmd = ["notify-send", "-a", "Ocean Beach FM", "-u", "normal", "-t", str(COVER_TIMEOUT_MS),
               "-p", "-i", cover or "spotify", esc(title) or "Spotify", body]
        if self.nid:
            cmd[1:1] = ["-r", self.nid]
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=3).stdout.strip()
            if out.isdigit():
                self.nid = out
        except Exception as e:
            log("értesítés hiba:", e)


# ---------- megjelenítés --------------------------------------------------------

def ass_escape(s):
    return s.replace("\\", "⧵").replace("{", "(").replace("}", ")").replace("\n", " ")


def render(cur, nxt, res):
    w, h = res
    x = w // 2
    lines = []
    if cur:
        lines.append("{\\an2\\pos(%d,%d)\\fn%s\\b1\\i1\\fs50\\fsp1\\bord4\\blur7\\shad0"
                     "\\c%s\\3c%s}%s" % (x, h - 70, FONT, CUR_COLOR, CUR_GLOW, ass_escape(cur)))
    if nxt:
        lines.append("{\\an2\\pos(%d,%d)\\fn%s\\i1\\fs28\\bord2\\blur4\\shad0\\alpha&H40&"
                     "\\c%s\\3c%s}%s" % (x, h - 30, FONT, NEXT_COLOR, NEXT_GLOW, ass_escape(nxt)))
    return "\n".join(lines) or None


import ocean_player


class Player:
    """A Spotify állapota; két lekérdezés között a pozíciót az órával számoljuk tovább."""
    def __init__(self):
        self.status, self.track, self.meta, self.art = "", None, None, ""
        self.pos, self.at, self.last_poll = 0.0, time.monotonic(), 0.0

    def poll(self):
        now = time.monotonic()
        if now - self.last_poll < POLL:
            return
        self.last_poll = now
        fmt = ("{{status}}\t{{position}}\t{{mpris:trackid}}\t{{artist}}\t{{title}}\t{{album}}"
               "\t{{mpris:length}}\t{{mpris:artUrl}}")
        try:
            out = subprocess.run(["playerctl", "-p", ocean_player.active_player(), "metadata", "--format", fmt],
                                 capture_output=True, text=True, timeout=1).stdout.rstrip("\n")
        except Exception:
            out = ""
        parts = out.split("\t")
        if len(parts) < 8:
            self.status = ""
            return
        status, pos, tid, artist, title, album, length, art = parts[:8]
        self.status, self.art = status, art
        try:
            self.pos, self.at = int(pos) / 1e6, now
        except ValueError:
            pass
        if tid != self.track:
            self.track = tid
            try:
                length_s = int(length) / 1e6
            except ValueError:
                length_s = 0
            self.meta = (artist, title, album, length_s)

    def position(self):
        if self.status == "Playing":
            return self.pos + (time.monotonic() - self.at)
        return self.pos


def run():
    screens = [Screen(*s) for s in SCREENS]
    player = Player()
    lyrics, lyrics_track, retry_at = [], None, 0.0
    active = {s.name: False for s in screens}
    last_idx = None
    notifier, cover_track = CoverNotifier(), None

    while True:
        time.sleep(TICK)
        player.poll()
        playing = player.status == "Playing"
        enabled = not os.path.exists(OFF_FLAG)

        # dalváltás lejátszás közben -> értesítés a borítóval (a dalszöveg letöltése előtt, hogy azonnal jöjjön)
        if playing and player.track and player.track != cover_track:
            cover_track = player.track
            if not os.path.exists(COVER_OFF_FLAG):
                artist, title, album, _ = player.meta
                notifier.show(title, artist, album, fetch_cover(player.art))

        # új dal -> szöveg betöltése (gyorsítótárból vagy az LRCLIB-ről)
        if player.track and (player.track != lyrics_track or (lyrics is None and time.time() > retry_at)):
            artist, title, album, length_s = player.meta
            lyrics_track = player.track
            got = fetch_lyrics(artist, title, album, length_s) if title else []
            if got is None:
                lyrics, retry_at = None, time.time() + 30
            else:
                lyrics = got
            last_idx = None
            log("új dal, időbélyeges sorok száma:", len(lyrics or []))

        show = enabled and playing and bool(lyrics)
        cur = nxt = None
        idx = None
        if show:
            # a hallott hang delay_ms-mal később szól, mint amit a Spotify jelent
            t = player.position() - read_int(DELAY_FILE, 80) / 1000.0 + read_int(OFFSET_FILE, 0) / 1000.0
            for i, (ts, _) in enumerate(lyrics):
                if ts <= t:
                    idx = i
                else:
                    break
            if idx is not None:
                cur = lyrics[idx][1]
                # a következő nem üres sor (előnézet)
                for ts, words in lyrics[idx + 1:]:
                    if words:
                        nxt = words
                        break
            if idx != last_idx:
                log("sor #%s  t=%.2f" % (idx, t))
                last_idx = idx

        for sc in screens:
            if show and sc.ready():
                if not active[sc.name]:
                    active[sc.name] = True
                sc.keep_redrawing()
                sc.show(render(cur, nxt, sc.res))
            elif active[sc.name]:
                sc.release(playing)
                active[sc.name] = False


def test(text):
    for s in SCREENS:
        sc = Screen(*s)
        if sc.mpv.connect():
            sc.keep_redrawing()
            sc.show(render(text, "következő sor előnézete", sc.res))
    time.sleep(6)
    for s in SCREENS:
        sc = Screen(*s)
        if sc.mpv.connect():
            sc.mpv.overlay(None, sc.res)


if __name__ == "__main__":
    import signal
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    if len(sys.argv) > 2 and sys.argv[1] == "--test":
        test(sys.argv[2])
        sys.exit(0)
    try:
        run()
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        for s in SCREENS:
            try:
                Screen(*s).release(False)
            except Exception:
                pass
