"""The app's updates on a player's PC (05/10): wily.valentingassend.com/releases/latest.json says what is published,
its signature (latest.json.sig) is checked with the coach's public key (release_key.pub, in the code since the first
install): nothing unsigned is installed, a hosting account broken into could not push code to the players.

Three parts, each one only when it changed:
- code: the app's files, over the install (not out/, python/ or cache/); the app restarts;
- base: the base's references in out/ (the player's settings, matches, profile, voice never: a table of a match the
  player has here stays theirs, with their real rows); their profile is analyzed again with it;
- runtime: Python and its libraries; replaced while the app is stopped (its files are in use), then it restarts.

The check runs at start-up then every 30 minutes, never during a match. Automatic updates (08/10, on unless the player
turns them off in Settings): the new parts are downloaded when the app has nothing to do, and installed when nobody
uses it (no CS2, no analysis, no recording, no Wily page in front of anyone for 5 minutes), so the restart is never in
the way. A PC switched off, a full disk, a line cut at any point leaves an app that starts and an update that comes back:
each part names its version last (22/12: the 0.0.2's tests).
The coach's own app (role "server") makes the releases and never updates itself.

The coach's messages (14/10, tools/notices.py): releases/notices.json, signed with the same key, fetched with the check; the
ones for this app (its platform, its build, not expired, not closed) are shown under the top bar."""
import base64
import errno
import hashlib
import http.client
import json
import os
import shutil
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile

from wily.core import config
from wily.core import i18n

URL = os.environ.get("COACH_UPDATE_URL") or "https://wily.valentingassend.com/releases/"
STATE_F = os.path.join(config.OUT, "update.json")
DL = os.path.join(config.OUT, "updates")
PUB_F = os.path.join(config.HERE, "release_key.pub")
VER_F = os.path.join(config.HERE, "VERSION.json")
EVERY = 6 * 3600
AGAIN = 25 * 60   # a check that failed (offline): the next round tries again, not 6 hours later
ROOM = {"code": 3, "runtime": 4, "base": 3}   # the free space a part asks for, in times its zip: the zip and what comes out
TRIES = 2         # restarts that did not put the new Python in place: after that only a click tries again
UA = "CoachCS2-updater"
ST = {"busy": None, "quiet": False, "part": None, "done": 0, "total": 0, "error": None, "restarting": False}
_ONE = threading.Lock()     # one download at a time: a click during the quiet one waits for it and takes what it brought
_DISK = threading.Lock()    # one hand on the install's files: an update, or the cleaning after the last one
_STATE = threading.Lock()   # out/update.json read, changed and written back
RUNNING = config.version().get("build")   # the code this app started with
MOVED = {"build": None, "at": 0.0}   # another build on the disk than the one running, and since when (_left_behind)
FAILED = {"at": 0.0}        # the last install that failed: tried again by itself half an hour later (a click does not wait)
# never written by a base update: what is the player's own (a base zip has none of it; a defense in depth)
MINE = {"settings.json", "players", "deep", "scenarios", "voice", "live", "gsi", "journal", "experiments", "teams",
        "updates", "contrib.json", "update.json", "refresh.json", "refresh_ctl.json", "train.json", "train_progress.json",
        "playing.json", "account.json"}


class Paused(Exception):
    """A quiet download put aside (CS2 just opened): the next round goes on from there."""


class Cut(ValueError):
    """The line dropped in the middle of a download: what came is kept, the next round goes on from there."""


def enabled():
    return config.role() == "client" and os.path.exists(PUB_F) and os.path.exists(VER_F)


def auto_on():
    """Automatic updates (08/10): on unless the player turned them off in Settings."""
    return config.settings().get("auto_update", True) is not False


def current():
    v = config.version()
    rt = os.path.join(config.HERE, "python", ".runtime")
    base = config.base_pack()
    return {"app": v.get("app"), "build": v.get("build"), "runtime": open(rt).read().strip() if os.path.exists(rt) else v.get("runtime"),
            "base": base.get("version"), "matches": base.get("matches")}


def _state():
    """out/update.json. One that is no JSON any more (a dying disk) counts for nothing: the next check writes it again."""
    try:
        st = config.read_json(STATE_F, {})
    except ValueError:
        return {}
    return st if isinstance(st, dict) else {}


def _note(**kw):
    """Keys of out/update.json changed (None: removed), the others as they are: the check, a click and the start write it."""
    with _STATE:
        st = _state()
        st.update(kw)
        config.write_json(STATE_F, {k: v for k, v in st.items() if v is not None})


def _get(url, timeout=30, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Cache-Control": "no-cache", **(headers or {})})
    return urllib.request.urlopen(req, timeout=timeout)


def verify(raw, sig):
    """True when the coach's key signed these bytes."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(open(PUB_F).read().strip())).verify(base64.b64decode(sig), raw)
        return True
    except (InvalidSignature, ValueError):
        return False


def _available(man, cur):
    out = []
    pub = (man.get("code") or {}).get("build")   # a new publication of the same version has a new build
    if man.get("code") and ((pub and pub != cur.get("build")) or (not pub and man.get("app") != cur["app"])):
        out.append({"part": "code", "version": man["app"] + (f" · build {pub}" if pub else ""), "size": man["code"]["size"]})
    if man.get("runtime") and man["runtime"].get("key") != cur["runtime"] and not config.LINUX:   # Linux: its own Python (wily.sh)
        out.append({"part": "runtime", "version": man["runtime"]["key"], "size": man["runtime"]["size"]})
    if man.get("base") and str(man["base"].get("version") or "") > str(cur["base"] or ""):   # YYYYMMDD-HHMM: only a newer base
        out.append({"part": "base", "version": man["base"]["version"], "size": man["base"]["size"], "matches": man["base"].get("matches")})
    return out


def check(force=False):
    """latest.json and its signature: what can be installed. Kept in out/update.json."""
    st = _state()
    due, by = st.get("next", st.get("checked", 0) + EVERY), current().get("build")
    # later than that: noted while the clock was ahead. Another version's check: this one makes its own at its first start (18/12: its messages came up to 6 hours late)
    if not enabled() or (not force and st.get("by") == by and time.time() < due <= time.time() + EVERY):
        return status()
    try:
        raw = _get(URL + "latest.json").read()
        sig = _get(URL + "latest.json.sig").read().decode().strip()
        if not verify(raw, sig):
            raise ValueError("this update isn't signed by my author: I won't install it")
        got = dict(checked=time.time(), next=time.time() + EVERY, latest=json.loads(raw), raw=raw.decode(), sig=sig, error=None)
    except Exception as e:
        got = dict(checked=time.time(), next=time.time() + AGAIN, error=_say(e))
        print("update check:", type(e).__name__, e, flush=True)
    try:   # the coach's messages: only what his key signed; none published is none to show
        raw = _get(URL + "notices.json").read()
        sig = _get(URL + "notices.json.sig").read().decode().strip()
        got["notices"] = (json.loads(raw).get("notices") or []) if verify(raw, sig) else []
    except urllib.error.HTTPError as e:
        if e.code == 404:
            got["notices"] = []
    except Exception as e:   # offline: the last ones kept
        print("notices:", e, flush=True)
    _note(by=by, **got)
    return status()


def _stuck(man, st=None):
    """The new Python that TRIES restarts did not put in place (a file of it held open, a full disk)."""
    t = (_state() if st is None else st).get("runtime_try") or {}
    return bool(t) and t.get("key") == (man.get("runtime") or {}).get("key") and t.get("n", 0) >= TRIES


def status():
    st = _state()
    cur = current()
    man = st.get("latest") or {}
    avail = _available(man, cur) if man and enabled() else []
    return {"enabled": enabled(), "auto": auto_on(), "current": cur, "checked": st.get("checked"), "error": st.get("error"),
            "latest": {k: man.get(k) for k in ("app", "released", "notes")} if man else None,
            "available": avail, "ready": _fetched(man, avail), "stuck": any(a["part"] == "runtime" for a in avail) and _stuck(man, st),
            "libs": os.path.exists(os.path.join(DL, "pip_failed")), "progress": dict(ST),
            "notices": notices() if enabled() else []}


def notices():
    """The coach's messages for this app now: not expired, for its platform, for its build (an older one: one that
    should update), not closed by the player; in the app's language, else in English. Plain text and an https link."""
    st = _state()
    lang, build = i18n.current(), current().get("build") or ""
    plat = "linux" if config.LINUX else "windows"
    gone = set(st.get("dismissed") or [])
    out = []
    for n in st.get("notices") or []:
        try:
            if n["id"] in gone or float(n.get("until") or 0) < time.time() or (n.get("platform") and n["platform"] != plat):
                continue
            if n.get("before_build") and build and build >= str(n["before_build"]):
                continue
            text = n["text"].get(lang) or n["text"].get("en")
            if not text:
                continue
            link = n.get("link") if str(n.get("link") or "").startswith("https://") else None
            out.append({"id": str(n["id"])[:40], "level": "warn" if n.get("level") == "warn" else "info", "text": str(text)[:600], "link": link})
        except (KeyError, TypeError, AttributeError, ValueError):
            continue
    return out


def dismiss(nid):
    """A message closed by the player: not shown again on this PC."""
    st = _state()
    _note(dismissed=([x for x in st.get("dismissed") or [] if x != nid] + [str(nid)[:40]])[-200:])
    return notices()


def _mb(n):
    return max(1, round(n / 1048576))


def _room(man, parts):
    """The disk has room for these parts, their zips and what comes out of them: said before anything is downloaded (a
    full disk ended a download in the middle, and every round filled it again)."""
    os.makedirs(DL, exist_ok=True)
    need = 0
    for p in parts:
        path = os.path.join(DL, man[p]["file"])
        here = next((os.path.getsize(f) for f in (path, _partial(man[p])) if os.path.exists(f)), 0)
        need += max(0, man[p]["size"] * ROOM[p] - here)
    if shutil.disk_usage(DL).free < need:
        raise _full(need)


def _full(need):
    return ValueError(i18n.tr("not enough room on this disk: the update needs {need} MB, {free} MB are free", need=_mb(need), free=_mb(shutil.disk_usage(DL).free)))


def _partial(entry):
    return os.path.join(DL, f"{entry['file']}.{entry['sha256'][:8]}.dl")


def _download(part, entry, stop=None):
    """One part into out/updates, its sha256 (read back from the disk) checked against the signed manifest. Cut or put
    aside (stop() says why: the quiet download when CS2 opens), it goes on from there the next time."""
    with _ONE:
        os.makedirs(DL, exist_ok=True)
        path, dl = os.path.join(DL, entry["file"]), _partial(entry)
        if os.path.exists(path):
            ST.update(part=part, done=entry["size"], total=entry["size"])
            if _sha(path) == entry["sha256"]:
                return path
            os.remove(path)
        got = os.path.getsize(dl) if os.path.exists(dl) else 0
        if got > entry["size"]:
            os.remove(dl)
            got = 0
        ST.update(part=part, done=got, total=entry["size"])
        if got < entry["size"]:
            _fetch(entry, dl, got, stop)
        got = os.path.getsize(dl)
        if got < entry["size"]:
            raise Cut(i18n.tr("the connection was cut at {got} MB of {size} MB: the next try goes on from there", got=_mb(got), size=_mb(entry["size"])))
        if _sha(dl) != entry["sha256"]:
            os.remove(dl)
            raise ValueError(f"{entry['file']}: not the file my author signed, I won't install it")
        os.replace(dl, path)
        return path


def _fetch(entry, dl, got, stop):
    """The bytes from `got` on, added to the partial file; a line that drops is left to _download, which knows the size."""
    look = time.time() + 3
    try:
        with _get(URL + entry["file"], timeout=60, headers={"Range": f"bytes={got}-"} if got else None) as r:
            if got and r.status != 206:   # the site sent the whole file
                got = 0
                ST["done"] = 0
            with open(dl, "ab" if got else "wb") as f:
                for b in iter(lambda: r.read(1 << 20), b""):
                    f.write(b)
                    ST["done"] += len(b)
                    if stop and time.time() > look:
                        look = time.time() + 3
                        if stop():
                            raise Paused()
    except urllib.error.HTTPError as e:
        if e.code == 416 and os.path.exists(dl):   # not a piece of this file
            os.remove(dl)
        raise
    except (urllib.error.URLError, http.client.HTTPException, ConnectionError, TimeoutError, ssl.SSLError):
        if not os.path.exists(dl) or os.path.getsize(dl) <= got:   # nothing came: the reason itself
            raise
    except OSError as e:
        if e.errno == errno.ENOSPC:   # the room it took is given back
            os.remove(dl)
            raise _full(entry["size"]) from e
        raise


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _inside(root, name):
    p = os.path.normpath(os.path.join(root, name))
    return p if p == root or p.startswith(root + os.sep) else None


PROGRAMS = (".exe", ".dll")   # vendor/boiler: Wily does without


def _taken():
    return i18n.tr("your antivirus seems to have taken a file of this update: allow Wily's folder in it, then try again")


def _leave_out(path):
    """A program an antivirus refuses: not in this update, the one already here stays."""
    if os.path.exists(path):
        os.remove(path)


def _settled(path, late):
    """A file just unpacked, really on the disk before the old one goes: a PC switched off right after keeps the names, not
    always what is in them. An antivirus may still read it (waited for until late), or have taken it: a program is left
    out, the one here stays; without any other file Wily would not start again, so the update stops there."""
    while True:
        try:
            f = open(path, "r+b")
            break
        except OSError as e:
            if not isinstance(e, FileNotFoundError) and time.monotonic() < late:
                time.sleep(0.2)
            elif path.lower().endswith(PROGRAMS):
                return _leave_out(path)
            else:
                raise ValueError(_taken()) from e
    with f:
        os.fsync(f.fileno())


def apply_code(path):
    """The app's files over the install: never out/, python/, cache/ (a zip naming them is refused). Unpacked whole beside
    first, then moved in one by one (serve.py at the root: move_in, which goes on at the next start when it was cut)."""
    try:
        from serve import move_in
    except ImportError:   # 0.0.2's launcher is still there: its update to this version was cut just before that file
        move_in = None
    root = os.path.normpath(config.HERE)
    new = os.path.join(root, "_code_new")
    if move_in:   # an install that stopped on a file in use goes to its end first: cleared here, the versions would stay mixed
        move_in(root)
    shutil.rmtree(new, ignore_errors=True)
    with zipfile.ZipFile(path) as z:
        for m in z.infolist():
            first = m.filename.replace("\\", "/").split("/")[0]
            if first in ("out", "python", "cache") or not _inside(root, m.filename):
                raise ValueError(f"{m.filename}: not a file of the app")
        if not move_in:   # straight over the install, as 0.0.2 did
            return z.extractall(root)
        for m in z.infolist():
            try:
                z.extract(m, new)
            except OSError:
                if not m.filename.lower().endswith(PROGRAMS):
                    raise
                _leave_out(os.path.join(new, m.filename))
        late = time.monotonic() + 60
        for m in z.infolist():
            if m.is_dir():
                continue
            _settled(os.path.join(new, m.filename), late)
        if not all(os.path.exists(os.path.join(new, m.filename)) for m in z.infolist() if not m.filename.lower().endswith(PROGRAMS)):
            raise ValueError(_taken())
    config.write_json(os.path.join(new, ".ready"), {"zip": os.path.basename(path)})
    move_in(root)


def _base_files(z, root):
    """What a base writes on this PC: not the player's own (MINE), nor a table of a match they have here (out/deep/<id>:
    it holds their real rows). -> (the files, how many tables kept)"""
    out, kept = [], 0
    for m in z.infolist():
        name = m.filename.replace("\\", "/")
        parts = name.split("/")
        stem = parts[-1][:-8] if parts[-1].endswith(".parquet") else None
        if m.is_dir() or parts[0] in MINE or not _inside(root, name):
            continue
        if stem and stem.isdigit() and os.path.isdir(os.path.join(root, "deep", stem)):
            kept += 1
            continue
        out.append(m)
    return out, kept


def apply_base(path):
    """The base's references in out/ (_base_files). base_pack.json, its version, is written last: cut before that, the base
    is still the old one for the app and comes again (0.0.1 and 0.0.2 wrote it first: half a base, and "Up to date")."""
    root = os.path.normpath(config.OUT)
    pack_f = os.path.join(root, "base_pack.json")
    old = config.base_pack()
    with zipfile.ZipFile(path) as z:
        files, kept = _base_files(z, root)
        for m in files:
            if m.filename != "base_pack.json":
                z.extract(m, root)
        new = json.loads(z.read("base_pack.json"))
    if old.get("player_matches"):   # the matches that came from the base with a player's package: never shared back
        new["player_matches"] = old["player_matches"]
    config.write_json(pack_f, new)
    return kept


def _base_whole():
    """The base installed by 0.0.1 or 0.0.2, whose zip those left here: whole? A PC switched off while they wrote it kept a
    part of it for good. One file missing and it is written again. -> True when it was"""
    path = os.path.join(DL, f"base-{current()['base']}.zip")
    if not os.path.exists(path):
        return False
    root = os.path.normpath(config.OUT)
    with zipfile.ZipFile(path) as z:
        if all(os.path.exists(os.path.join(root, m.filename)) for m in _base_files(z, root)[0]):
            return False
    print("update: this base was not whole, written again", flush=True)
    apply_base(path)
    return True


def _sweep():
    """What an update leaves behind: the zips installed (1.3 GB), the old Python, files half done."""
    man = _state().get("latest") or {}
    keep = tuple(man[a["part"]]["file"] for a in _available(man, current())) if man else ()
    for f in os.listdir(DL) if os.path.isdir(DL) else []:
        if f.endswith((".zip", ".part", ".dl")) and not (keep and f.startswith(keep) and not f.endswith(".part")):
            try:
                os.remove(os.path.join(DL, f))
            except OSError:
                pass
    for d in ("_runtime_old", "_runtime_new", "_code_new"):
        if not os.path.exists(os.path.join(config.HERE, d, ".ready")):   # a new code still going in (serve.py: move_in)
            shutil.rmtree(os.path.join(config.HERE, d), ignore_errors=True)


def _stop_soon():
    """The app stops: the answer reaches the page first. A PC out of memory may have no thread left for that: at once then
    (the script that starts Wily again already waits for its end)."""
    ST["restarting"] = True
    try:
        threading.Timer(1.5, lambda: os._exit(0)).start()
    except RuntimeError:
        os._exit(0)


def _restart_linux():
    """Linux (10/10): a small shell script waits for the app to stop, installs the libraries the new code asks for
    (requirements.txt, into the app's own venv), and starts it again in a session of its own."""
    here, py, pid = config.HERE, sys.executable, os.getpid()
    sh = os.path.join(DL, "restart.sh")
    logf = os.path.join(DL, "restart.log")
    def q(s):   # one shell word
        return "'" + str(s).replace("'", "'\\''") + "'"
    lines = ["#!/bin/sh", f'echo "$(date) waiting for {pid}" >> {q(logf)}',
             f"while kill -0 {pid} 2>/dev/null; do sleep 1; done",
             f"cd {q(here)} || exit 1",
             f"if {q(py)} -m pip install -q -r requirements.txt >> {q(logf)} 2>&1; then rm -f {q(os.path.join(DL, 'pip_failed'))}; "
             f"else touch {q(os.path.join(DL, 'pip_failed'))}; fi",   # said in Settings (status: libs)
             f"PYTHONNOUSERSITE=1 nohup {q(py)} -s serve.py --no-browser >> {q(os.path.join(config.CACHE, 'serve.log'))} 2>&1 &",
             f'echo "$(date) started" >> {q(logf)}', 'rm -f "$0"']
    with open(sh, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    subprocess.Popen(["/bin/sh", sh], cwd=here, start_new_session=True, close_fds=True)
    _stop_soon()


def _restart(runtime_zip=None, key=None):
    """The app stops, a small script waits for it, puts the new runtime in place if there is one, and starts it again.
    Windows' own tools by their full path (a PATH with Git's tools first gave it GNU find: 05/10), in a hidden console
    of its own, out of the app's job (it must outlive the app); each step written to out/updates/restart.log.
    Nothing in the script names the install's folder, and it is started by a path from there: cmd reads a script in the
    PC's own code page, an accent (C:\\Users\\Jérôme) or an & in it closed Wily for good (22/12). The date is quoted: a
    short date of the player's own may hold a parenthesis. /d: no AutoRun of theirs first. Linux: _restart_linux."""
    if config.LINUX:
        return _restart_linux()
    if runtime_zip:   # how many restarts tried to put this Python in place (watch stops at TRIES, after_start clears it)
        t = _state().get("runtime_try") or {}
        _note(runtime_try={"key": key, "n": (t.get("n", 0) if t.get("key") == key else 0) + 1})
    here = config.HERE
    dl = os.path.relpath(DL, here)   # out\updates
    bat, logf = os.path.join(dl, "restart.bat"), os.path.join(dl, "restart.log")
    sysd = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
    tasklist, find, ping, tar = (os.path.join(sysd, x) for x in ("tasklist.exe", "find.exe", "PING.EXE", "tar.exe"))
    pid, exe = os.getpid(), os.path.basename(sys.executable)

    def say(what):
        return f'echo "%date% %time%" {what} >> "{logf}"'
    lines = ["@echo off", 'cd /d "%~dp0' + os.path.relpath(here, DL) + '"', say(f"waiting for {pid}"), ":wait",
             f'"{tasklist}" /FI "PID eq {pid}" /FI "IMAGENAME eq {exe}" /NH 2>nul | "{find}" "{pid}" >nul && ("{ping}" -n 2 127.0.0.1 >nul & goto wait)',
             say("stopped")]
    if runtime_zip:   # unpacked beside, then swapped: a failed step leaves the old runtime in place
        lines += ['rmdir /s /q "_runtime_new" 2>nul', 'mkdir "_runtime_new"',
                  f'"{tar}" -xf "{os.path.join(dl, os.path.basename(runtime_zip))}" -C "_runtime_new" || ({say("the new Python did not unpack")} & goto start)',
                  f'if not exist "_runtime_new\\python\\python.exe" ({say("no Python in the zip")} & goto start)',
                  # a file held a few seconds (an antivirus): 10 tries. ren, not move: move puts a folder INTO one that is there
                  "set n=0", ":swap", 'rmdir /s /q "_runtime_old" 2>nul', 'ren "python" "_runtime_old" 2>nul && goto swapped', "set /a n+=1",
                  f'if %n% lss 10 ("{ping}" -n 3 127.0.0.1 >nul & goto swap)', say("the old Python is in use, kept"), "goto start", ":swapped",
                  f'move "_runtime_new\\python" "python" >nul 2>nul || ({say("the new Python did not move, the old one put back")} & ren "_runtime_old" "python" & goto start)',
                  'rmdir /s /q "_runtime_old" 2>nul', 'rmdir /s /q "_runtime_new" 2>nul', say("runtime replaced"), ":start"]
    lines += ["set PYTHONNOUSERSITE=1", 'start "" "python\\pythonw.exe" -s serve.py --no-browser', say("started"), '(goto) 2>nul & del "%~f0"']
    with open(os.path.join(here, bat), "w", encoding="utf-8", newline="") as fh:
        fh.write("\r\n".join(lines) + "\r\n")
    flags = config.NO_WINDOW | 0x00000200   # a hidden console of its own, a process group of its own
    try:
        subprocess.Popen([os.path.join(sysd, "cmd.exe"), "/d", "/c", bat], cwd=here, creationflags=flags | 0x01000000, close_fds=True)   # out of the job
    except OSError:   # a job that does not allow it
        subprocess.Popen([os.path.join(sysd, "cmd.exe"), "/d", "/c", bat], cwd=here, creationflags=flags, close_fds=True)
    _stop_soon()


def apply(parts=None, busy=None):
    """Downloads and installs the parts asked (all the available ones by default), in a thread. busy(): why not now (CS2
    open, an analysis, a recording): refused then; begun during the download, the install is left to watch()."""
    why = not ST["busy"] and busy and busy()
    if why:
        raise ValueError(i18n.tr("{why}: install the update after that.", why=why))
    st = _state()
    raw, sig = (st.get("raw") or "").encode(), st.get("sig") or ""
    if not enabled() or not raw or not verify(raw, sig):   # checked again: out/update.json is a file anyone could edit
        raise ValueError(i18n.tr("No signed update to install: check again."))
    man = json.loads(raw)
    todo = [a["part"] for a in _available(man, current()) if parts is None or a["part"] in parts]
    with _STATE:
        if ST["busy"] or ST["restarting"]:   # a second click
            return status()
        ST.update(busy=True, error=None)

    def run():
        put = False   # ST["part"] would not tell: a quiet download may write its own there
        try:
            _room(man, todo)
            got = {p: _download(p, man[p]) for p in ("code", "base", "runtime") if p in todo}
            _note(error=None)   # everything is here: a check that failed before is over
            if busy and busy():
                return
            with _DISK:
                ST["part"], put = "installing", True
                if "base" in got:
                    apply_base(got["base"])
                    _note(refresh_after_restart=3)
                if "code" in got:
                    apply_code(got["code"])
                if "code" in got or "runtime" in got:
                    return _restart(got.get("runtime"), (man.get("runtime") or {}).get("key"))
                _sweep()
            if "base" in got:   # the profile against the new base; the app itself is the same
                threading.Thread(target=_mine_again, daemon=True).start()
        except Exception as e:
            if put:   # a cut download is not one: the next round goes on with it
                FAILED["at"] = time.time()
            _failed(e)
        finally:
            ST.update(busy=None, part=None)
    threading.Thread(target=run, daemon=True).start()
    return status()


def _say(e):
    """An error in the player's words when it is one of ours or a site out of reach, else as Python says it."""
    cert = getattr(e, "reason", e)
    if isinstance(cert, ssl.SSLCertVerificationError):   # a ValueError too: first
        if getattr(cert, "verify_code", 0) in (9, 10):   # not valid yet, no longer valid: this PC's clock
            return i18n.tr("check your PC's date and time: the secure connection to Wily's website was refused")
        return i18n.tr("the secure connection to Wily's website was refused: an antivirus or a proxy may be filtering it")
    if isinstance(e, ValueError):
        return str(e)[:200]
    if isinstance(e, (urllib.error.URLError, http.client.HTTPException, ConnectionError, TimeoutError)) and not isinstance(e, urllib.error.HTTPError):
        return i18n.tr("Wily's website can't be reached: check your internet connection, then try again.")
    return f"{type(e).__name__}: {str(e)[:200]}"


def _failed(e):
    """What went wrong, said in Settings (and in the log)."""
    ST["error"] = _say(e)
    print("update:", type(e).__name__, e, flush=True)


def _refresh_mine():
    return subprocess.Popen([sys.executable, "-m", "wily.base.refresh_all", "--mine"], cwd=config.HERE, creationflags=config.NO_WINDOW)


def _mine_again():
    """The profile analyzed again against a new base; its mark goes once that got to its end (after_start)."""
    if _refresh_mine().wait() == 0:
        _note(refresh_after_restart=None)


# 14/10, the new tree: the code moved into the package wily/ (and templates/, resources/, vendor/). An update unpacks the
# new code over the install and removes nothing, so the old layout's files stayed at the root: removed once the new
# one is there. Only these names: never out/, cache/, python/ or venv/
OLD_MODULES = (
    "advice", "advice_ref", "analyze", "anon", "archetype", "boosts", "bugreport", "build_app", "build_report",
    "buys", "callouts", "chatcalls", "checks", "clips", "coach", "coach_notes", "config", "context", "contrib",
    "contributions", "crawl", "cross", "crossfire", "cs2coach", "csstats", "deep", "deepdive", "deploy_site",
    "experiments", "faceit", "feedback", "fetch_demos", "focus", "grow", "gsi", "heard", "hostage", "i18n",
    "knowledge", "lanes", "leetify", "lineshots", "lineupbook", "livecheck", "make_beta", "map_analysis", "mapdata",
    "matchfacts", "matchlist", "midround", "nades", "nades_catalog", "notices", "plan", "population", "pro",
    "pro_analyst", "pro_directory", "profile_all", "proref", "reference", "refresh_all", "replay", "review",
    "rounds", "scan", "site_wily", "site_wily_langs", "steamhist", "steamlink", "steamprofile", "style", "tdirs",
    "team", "train", "tside", "updater", "usage", "voice", "wallbangs", "weapons", "wily", "zones_alpine"
)
OLD_FILES = ["app_template.html", "report_template.html"]
OLD_DIRS = ["maps", "i18n", os.path.join("tools", "boiler"), "__pycache__"]


def _old_layout_gone():
    root = config.HERE
    if not (os.path.isfile(os.path.join(root, "wily", "__init__.py")) and os.path.isfile(os.path.join(root, "templates", "app_template.html"))
            and os.path.isdir(os.path.join(root, "resources", "maps"))):
        return 0
    n = 0
    for f in [m + ".py" for m in OLD_MODULES] + OLD_FILES:
        p = os.path.join(root, f)
        if os.path.isfile(p):
            try:
                os.remove(p)
                n += 1
            except OSError:
                pass
    for d in OLD_DIRS:
        p = os.path.join(root, d)
        if os.path.isdir(p):
            shutil.rmtree(p, ignore_errors=True)
            n += 1
    try:   # tools/ held only the match-list tool (now vendor/)
        os.rmdir(os.path.join(root, "tools"))
    except OSError:
        pass
    if n:
        print(f"update: the old layout's {n} file(s) and folder(s) removed", flush=True)
    return n


def _made_again():
    """What the version before wrote from the base, with this one's rules (26/12): the list of the pros when it names someone
    else (0.0.2 and 0.0.3 put 588 players of amateur LANs in it), each profile at its next update."""
    from wily.app import build_app, pipeline
    from wily.base import proref
    pipeline.recount_all()
    f = os.path.join(build_app.SITE, "pros.json")
    pros = proref.load()
    if pros and {str(p.get("steamid")) for p in config.read_json(f, []) or []} - set(map(str, pros[0].index)):
        config.write_json(f, proref.pro_profiles())


def after_start(reread=None):
    """At start-up: the old layout's files gone (an update to the new tree), a base left half written made whole, what the
    update left on the disk removed, the profile analyzed again when a base came with it (three tries at most: a PC
    switched off meanwhile starts it over), then the demos the last version could not read (reread). First of all, what
    the version before had read as published is forgotten: installed over it the day this one came out, Wily went back."""
    st, cur = _state(), current()
    new = st.get("started") != cur["build"]   # the first start of this version (until all of this is done)
    if new and str(((st.get("latest") or {}).get("code") or {}).get("build") or "9") < str(cur["build"] or ""):
        _note(latest=None, raw=None, next=0)
    _old_layout_gone()
    if (st.get("runtime_try") or {}).get("key") == cur["runtime"]:
        _note(runtime_try=None)
    again = st.get("refresh_after_restart")
    left = 3 if again is True else int(again or 0)   # True: written by 0.0.1 or 0.0.2
    with _DISK:
        try:
            if _base_whole():
                left = 3
        except Exception as e:
            print("update: this base could not be checked:", type(e).__name__, e, flush=True)
        _sweep()
    _note(refresh_after_restart=left - 1 if left > 1 else None, **({"error": None} if new else {}))   # the error: of the version before
    if left:
        _mine_again()
    if new:
        try:
            _made_again()
        except Exception as e:
            print("update: made again:", type(e).__name__, e, flush=True)
        _note(started=cur["build"])
        if reread:
            reread()


def _fetched(man, avail):
    """True when every part to install is already downloaded and checked (out/updates: a file there passed its sha256)."""
    return bool(avail) and all(os.path.exists(os.path.join(DL, man[a["part"]]["file"])) for a in avail)


def watch(busy=None, quiet=None, reread=None):
    """At start-up, then every 30 minutes: what is published. Automatic updates on: the parts downloaded while busy()
    says nothing (no CS2, no analysis, no recording), installed once quiet() too (no Wily page in front of anyone for 5
    minutes, asked every 5 minutes once everything is here). What fails is said in Settings (ST error)."""
    if not enabled():
        return
    threading.Thread(target=_started, args=(reread,), daemon=True).start()
    time.sleep(60)
    while True:
        time.sleep(_round(busy, quiet))


def _started(reread):
    try:
        after_start(reread)
    except Exception as e:
        print("update: after the start:", type(e).__name__, e, flush=True)


def _left_behind():
    """True when the disk has held another code than the one running for ten minutes: a second start of Wily put in what an
    install here had left in the middle. (Ten minutes: a zip unpacked over the folder by hand takes its time.)"""
    now = config.version().get("build")
    if not RUNNING or not now or now == RUNNING:
        MOVED["build"] = None
        return False
    if now != MOVED["build"]:
        MOVED.update(build=now, at=time.monotonic())
    return time.monotonic() - MOVED["at"] >= 600


def _round(busy, quiet):
    """One round of watch. -> the seconds until the next one"""
    if config.in_match():
        return 1800
    try:
        free = lambda: (quiet is None or quiet()) and not (busy and busy()) and not config.in_match()
        behind = _left_behind()
        check()
        st = _state()
        man = json.loads(st.get("raw") or "{}")
        avail = [a for a in (_available(man, current()) if man else []) if a["part"] != "runtime" or not _stuck(man, st)]
        if behind and not ST["busy"] and not ST["restarting"] and free() and not (auto_on() and any(a["part"] == "runtime" for a in avail)):
            print("automatic update: its files went in at a second start of Wily, this one starts again", flush=True)
            _restart()   # (a new Python to put in: below, it starts Wily again too)
            return 300
        if not auto_on() or not avail or ST["busy"]:
            return 1800
        if busy and busy():
            return 300 if _fetched(man, avail) else 1800
        todo = [a["part"] for a in avail if not os.path.exists(os.path.join(DL, man[a["part"]]["file"]))]
        if todo:   # downloaded ahead, quietly (each one checked against the signed manifest)
            _room(man, todo)
            ST.update(quiet=True, error=None)   # it goes on: the last cut is over
            try:
                for p in todo:
                    _download(p, man[p], stop=lambda: (busy and busy()) or not auto_on())   # turned off meanwhile in Settings
            finally:
                ST["quiet"] = False
        if 0 <= time.time() - FAILED["at"] < 1800:   # what the last install said stays in Settings meanwhile
            return 300
        ST["error"] = None
        if auto_on() and free():
            print("automatic update: installing " + ", ".join(a["part"] for a in avail), flush=True)
            apply([a["part"] for a in avail], busy)
        return 300
    except Paused:
        return 300
    except Exception as e:
        _failed(e)
        return 300 if isinstance(e, Cut) else 1800
