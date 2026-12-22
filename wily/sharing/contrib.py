"""A player's matches shared with the base, anonymized (05/10; on by default on players' copies since 10/10, the
user: "autorise par défaut l'ajout des données ... pour augmenter mes informations", said at the first launch, off in
Settings or in that notice):
the coach's base grows with the players who use the app, without their accounts.

What leaves the PC, per match: the tables the app extracted from its demo (positions every half second, duels,
grenades, buys, rounds), where
- every SteamID becomes a made-up id drawn with a random key used for this match only and never kept: nobody, the
  coach included, can go back from it to an account, nor link the same player across two matches;
- every player name is blank;
- the match's Valve id becomes a random number (a Valve id leads to the match and its players);
- nothing else: not the demo, not the voice, not the settings, not the player's profile.
With them: a random id of this installation (to refuse a flood and to delete what one installation sent if it asks),
the app's version and build, the version of the first-launch notice the player saw (12/10: the builds of 10/10 showed
an older one, which did not speak of the matches: their uploads are told apart by its absence), each match's map and a
fingerprint of its rounds (the same match shared twice is kept once).

Sent to https://wily.valentingassend.com/api/contribute.php; the coach's PC pulls them from there (contributions.py).
The matches that came from the base with a player's package are not sent back (base_pack.json "player_matches")."""
import io
import json
import os
import secrets
import threading
import time
import urllib.request
import uuid
import zipfile

import pyarrow.parquet as pq

from wily.core import anon
from wily.core import config

URL = os.environ.get("COACH_CONTRIB_URL") or "https://wily.valentingassend.com/api/contribute.php"
STATE_F = os.path.join(config.OUT, "contrib.json")
MAX_BYTES = 24 * 2 ** 20   # one upload; the rest goes with the next one
EVERY = 1800
LOCK = threading.Lock()
ST = {"sending": False}


def state():
    s = config.read_json(STATE_F, {}) or {}
    if not s.get("install_id"):
        s["install_id"] = str(uuid.uuid4())
        config.write_json(STATE_F, s)
    return s


def is_on(s=None):
    """On unless the player turned it off: a player's copy shares by default (10/10), the coach's own app never."""
    s = state() if s is None else s
    return bool(s.get("on", config.role() == "client"))


def set_on(on):
    s = state()
    s["on"] = bool(on)
    s["since"] = s.get("since") or (time.time() if on else None)
    config.write_json(STATE_F, s)
    return status()


def candidates():
    """The matches extracted on this PC that the base does not have from this installation yet."""
    s = state()
    sent = set(s.get("sent") or {})
    pack = set(config.base_pack().get("player_matches") or [])
    out = []
    for mid in sorted(os.listdir(config.DEEP)) if os.path.isdir(config.DEEP) else []:
        d = os.path.join(config.DEEP, mid)
        if (mid.isdigit() and mid not in sent and mid not in pack and os.path.exists(os.path.join(d, "meta.json"))
                and os.path.exists(os.path.join(d, "rounds.parquet")) and os.path.exists(os.path.join(d, "samples.parquet"))):
            out.append(mid)
    return out


def status():
    s = state()
    return {"on": is_on(s), "install": s["install_id"], "sent": len(s.get("sent") or {}), "waiting": len(candidates()) if is_on(s) else None,
            "last": s.get("last"), "error": s.get("error"), "sending": ST["sending"], "url": URL}


def _match(mid):
    """One match, anonymized: {new id: {file: bytes}} and its manifest entry."""
    d = os.path.join(config.DEEP, mid)
    new = "8" + "".join(secrets.choice("0123456789") for _ in range(18))   # no Valve id starts with 8; < 2^63
    pseudo = anon.Pseudo()   # a random key for this match, forgotten right after
    files = {}
    for f in sorted(os.listdir(d)):
        p = os.path.join(d, f)
        if f.endswith(".parquet"):
            tb = anon.table(pq.read_table(p), pseudo, replace={mid: new})
            left = anon.leftovers(tb)
            if left:
                raise ValueError(f"{f}: {left}")
            buf = io.BytesIO()
            pq.write_table(tb, buf)
            files[f] = buf.getvalue()
        elif f == "meta.json":
            t = open(p, encoding="utf-8").read().replace(mid, new)
            if anon.SID_RE.search(t):
                raise ValueError("meta.json: a SteamID")
            files[f] = t.encode()
    mp = (json.loads(files.get("meta.json", b"{}")) or {}).get("map")
    return new, files, {"id": new, "map": mp, "fingerprint": anon.fingerprint(d)}


def pack(mids):
    """A zip of anonymized matches up to MAX_BYTES -> (bytes, [match ids in it])."""
    s = state()
    buf = io.BytesIO()
    done, man = [], []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for mid in mids:
            try:
                new, files, entry = _match(mid)
            except Exception as e:
                print(f"share {mid}: left out ({e})", flush=True)
                continue
            if done and buf.tell() + sum(len(v) for v in files.values()) > MAX_BYTES:
                break
            for f, b in files.items():
                z.writestr(f"{new}/{f}", b)
            done.append(mid)
            man.append(entry)
        v = config.version()
        from wily.sharing import usage
        z.writestr("manifest.json", json.dumps({"install": s["install_id"], "app": v.get("app"), "build": v.get("build"),
                                                "notice": usage.NOTICE_V if usage.noticed() else 0, "matches": man}))
    return buf.getvalue(), done


def _post(data, install, app):
    """multipart/form-data by hand (no extra library): the zip and who sends it."""
    b = "----coachcs2" + secrets.token_hex(8)
    parts = []
    for k, v in (("install", install), ("app", app or "")):
        parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="matches.zip"\r\nContent-Type: application/zip\r\n\r\n'.encode() + data + b"\r\n")
    body = b"".join(parts) + f"--{b}--\r\n".encode()
    req = urllib.request.Request(URL, data=body, method="POST", headers={"Content-Type": f"multipart/form-data; boundary={b}",
                                                                          "User-Agent": "CoachCS2-contrib"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read() or b"{}")


def send(limit=None):
    """The waiting matches, in uploads of MAX_BYTES at most. -> how many were sent."""
    if not LOCK.acquire(blocking=False):
        return 0
    ST["sending"] = True
    n = 0
    try:
        while True:
            s = state()
            if not is_on(s) or config.in_match():
                break
            todo = candidates()[:limit] if limit else candidates()
            if not todo:
                break
            data, done = pack(todo)
            if not done:
                break
            version = config.version().get("app")
            res = _post(data, s["install_id"], version)
            if not res.get("ok"):
                raise ValueError(res.get("error") or "refused")
            s = state()
            s.setdefault("sent", {}).update({mid: int(time.time()) for mid in done})
            s.update(last=time.time(), error=None)
            config.write_json(STATE_F, s)
            n += len(done)
            if limit:
                break
    except Exception as e:
        s = state()
        s["error"] = f"{type(e).__name__}: {str(e)[:160]}"
        config.write_json(STATE_F, s)
    finally:
        ST["sending"] = False
        LOCK.release()
    return n


def watch():
    """Every 30 minutes, when sharing is on, the player saw the first-launch notice that says so, and no match is
    running."""
    time.sleep(120)
    while True:
        try:
            from wily.sharing import usage
            if is_on() and usage.noticed() and not config.in_match():
                send()
        except Exception as e:
            print("share:", e, flush=True)
        try:   # the bug reports kept while the site could not be reached
            from wily.sharing import bugreport
            bugreport.retry()
        except Exception as e:
            print("reports:", e, flush=True)
        try:   # the anonymous usage statistics of the days that are over (off in Settings: nothing)
            from wily.sharing import usage
            usage.send_pending()
        except Exception as e:
            print("usage:", e, flush=True)
        time.sleep(EVERY)
