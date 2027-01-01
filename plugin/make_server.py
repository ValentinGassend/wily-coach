"""A separate CS2 dedicated server for the coach's replays, next to the game, without touching it.

The game's files are hard-linked (no copy, no space; read-only for the server), except the ones a server could write:
the cfg folder and gameinfo.gi are real copies, like cs2.exe (Windows tells the game from the server by their file, 25/12);
console.log, logs and replays are left out. Metamod:Source and
CounterStrikeSharp go into the copy only (addons), and the copy's gameinfo.gi loads Metamod. The game itself never sees
any of it. Run again after a CS2 update: new files are linked, the rest stays. The coach's replay plugin goes in too
(plugin/CoachReplay/bin/out: built by plugin/build.py, shipped built to the players who don't build it).

Any PC (05/10, the beta): the game is found through Steam's libraries, the server goes next to it on its drive (hard
links only work on one NTFS drive), or where COACH_CS2SERVER or the settings' "cs2server" say.

Linux (10/10, experimental): the same, with Metamod:Source and CounterStrikeSharp's Linux builds, the same versions as
Windows' (LINUX_ADDONS: downloaded once from their official pages, checked by SHA-256, not shipped in every update),
the links on the game's file system, and the files' modes kept."""
import filecmp
import os
import re
import shutil
import sys
import threading
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from wily.core import config, i18n  # noqa: E402

SRC = os.environ.get("COACH_CS2") or config.cs2_dir()
DST = config.cs2server_dir()
DONE = os.path.join(DST, "game", "csgo", "coach", "linked.txt")   # the game's steam.inf when the last linking went to its end
# mmsource.zip (Metamod:Source 2.0) and css-runtime.zip (CounterStrikeSharp with runtime): next to this file in the
# players' copy, in E:\dev\tools on the coach's PC
ZIPS = [d for d in (os.environ.get("COACH_SERVER_ZIPS"), HERE, os.path.join(os.path.dirname(os.path.dirname(HERE)), "tools")) if d]
PLUGIN = os.path.join(HERE, "CoachReplay", "bin", "out")
SKIP_DIRS = {os.path.normcase(os.path.join("game", "csgo", d)) for d in ("replays", "logs", "addons", "demoheaders")}
COPY_DIRS = {os.path.normcase(os.path.join("game", "csgo", "cfg"))}
COPY_FILES = {os.path.normcase(os.path.join("game", *p)) for p in (("csgo", "gameinfo.gi"), ("bin", "win64", "cs2.exe"))}
ASIDE = ".wily-old"   # the name a file of COPY_FILES gives up when it was a link (_copy_over)
SKIP_FILES = {os.path.normcase(os.path.join("game", "csgo", "console.log"))}
LINUX = os.name != "nt"
ADDONS = ((("mmsource-linux.tar.gz", "metamod"), ("css-runtime-linux.zip", "counterstrikesharp")) if LINUX
          else (("mmsource.zip", "metamod"), ("css-runtime.zip", "counterstrikesharp")))
LINUX_ADDONS = {   # Metamod:Source 2.0 build 1492 and CounterStrikeSharp 1.0.381: the Windows server's own versions (17/12,
    # CS2 1.42: CSS 1.0.376-378 crash at map load)
    "mmsource-linux.tar.gz": ("https://mms.alliedmods.net/mmsdrop/2.0/mmsource-2.0.0-git1492-linux.tar.gz",
                              "b81a977ca4380b640d06da171676dbadcbc8a0b5dd1ed00d532c1fc695dab3b5"),
    "css-runtime-linux.zip": ("https://github.com/roflmuffin/CounterStrikeSharp/releases/download/v1.0.381/"
                              "counterstrikesharp-with-runtime-linux-1.0.381.zip",
                              "3de07c58ebc152dc4121e45c6cd58622566df2146ae6ccf134f6b44aa339782a"),
}
MARK = ".wily-archive"   # in each add-on's folder: {sha, size, mtime} of the archive it was unpacked from (JSON; an
# older marker is the SHA-256 alone): an archive of the same size and date is not hashed again (slow drives)
# the server's own settings: never replaced when a newer add-on is unpacked over an older one
KEEP = ("addons/counterstrikesharp/configs/", "addons/metamod/metaplugins.ini")


def _fetch_linux(name, log=print):
    """A Linux add-on downloaded next to this file once, from its official page; refused unless its SHA-256 matches."""
    import hashlib
    import urllib.request
    url, sha = LINUX_ADDONS[name]
    dest = os.path.join(HERE, name)
    log(i18n.tr("Downloading {what} for Linux…", what=name.split("-")[0]))
    data = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Wily"}), timeout=300).read()
    if hashlib.sha256(data).hexdigest() != sha:
        raise RuntimeError(f"{name}: the download does not match its expected SHA-256, nothing installed")
    with open(dest, "wb") as fh:
        fh.write(data)
    return dest


def _sha(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _kept(root, name):
    """A settings file the server already has (KEEP): left as it is."""
    n = name.replace("\\", "/").lstrip("./")
    return any(n.startswith(k) for k in KEEP) and os.path.isfile(os.path.join(root, n))


def _extract(path, dest):
    """An add-on's archive into dest (a zip, or Metamod's Linux tar.gz); on Linux each file keeps its mode."""
    root = os.path.realpath(dest)
    if path.endswith(".tar.gz"):
        import tarfile
        with tarfile.open(path) as t:
            for m in t.getmembers():
                if not os.path.realpath(os.path.join(root, m.name)).startswith(root + os.sep) or m.issym() or m.islnk():
                    continue
                if _kept(root, m.name):
                    continue
                t.extract(m, dest, set_attrs=True)
        return
    with zipfile.ZipFile(path) as z:
        for m in z.infolist():
            if not os.path.realpath(os.path.join(root, m.filename)).startswith(root + os.sep) or _kept(root, m.filename):
                continue
            out = z.extract(m, dest)
            mode = (m.external_attr >> 16) & 0o777
            if LINUX and mode and not m.is_dir():
                os.chmod(out, mode)


def _same_place(a, b):
    """The server can link the game's files: the same drive (Windows) or the same file system (Linux)."""
    if not LINUX:
        return os.path.splitdrive(os.path.abspath(a))[0].lower() == os.path.splitdrive(os.path.abspath(b))[0].lower()
    os.makedirs(b, exist_ok=True)
    return os.stat(a).st_dev == os.stat(b).st_dev


def _same_copy(s, d):
    return filecmp.cmp(s, d) and not os.path.samefile(s, d)


def _copy_over(s, d):
    """The game's file over the server's own. cs2.exe was a link to the game's until 0.0.3: that name is put aside first (a
    program that runs can be renamed, not written); held all the same, it stays the link it was."""
    old = d + ASIDE if os.path.samefile(s, d) else None
    if old:
        try:
            os.replace(d, old)
        except OSError:
            return
    shutil.copy2(s, d)
    if old:
        _drop(old)


def _drop(p):
    try:
        os.remove(p)
    except OSError:   # not there, or the game runs: a name more until the next linking, no space taken
        pass


def _inf():
    """The game's version file, as it is now (None: not there)."""
    try:
        with open(os.path.join(SRC, "game", "csgo", "steam.inf"), encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return None


def current():
    """The server copy has the game's version (an update replaces the game's files: the links then point to the old ones)
    and its last linking went to its end (25/12: cut in the middle, the PC off or Wily installing its own update, the copy
    passed for current with files missing, and no session started until Valve's next update)."""
    if not SRC:
        return False
    try:
        with open(DONE, encoding="utf-8") as fh:
            if fh.read() != _inf():
                return False
        return os.path.samefile(os.path.join(SRC, "game", "csgo", "steam.inf"), os.path.join(DST, "game", "csgo", "steam.inf"))
    except OSError:
        return False


def _zip(name, log=print):
    """-> (the archive's path, its SHA-256 when already known: a Linux archive is checked against its pin, else None)."""
    for d in ZIPS:
        p = os.path.join(d, name)
        if not os.path.exists(p):
            continue
        if name not in LINUX_ADDONS:
            return p, None
        # a Linux archive of an older pin (downloaded before an update of this file): fetched again
        if _sha(p) == LINUX_ADDONS[name][1]:
            return p, LINUX_ADDONS[name][1]
    if name in LINUX_ADDONS:
        return _fetch_linux(name, log), LINUX_ADDONS[name][1]
    raise RuntimeError(f"{name} is missing (Metamod:Source and CounterStrikeSharp go next to plugin/make_server.py)")


PLUGIN_DST = os.path.join(DST, "game", "csgo", "addons", "counterstrikesharp", "plugins", "CoachReplay")


def plugin_current():
    """The server has this app's build of the coach's plugin, or this app has none to give. By its content: a file's date
    is the update's own, or the archive's when Wily is installed again (25/12)."""
    src, dst = os.path.join(PLUGIN, "CoachReplay.dll"), os.path.join(PLUGIN_DST, "CoachReplay.dll")
    return not os.path.exists(src) or (os.path.exists(dst) and filecmp.cmp(src, dst, shallow=False))


def plugin():
    """The coach's plugin in the server, when it is missing or not this app's build. -> True when copied."""
    if plugin_current():
        return False
    dst = PLUGIN_DST
    os.makedirs(dst, exist_ok=True)
    for f in ("CoachReplay.dll", "CoachReplay.pdb"):
        if os.path.exists(os.path.join(PLUGIN, f)):
            shutil.copy2(os.path.join(PLUGIN, f), dst)
    return True


def _server_running():
    """A dedicated server runs from this copy: its add-ons are not touched then. Windows: known by its program's path, the
    only thing asked (config.game_open says why). Linux: by its command line and its working folder."""
    try:
        import psutil
    except ImportError:
        return False
    root = os.path.normcase(os.path.realpath(DST)) + os.sep
    for p in psutil.process_iter(["name"]):
        try:
            if LINUX:
                here = p.cwd() if "-dedicated" in p.cmdline() else ""
            else:
                here = os.path.dirname(p.exe()) if config.is_cs2(p.info.get("name")) else ""
            if here and os.path.normcase(os.path.realpath(here)).startswith(root):
                return True
        except (psutil.Error, OSError, ValueError):
            continue
    return False


def _addons(log=print):
    """Metamod:Source and CounterStrikeSharp in the copy, as the archives next to this file (17/12: a server installed
    with older ones kept them, and CS2 1.42 crashed them at map load). Unpacked again over an older one, its settings
    kept (KEEP) and the coach's plugin with them; never while the server runs. -> the add-ons unpacked."""
    import http.client
    import json
    csgo = os.path.join(DST, "game", "csgo")
    done = []
    for z, sub_dir in ADDONS:
        folder = os.path.join(csgo, "addons", sub_dir)
        try:
            with open(os.path.join(folder, MARK), encoding="utf-8") as fh:
                txt = fh.read().strip()
            try:
                mark = json.loads(txt)
            except ValueError:
                mark = None
            if not isinstance(mark, dict):   # an older marker: the SHA-256 alone, hashed once and written again
                mark = {"sha": txt}
        except OSError:
            mark = {}
        try:
            path, sha = _zip(z, log)
            st = os.stat(path)
            if sha is None and mark.get("size") == st.st_size and mark.get("mtime") == st.st_mtime_ns:
                continue   # the archive it was unpacked from, unchanged
            sha = sha or _sha(path)
        except (OSError, RuntimeError, ValueError, http.client.HTTPException) as e:
            # no archive to read or fetch (17/12): a working add-on already there is kept, only a first install fails
            if not os.path.isdir(folder):
                raise
            print(f"training server: no newer {sub_dir} available ({e}), the installed one kept", flush=True)
            continue
        new_mark = {"sha": sha, "size": st.st_size, "mtime": st.st_mtime_ns}
        if mark.get("sha") == sha:
            if mark != new_mark:   # the same archive copied again (or an older marker): no hashing next time
                try:
                    with open(os.path.join(folder, MARK), "w", encoding="utf-8") as fh:
                        json.dump(new_mark, fh)
                except OSError:
                    pass
            continue
        if os.path.isdir(folder) and _server_running():
            print(f"training server: a newer {sub_dir} waits for the server to stop", flush=True)   # the app's console only
            continue
        log(i18n.tr("Adding {what}…", what="Metamod:Source" if sub_dir == "metamod" else "CounterStrikeSharp"))
        _extract(path, csgo)
        with open(os.path.join(folder, MARK), "w", encoding="utf-8") as fh:
            json.dump(new_mark, fh)
        done.append(sub_dir)
    return done


_MAIN = threading.Lock()   # the app's watch (serve.server_copy_watch) and a warm-up's start: one at a time


def main(log=print):
    with _MAIN:
        return _main(log)


def addons(log=print):
    """The add-ons brought up to the archives' versions (a warm-up's start, the copy already current)."""
    with _MAIN:
        return _addons(log)


def _main(log=print):
    if not SRC or not os.path.isdir(os.path.join(SRC, "game", "csgo")):
        # the PC, not Wily alone: its folders are looked up once, when it starts, and it has no button to quit
        raise RuntimeError(i18n.tr("CS2 was not found on this PC: install it in Steam, then restart the PC"))
    if not _same_place(SRC, DST):
        raise RuntimeError(i18n.tr("The training server must be on the same drive as CS2 ({path}): its files are links to the game's, not copies", path=SRC))
    linked, copied, inf = 0, 0, _inf()
    for r in COPY_FILES:   # put aside while the game ran
        _drop(os.path.join(DST, r) + ASIDE)
    for root, dirs, files in os.walk(SRC):
        rel = os.path.relpath(root, SRC)
        nrel = os.path.normcase(rel)
        if any(nrel == d or nrel.startswith(d + os.sep) for d in SKIP_DIRS):
            dirs[:] = []
            continue
        os.makedirs(os.path.join(DST, rel), exist_ok=True)
        copy_here = any(nrel == d or nrel.startswith(d + os.sep) for d in COPY_DIRS)
        for f in files:
            r = os.path.normcase(os.path.join(rel, f))
            if r in SKIP_FILES or f.lower().endswith((".log", ".dmp", ".mdmp")):
                continue
            s, d = os.path.join(root, f), os.path.join(DST, rel, f)
            if os.path.exists(d):
                if copy_here or r in COPY_FILES:
                    # gameinfo.gi: the game's again, patched below. Any of them empty: its copy was cut (no room left, the PC off)
                    if r in COPY_FILES and not _same_copy(s, d) or os.path.getsize(s) and not os.path.getsize(d):
                        _copy_over(s, d)
                        copied += 1
                    continue
                try:
                    if os.path.samefile(s, d):
                        continue
                except OSError:
                    pass
                os.remove(d)   # replaced by a game update: link the new file
            if copy_here or r in COPY_FILES:
                shutil.copy2(s, d)
                copied += 1
            else:
                try:
                    os.link(s, d)
                except OSError as e:
                    raise RuntimeError(i18n.tr("The game's files can't be linked ({why}): CS2 must be on a drive that allows links (NTFS on Windows)",
                                               why=e.strerror)) from e
                linked += 1
            if (linked + copied) % 2000 == 0:
                log(i18n.tr("Linking the game's files: {n}…", n=linked + copied))
    csgo = os.path.join(DST, "game", "csgo")
    _addons(log)
    gi = os.path.join(csgo, "gameinfo.gi")
    t = open(gi, encoding="utf-8").read()
    if "csgo/addons/metamod" not in t:
        t = re.sub(r"(\n(\s*)Game\s+csgo\s*\n)", r"\n\2Game\tcsgo/addons/metamod\1", t, count=1)
        open(gi, "w", encoding="utf-8").write(t)
    new_plugin = plugin()
    if inf:   # last: a linking cut before here is done again (current)
        os.makedirs(os.path.dirname(DONE), exist_ok=True)
        with open(DONE, "w", encoding="utf-8") as fh:
            fh.write(inf)
    log(f"linked {linked}, copied {copied}; metamod in gameinfo: {'csgo/addons/metamod' in open(gi, encoding='utf-8').read()}"
        f"{'; the coach plugin added' if new_plugin else ''}")
    return {"linked": linked, "copied": copied, "plugin": new_plugin}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
