"""Fetch and decode the recent-matches list from the CS2 Game Coordinator (via boiler-writter).

Needs Steam running and CS2 closed.
"""
import datetime as dt
import os
import re
import struct
import subprocess

from wily.core import config

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the root
BOILER = os.path.join(HERE, "vendor", "boiler", "bin", "boiler-writter.exe" if os.name == "nt" else "boiler-writter")
OUT = os.path.join(HERE, "cache", "matchlist.bin")
os.makedirs(os.path.dirname(OUT), exist_ok=True)


def _varint(b, i):
    r = s = 0
    while True:
        c = b[i]
        i += 1
        r |= (c & 0x7F) << s
        s += 7
        if c < 0x80:
            return r, i


def decode(b):
    """Minimal protobuf decoder -> {field: [values]} (bytes left raw)."""
    out, i = {}, 0
    while i < len(b):
        key, i = _varint(b, i)
        f, wt = key >> 3, key & 7
        if wt == 0:
            v, i = _varint(b, i)
        elif wt == 2:
            n, i = _varint(b, i)
            v, i = b[i:i + n], i + n
        elif wt == 5:
            v, i = struct.unpack("<I", b[i:i + 4])[0], i + 4
        elif wt == 1:
            v, i = struct.unpack("<Q", b[i:i + 8])[0], i + 8
        else:
            raise ValueError(f"wire type {wt}")
        out.setdefault(f, []).append(v)
    return out


def _packed(v):
    if isinstance(v, int):
        return [v]
    vals, i = [], 0
    while i < len(v):
        x, i = _varint(v, i)
        vals.append(x)
    return vals


BOILER_ZIP = "https://github.com/akiver/boiler-writter/releases/download/v1.7.0/boiler-writter-win-1.7.0.zip"
# Linux (10/10, a Linux tester's first run): the same release's Linux build (bin/boiler-writter, libsteam_api.so),
# checked by its SHA-256 before use
BOILER_ZIP_LINUX = ("https://github.com/akiver/boiler-writter/releases/download/v1.7.0/boiler-writter-linux-1.7.0.zip",
                    "f3c85acebb55a8c8eefb1334db4fce2cda397dc50eb8ecdb5664cedbc900f7ff")


def ensure_boiler():
    """boiler-writter (MIT, by akiver) is not versioned here: fetch its release on first use (Windows, or its Linux
    build, the files' modes kept)."""
    if os.path.exists(BOILER):
        return
    import hashlib
    import io
    import urllib.request
    import zipfile
    dest = os.path.join(HERE, "vendor", "boiler")
    os.makedirs(dest, exist_ok=True)
    if os.name == "nt":
        zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(BOILER_ZIP, timeout=60).read())).extractall(dest)
        return
    url, sha = BOILER_ZIP_LINUX
    data = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Wily"}), timeout=120).read()
    if hashlib.sha256(data).hexdigest() != sha:
        raise RuntimeError("boiler-writter for Linux: the download does not match its SHA-256, not installed")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for m in z.infolist():
            out = z.extract(m, dest)
            mode = (m.external_attr >> 16) & 0o777
            if mode and not m.is_dir():
                os.chmod(out, mode)


def _env():
    """Linux: boiler-writter loads libsteam_api.so from its own folder."""
    if os.name == "nt":
        return None
    env = dict(os.environ)
    d = os.path.dirname(BOILER)
    env["LD_LIBRARY_PATH"] = d + (":" + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else "")
    return env


class NoAnswer(Exception):
    """Valve's answer did not come. cause: a key of why.SAY, for the player; the text: for the log."""

    def __init__(self, cause, detail):
        super().__init__(f"{cause}: {detail}")
        self.cause = cause


# boiler-writter's exit codes (its BoilerExitCode.h): 1 fatal error, 2 wrong arguments, 9 its file could not be written
EXITS = {3: "silent", 4: "cs2", 5: "refused", 6: "closed", 7: "offline", 8: "unknown"}


def _runs(names, but=None):
    """A program of one of these names runs on this PC, its file outside the folder `but`. None: can't tell. Its name
    and its path only, never what is inside it (one of them is the game)."""
    try:
        import psutil
        for p in psutil.process_iter(["name"]):
            if (p.info.get("name") or "").lower() in names:
                try:
                    exe = os.path.normcase(p.exe())
                except (psutil.Error, OSError):
                    exe = ""
                if not (but and exe.startswith(os.path.normcase(os.path.join(but, "")))):
                    return True
        return False
    except Exception:
        return None


def _cause(code):
    c = EXITS.get(code, "stopped")
    if c == "closed" and _runs(("steam.exe", "steam")):   # Steam is there: signed out, or started as administrator
        return "refused"
    if c == "cs2" and not _runs(config.CS2_PROCS, but=config.cs2server_dir()):   # 10 s without an answer: Valve's silence says the same
        return "silent"
    return c


def _ask(out, *match):
    """What Valve answers through this PC's Steam (your last matches, or the match of these three numbers), parsed from
    the file boiler-writter writes. NoAnswer when nothing came."""
    import http.client
    import urllib.error
    try:
        ensure_boiler()
    except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException) as e:   # an HTTPError is an URLError
        raise NoAnswer("download", f"boiler-writter not downloaded, {e}") from None
    except Exception as e:
        raise NoAnswer("tool", f"boiler-writter not installed, {type(e).__name__}: {e}") from None
    try:
        r = subprocess.run([BOILER, out, *map(str, match)], cwd=os.path.dirname(BOILER), capture_output=True, timeout=120,
                           env=_env(), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise NoAnswer("silent", "no answer in 120 s") from None
    except OSError as e:   # its file is gone or held: an antivirus
        raise NoAnswer("tool", f"boiler-writter can't start, {e}") from None
    if r.returncode:
        said = (r.stderr or b"").decode("utf-8", "replace").strip()
        raise NoAnswer(_cause(r.returncode), f"boiler-writter exit {r.returncode}{f' ({said[:200]})' if said else ''}")
    with open(out, "rb") as f:
        return parse(f.read())


def fetch():
    return _ask(OUT)


def parse(raw):
    top = decode(raw)
    me = top.get(2, [None])[0]  # our account id
    matches = []
    for m in top.get(4, []):
        mi = decode(m)
        rounds = [decode(r) for r in mi.get(5, [])]
        last = rounds[-1] if rounds else {}
        url = next((x.decode() for x in last.get(3, []) if isinstance(x, bytes) and x.startswith(b"http")), None)
        res = decode(last[2][0]) if 2 in last else {}
        accounts = [a for v in res.get(1, []) for a in _packed(v)]
        col = lambda f: [x for v in last.get(f, []) for x in _packed(v)]
        kills, assists, deaths, scores = col(5), col(6), col(7), col(8)
        idx = accounts.index(me) if me in accounts else None
        team_scores = col(12)
        mine = None
        if idx is not None and idx < len(kills):
            my_team = 0 if idx < len(accounts) // 2 else 1
            # teams swap at half-time: the final state lists scores for the starting sides
            mine = {"kills": kills[idx], "assists": assists[idx], "deaths": deaths[idx], "score": scores[idx],
                    "team_index": my_team}
        # share code of the match (match id, outcome = reservation id, token = GOTV port)
        watch = decode(mi[3][0]) if 3 in mi else {}
        outcome, token = last.get(1, [None])[0], watch.get(2, [None])[0]
        hs, mvps = col(17), col(21)
        matches.append({
            "match_id": str(mi[1][0]),
            "time": dt.datetime.fromtimestamp(mi[2][0]).isoformat(timespec="minutes"),
            "url": url, "players": len(accounts), "team_scores": team_scores,
            "rounds": len(rounds), "duration_s": last.get(15, [None])[0],
            "me": mine,
            "sharecode": encode_sharecode(mi[1][0], outcome, token) if outcome and token else None,
            "accounts": accounts,  # first half = first team; SteamID64 = account + 76561197960265728
            "stats": [{"k": kills[i] if i < len(kills) else None, "a": assists[i] if i < len(assists) else None,
                       "d": deaths[i] if i < len(deaths) else None, "hs": hs[i] if i < len(hs) else None,
                       "mvp": mvps[i] if i < len(mvps) else None} for i in range(len(accounts))],
        })
    return matches


if __name__ == "__main__":
    import json
    import sys
    ms = fetch() if "--fetch" in sys.argv else parse(open(OUT, "rb").read())
    print(json.dumps(ms, indent=1))


# ---------- share codes (CSGO-xxxxx-xxxxx-xxxxx-xxxxx-xxxxx) ----------
SC_DICT = "ABCDEFGHJKLMNOPQRSTUVWXYZabcdefhijkmnopqrstuvwxyz23456789"


def decode_sharecode(code):
    """-> (match_id, outcome_id, token)"""
    s = code.replace("CSGO", "").replace("-", "")
    n = 0
    for c in reversed(s):
        n = n * 57 + SC_DICT.index(c)
    b = n.to_bytes(18, "big")
    return int.from_bytes(b[0:8], "little"), int.from_bytes(b[8:16], "little"), int.from_bytes(b[16:18], "little")


def encode_sharecode(match_id, outcome_id, token):
    b = match_id.to_bytes(8, "little") + outcome_id.to_bytes(8, "little") + (token & 0xFFFF).to_bytes(2, "little")
    n = int.from_bytes(b, "big")
    chars = []
    for _ in range(25):
        n, r = divmod(n, 57)
        chars.append(SC_DICT[r])
    s = "".join(chars)
    return "CSGO-" + "-".join(s[i:i + 5] for i in range(0, 25, 5))


def fetch_one(match_id, outcome_id, token):
    """Full info of one match by its share-code triple, through this PC's Steam session."""
    return _ask(os.path.join(os.path.dirname(OUT), f"one_{match_id}.bin"), match_id, outcome_id, token)


def history_codes(api_key, steamid, auth_code, known_code, limit=30):
    """Walk a player's match history with the Steam Web API (needs the player's match-history auth code)."""
    import json as _json
    import urllib.request
    codes, cur = [], known_code
    for _ in range(limit):
        url = ("https://api.steampowered.com/ICSGOPlayers_730/GetNextMatchSharingCode/v1"
               f"?key={api_key}&steamid={steamid}&steamidkey={auth_code}&knowncode={cur}")
        with urllib.request.urlopen(url, timeout=20) as r:
            nxt = _json.load(r)["result"]["nextcode"]
        if not nxt or nxt == "n/a":
            break
        codes.append(nxt)
        cur = nxt
    return codes
