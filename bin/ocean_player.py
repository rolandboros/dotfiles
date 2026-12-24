"""Ocean Beach – melyik lejátszó szól: a Spotify vagy a Winamp (Soranix).
A Soranix (Electron) MPRIS-neve "chromium.instance<PID>", ezért a PID folyamatneve alapján ismerjük fel."""
import os, subprocess, time

STREAM_WORDS = ("spotify", "soranix")
_cache = [0.0, "spotify"]


def _is_winamp(name):
    if not name.startswith("chromium.instance"):
        return False
    try:
        with open("/proc/%s/comm" % name.rsplit("instance", 1)[1]) as f:
            return f.read().strip() == "soranix"
    except OSError:
        return False


def _status(name):
    try:
        return subprocess.run(["playerctl", "-p", name, "status"], capture_output=True, text=True,
                              timeout=1).stdout.strip()
    except Exception:
        return ""


def active_player():
    """A playerctl -p neve annak, amelyik éppen szól; ha egyik sem, akkor amelyik szünetel; különben spotify."""
    now = time.monotonic()
    if now - _cache[0] < 0.7:
        return _cache[1]
    try:
        names = subprocess.run(["playerctl", "-l"], capture_output=True, text=True,
                               timeout=1).stdout.split()
    except Exception:
        names = []
    cands = [n for n in names if n.startswith("spotify") or _is_winamp(n)]
    best = "spotify"
    for want in ("Playing", "Paused"):
        hit = next((n for n in cands if _status(n) == want), None)
        if hit:
            best = hit
            break
    else:
        if cands:
            best = cands[0]
    _cache[0], _cache[1] = now, best
    return best


def is_music_stream(names):
    return any(w in names for w in STREAM_WORDS)


def is_winamp_stream(names):
    return "soranix" in names
