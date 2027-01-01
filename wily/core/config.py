"""Paths, Steam detection and user settings (out/settings.json)."""
import copy
import json
import os
import re
import threading
import time

# tools run in the background never open a console window (it would take the focus away from the game)
NO_WINDOW = getattr(__import__("subprocess"), "CREATE_NO_WINDOW", 0)

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the root (the repo's, a player's install): wily/core/ is two folders down


def runs(cmdline, module):
    """A process's command line runs that module of the app: python -m wily.base.grow, or grow.py as before 14/10
    (a process an older version started)."""
    name = module.rsplit(".", 1)[-1] + ".py"
    return any(a == module or os.path.basename(a) == name for a in cmdline or [])


def pid_runs(pid, module):
    """The app's own process of that pid runs that module. Its name first: a pid kept in a file may be another program's by
    now, the game's too, and only the app's own command line is read (see game_open)."""
    try:
        import psutil
        p = psutil.Process(int(pid))
        return "python" in p.name().lower() and runs(p.cmdline(), module)
    except Exception:
        return False


def _own_libraries_only():
    """A player's copy runs on its own embedded Python (python/ next to the app): the libraries a Python user
    installed on that PC (%APPDATA%\\Python, the "user site") must not mix with the app's own (05/10: the first
    package found psutil there on the coach's PC and lacked it). This process drops them, its children never add them."""
    import sys
    if not os.path.normcase(os.path.abspath(sys.prefix)).startswith(os.path.normcase(os.path.join(HERE, "python"))):
        return
    os.environ["PYTHONNOUSERSITE"] = "1"
    try:
        import site
        user = os.path.normcase(site.getuserbase())
        sys.path[:] = [p for p in sys.path if not os.path.normcase(p).startswith(user)]
    except Exception:
        pass


_own_libraries_only()
OUT = os.path.join(HERE, "out")
CACHE = os.path.join(HERE, "cache")
DEEP = os.path.join(OUT, "deep")
for _d in (OUT, CACHE, DEEP):   # 10/10, a fresh Linux install: "No such file or directory: .../out/deep" (no match yet)
    try:
        os.makedirs(_d, exist_ok=True)
    except OSError:
        pass
PLAYERS = os.path.join(OUT, "players")
SETTINGS = os.path.join(OUT, "settings.json")


LINUX = os.name != "nt"   # 10/10: a player on Linux (CS2 runs natively there): review and Live; no training server yet
CS2_PROCS = {"cs2.exe", "cs2"}   # the game's process name on Windows / Linux


def is_cs2(name):
    return (name or "").lower() in CS2_PROCS


def training_copy(exe):
    """That CS2 program is a training server's copy (the coach's plugin is in it), never the player's game."""
    csgo = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(exe))), "csgo")
    return os.path.isdir(os.path.join(csgo, "addons", "counterstrikesharp", "plugins", "CoachReplay"))


def _steams(exe):
    """Windows: that CS2 program, not a training copy, is one Steam starts, known by its file (two of its libraries can hold
    the game): not a server of the player's own (SteamCMD's; taken for the game, a warm-up did not start CS2). Steam's is
    not found, or a file that cannot be looked at: it counts as the game."""
    try:
        own = [os.path.join(d, "game", "bin", "win64", "cs2.exe") for ok, d in _installs() if ok]
        return not own or any(os.path.samefile(exe, x) for x in own)
    except (OSError, TypeError):
        return True


def cs2_running():
    """The CS2 programs running: a set of "game" (the player's, its menu or a match), "training" (a server of Wily's) and
    "other" (a server of the player's own). Windows tells a program's path without opening it. Its command line and its
    folder, psutil takes them out of its memory there, and Wily never reads the game's (25/12): only a training server's
    are read (replay._servers). Linux: the system gives them, a server is known by its command line."""
    import psutil
    up = set()
    for p in psutil.process_iter(["name"]):
        if not is_cs2(p.info.get("name")):
            continue
        try:
            if LINUX:
                cmd = p.cmdline()
                up.add("game" if "-dedicated" not in cmd else "training" if training_copy(cmd[0]) else "other")
            else:
                exe = p.exe()
                up.add("training" if training_copy(exe) else "game" if _steams(exe) else "other")
        except psutil.NoSuchProcess:   # closed meanwhile
            continue
        except psutil.Error:   # a CS2 this app may not look at: the player's
            up.add("game")
    return up


def game_open():
    """The player's CS2 runs (cs2_running)."""
    return "game" in cs2_running()


def steam_path():
    if LINUX:   # the native Steam client, then its Flatpak and Snap packages
        h = os.path.expanduser("~")
        for p in (os.path.join(h, ".steam", "steam"), os.path.join(h, ".local", "share", "Steam"),
                  os.path.join(h, ".var", "app", "com.valvesoftware.Steam", ".local", "share", "Steam"),
                  os.path.join(h, "snap", "steam", "common", ".local", "share", "Steam")):
            if os.path.isdir(os.path.join(p, "steamapps")) or os.path.exists(os.path.join(p, "config", "loginusers.vdf")):
                return os.path.realpath(p)
        return os.path.join(h, ".local", "share", "Steam")
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            return winreg.QueryValueEx(k, "SteamPath")[0].replace("/", "\\")
    except OSError:
        return r"C:\Program Files (x86)\Steam"


def logged_in_account():
    """(steamid64, persona) of the most recently logged-in Steam account on this PC."""
    path = os.path.join(steam_path(), "config", "loginusers.vdf")
    if not os.path.exists(path):
        return None, None
    txt = open(path, encoding="utf-8", errors="replace").read()
    best = None
    for sid, body in re.findall(r'"(\d{17})"\s*\{(.*?)\}', txt, re.S):
        fields = dict(re.findall(r'"(\w+)"\s+"([^"]*)"', body))
        key = (fields.get("MostRecent") == "1", int(fields.get("Timestamp", 0)))
        if best is None or key > best[0]:
            best = (key, int(sid), fields.get("PersonaName"))
    return (best[1], best[2]) if best else (None, None)


def _installs():
    """CS2's folders in Steam's libraries: (Steam installed it there, by its appmanifest_730.acf, and the game is in it;
    the folder). A library can keep an old partial copy (here 19 GB on C: without cs2.exe)."""
    sp = steam_path()
    libs = [sp]
    try:
        txt = open(os.path.join(sp, "steamapps", "libraryfolders.vdf"), encoding="utf-8", errors="replace").read()
        libs += [p.replace("\\\\", "\\") if not LINUX else p for p in re.findall(r'"path"\s*"([^"]+)"', txt)]
    except OSError:
        pass
    found = []
    for lib in dict.fromkeys(libs):
        d = os.path.join(lib, "steamapps", "common", "Counter-Strike Global Offensive")
        if os.path.isdir(os.path.join(d, "game", "csgo")):
            found.append((os.path.exists(os.path.join(lib, "steamapps", "appmanifest_730.acf"))
                          and os.path.exists(os.path.join(d, "game", "bin", *(("linuxsteamrt64", "cs2") if LINUX else ("win64", "cs2.exe")))), d))
    return found


def cs2_dir():
    """CS2's install folder on any PC, found through Steam's library list; None: no CS2 here."""
    found = _installs()
    return max(found, key=lambda f: f[0])[1] if found else None


def cs2server_dir():
    """The training server's folder: set by COACH_CS2SERVER or in the settings, else E:\\CS2Server where it was made
    first, else next to the game on its drive (its files are hard links to the game's: the same drive)."""
    p = os.environ.get("COACH_CS2SERVER") or settings().get("cs2server")
    if p:
        return p
    if training_copy(r"E:\CS2Server\game\bin\win64\cs2.exe"):   # with the coach's plugin in it: never a server of the player's own
        return r"E:\CS2Server"
    g = cs2_dir()
    if LINUX:   # in the game's Steam library (its file system: the links need it), never at the root
        return os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(g))), "CS2CoachServer") if g else os.path.join(HERE, "CS2CoachServer")
    return os.path.join(os.path.splitdrive(g)[0] + os.sep, "CS2CoachServer") if g else os.path.join(HERE, "CS2CoachServer")


def linux_training():
    """Linux (10/10): the training server is experimental there, on only when the player turns it on in Settings."""
    return not LINUX or bool(settings().get("linux_training"))


def role():
    """"client": a player's own copy of the app (the beta, 05/10); the base grows on the coach's server only."""
    return settings().get("role") or "server"


# ---------- files shared between the server, its threads and the worker processes ----------
def _retry(fn, what, tries=100, wait=0.05):
    """Windows: a file open in another process can't be replaced or is being replaced: wait a little."""
    for i in range(tries):
        try:
            return fn()
        except (PermissionError, json.JSONDecodeError):
            if i == tries - 1:
                raise
            time.sleep(wait)


def read_json(path, default=None):
    if not os.path.exists(path):
        return default
    return _retry(lambda: json.load(open(path, encoding="utf-8")), path)


_SEEN = {}   # path: what _at_once last read there


def _at_once(path):
    """A small JSON object read now, {} when there is none. A PC switched off right after an update can leave the file
    empty: Wily starts all the same, and the next update writes it again (read_json waits 5 s for it, in that one's way).
    Held by another program: what was last read there (no version at all, and the whole base would be downloaded again)."""
    for _ in range(5):
        try:
            with open(path, encoding="utf-8") as f:
                v = json.load(f)
        except (FileNotFoundError, ValueError):
            v = {}
        except OSError:
            time.sleep(0.05)
            continue
        _SEEN[path] = v if isinstance(v, dict) else {}
        break
    return dict(_SEEN.get(path) or {})


def version():
    """VERSION.json: what is installed."""
    return _at_once(os.path.join(HERE, "VERSION.json"))


def base_pack():
    """out/base_pack.json: the base here, its version and its number of matches."""
    return _at_once(os.path.join(OUT, "base_pack.json"))


def write_json(path, obj, **kw):
    """All or nothing: a reader sees the old file or the new one, never half of it (and a crash leaves the old one)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(obj, **({"ensure_ascii": False} | kw)))   # the same text in one write (16/10: json.dump wrote a 10 MB profile in thousands of pieces)
        f.flush()
        os.fsync(f.fileno())
    try:
        _retry(lambda: os.replace(tmp, path), path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


class Settings(dict):
    """The settings as read: remembers that state, so a save only writes what the caller changed."""
    def __init__(self, d):
        super().__init__(d)
        self._base = copy.deepcopy(d)


_MISSING = object()


def _merge(base, mine, cur):
    """Apply the changes made from base to mine onto cur (dicts key by key, any other value replaced)."""
    for k in set(base) | set(mine):
        b, m = base.get(k, _MISSING), mine.get(k, _MISSING)
        if m is _MISSING:
            cur.pop(k, None)   # removed by the caller
        elif isinstance(m, dict) and isinstance(b, dict) and isinstance(cur.get(k), dict):
            _merge(b, m, cur[k])
        elif b is _MISSING or m != b:
            cur[k] = copy.deepcopy(m)
    return cur


_SLOCK = threading.Lock()


class _FileLock:
    """Between processes (the profile workers write the settings too)."""
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.f = open(self.path, "a+")
        end = time.time() + 30
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    self.f.seek(0)
                    msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except OSError:
                if time.time() > end:
                    self.f.close()
                    raise TimeoutError("settings.json is locked by another process")
                time.sleep(0.05)

    def __exit__(self, *a):
        try:
            if os.name == "nt":
                import msvcrt
                self.f.seek(0)
                msvcrt.locking(self.f.fileno(), msvcrt.LK_UNLCK, 1)
        finally:
            self.f.close()


def settings():
    return Settings(read_json(SETTINGS, {}) or {})


def save_settings(s):
    """Saves what the caller changed since it read the settings, on top of what other threads or processes
    saved in the meantime (an API key saved during a sync is not lost), in one atomic write."""
    with _SLOCK, _FileLock(SETTINGS + ".lock"):
        cur = read_json(SETTINGS, {}) or {}
        new = _merge(s._base, s, cur) if isinstance(s, Settings) else dict(s)
        write_json(SETTINGS, new, indent=1)
    if isinstance(s, Settings):
        s._base = copy.deepcopy(dict(s))


# ---------- the game first: heavy work waits while you play ----------
PLAYING = os.path.join(OUT, "playing.json")


def in_match():
    """True while CS2 says you are in a match (kept fresh by the game detection, stale 75 s after its last news)."""
    try:
        d = read_json(PLAYING)
    except (OSError, ValueError):
        return False
    return bool(d and d.get("until", 0) > time.time())


def wait_for_match_end(log=None, what="analysis"):
    """Demo downloads, extraction and analyses take the CPU, the disk and the connection: during a match they wait
    for its end, then go on where they stopped. Returns True when it waited."""
    if not in_match():
        return False
    if log:
        log(f"Match in progress: {what} paused until the end of your match (your game comes first)…")
    while in_match():
        time.sleep(10)
    if log:
        log("Match over: resuming.")
    return True


_BG = {"on": None}


def full_speed(pid=None):
    """Windows 11's efficiency mode (EcoQoS) off for this process or `pid`: a windowless process at low priority runs
    on the efficiency cores at a low clock (05/10 at night: the update's 6 workers and a transcription shared 8
    cores, the processor at 39 %; with it off, 81 %)."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        class _State(ctypes.Structure):
            _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = wintypes.HANDLE
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.GetCurrentProcess.restype = wintypes.HANDLE
        k.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k.SetProcessInformation.restype = wintypes.BOOL
        h = k.OpenProcess(0x0200, False, pid) if pid else k.GetCurrentProcess()   # PROCESS_SET_INFORMATION
        # execution speed never throttled (0x1); its timer resolution always honored (0x4: 16/10, Windows 11 ignores it for a
        # process without a visible window: the training server, hidden, slept 30 ms instead of 1-15, "Long frame" every
        # few seconds while he played on it)
        st = _State(1, 0x1 | 0x4, 0)
        ok = bool(h) and bool(k.SetProcessInformation(h, 4, ctypes.byref(st), ctypes.sizeof(st)))   # ProcessPowerThrottling
        if pid and h:
            k.CloseHandle(h)
        return ok
    except Exception:
        return False


def background(on):
    """Windows' background mode for this process (lower processor, disk and memory priority: the game keeps its own)
    while on; back to its priority class when off. Changed only when it changes."""
    if _BG["on"] == on or os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = wintypes.HANDLE
        k.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k.SetPriorityClass(k.GetCurrentProcess(), 0x00100000 if on else 0x00200000)   # PROCESS_MODE_BACKGROUND_BEGIN / END
        if not on:
            full_speed()   # no match: every core at full clock
        _BG["on"] = on
    except Exception:
        pass


def low_priority():
    """This process only gets the CPU the game doesn't use (worker processes of the analyses). A worker also ends with
    the process that started it: one left behind by a restart of the app (update, crash) waited on its queue forever
    (09/10: three of them, one per restart)."""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            k = ctypes.windll.kernel32
            k.GetCurrentProcess.restype = wintypes.HANDLE   # 64-bit handle (the default int would cut it)
            k.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            k.SetPriorityClass(k.GetCurrentProcess(), 0x40)   # IDLE_PRIORITY_CLASS
            if not in_match():   # 16/10: the lowest priority alone puts a windowless worker on the slow cores (full_speed)
                full_speed()
        else:
            os.nice(15)
    except Exception:
        pass
    try:
        import multiprocessing
        parent = multiprocessing.parent_process()   # None in a script's own process (grow, refresh...)
        if parent is not None:
            def watch():
                parent.join()   # waits on the parent's process handle
                os._exit(0)
            threading.Thread(target=watch, daemon=True, name="parent-watch").start()
    except Exception:
        pass


_NAMES = {"mtime": None, "map": {}}


def display_name(sid, fallback=None):
    """One name per player everywhere: the one of the player list (their latest in-game name), else the Steam name
    remembered in the settings, else the fallback."""
    p = os.path.join(OUT, "site", "index.json")
    try:
        mt = os.path.getmtime(p)
        if mt != _NAMES["mtime"]:
            _NAMES.update(mtime=mt, map={e["steamid"]: e["name"] for e in read_json(p, []) or [] if e.get("name")})
    except OSError:
        pass
    sid = str(sid)
    try:   # the settings' players read again only when the file changes (16/10: read once per name asked)
        mt = os.path.getmtime(SETTINGS)
        if mt != _NAMES.get("smtime"):
            _NAMES.update(smtime=mt, players=settings().get("players", {}))
        players = _NAMES["players"]
    except OSError:
        players = settings().get("players", {})
    return _NAMES["map"].get(sid) or (players.get(sid) or {}).get("name") or fallback or sid


def player_dir(steamid):
    return os.path.join(PLAYERS, str(steamid))


# ---------- the demos: in the cache, or archived (15/10: 959 GB of demos on a 2 TB disk) ----------
ARCHIVE = os.path.join(HERE, "cache_archive")   # the older demos, waiting to go to Google Drive
_DEMOS = {"t": 0.0, "dirs": [], "where": {}, "missing": None}


def demo_dirs():
    """Where the demos are: the cache first, then the archives: cache_archive/ and the folders of the settings'
    "demo_archives" (the Google Drive folder, streamed: a demo there is downloaded when read). Read again each minute."""
    if time.time() - _DEMOS["t"] > 60:
        extra = (settings().get("demo_archives") or [])
        _DEMOS.update(t=time.time(), dirs=[CACHE, ARCHIVE] + [d for d in extra if isinstance(d, str)], where={}, missing=None)
    return _DEMOS["dirs"]


def archives_missing():
    """The settings' archives this PC cannot reach now: the Google Drive folder while Drive is closed (29/10: G: gone,
    his demos there taken for missing and fetched again from Valve). Read again each minute, as demo_dirs()."""
    dirs = demo_dirs()
    if _DEMOS["missing"] is None:
        _DEMOS["missing"] = [d for d in dirs[2:] if not os.path.isdir(d)]
    return _DEMOS["missing"]


def demo(mid):
    """A match's demo file: in the cache, else in an archive; where it would be fetched (the cache) when nowhere."""
    p = os.path.join(CACHE, f"{mid}.dem")
    if os.path.exists(p):
        return p
    for d in demo_dirs()[1:]:
        q = os.path.join(d, f"{mid}.dem")
        if os.path.exists(q):
            return q
    return p


def has_demo(mid):
    """Whether the match's demo is anywhere (cache or archives), from the folders' lists (read once a minute: loops
    over many matches check no file one by one)."""
    dirs = demo_dirs()
    if not _DEMOS["where"]:
        where = set()
        for d in dirs:
            try:
                where |= {f[:-4] for f in os.listdir(d) if f.endswith(".dem")}
            except OSError:
                pass
        _DEMOS["where"] = where
    return str(mid) in _DEMOS["where"] or os.path.exists(os.path.join(CACHE, f"{mid}.dem"))


def key_free(how):
    """A throw's way without a key letter: CS2 binds by key position, so "W" is Z on an AZERTY keyboard (10/10, the
    user: "moi je suis en clavier français c'est Z ... différentes personnes, différents inputs"). Old labels stay in the
    stored lineups; this renames them when shown."""
    if not how:
        return how
    return how.replace("run-throw (W)", "run-throw (moving forward)").replace("W + jumpthrow", "forward + jumpthrow")
