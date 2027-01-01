"""The players' package tried with its own Python, before it is published (22/12: the 0.0.2 went out without a library the
warm-up needed; this PC had it, and every session failed at the players').

    <package>/python/python.exe -s tools/checks/check_package.py <package folder> [--jobs 3]        (make_beta.py runs it)

1. every module the code imports, at the top or inside a function, is in the package's Python, and each of Wily's own loads;
2. a new player's sessions, from the package's own files: the whole warm-up and each block, on each map of the base;
3. a player who imported a demo (import_..., faceit_...: no number for its match) has their situations to replay.
Nothing is written to this PC's training server (COACH_CS2SERVER: a temporary folder); the package's out/ keeps what the
sessions leave there, like a player's. Exit code 1, and what failed, when one of them does not hold."""
import ast
import importlib
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

# not in the package on purpose
OPTIONAL = {"fcntl": "Linux only (config.py)", "zstandard": "installed with the player's first FACEIT demo (pipeline._zstd)"}
BLOCKS = ("crossfire", "defend", "push", "nade")   # what every map of the base has; a boost, a situation: not everywhere
NOBODY = "76561197960265728"   # the first SteamID64: nobody's


def imports(root):
    """{top-level module: [file:line, ...]} of the package's code, the lazy imports inside functions too."""
    out = {}
    for d, ds, fs in os.walk(os.path.join(root, "wily")):
        ds[:] = [x for x in ds if x != "__pycache__"]
        for p in (os.path.join(d, f) for f in fs if f.endswith(".py")):
            with open(p, encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), p)
            for n in ast.walk(tree):
                names = ([a.name for a in n.names] if isinstance(n, ast.Import)
                         else [n.module] if isinstance(n, ast.ImportFrom) and not n.level and n.module else [])
                for x in names:
                    out.setdefault(x.split(".")[0], []).append(f"{os.path.relpath(p, root)}:{n.lineno}")
    return out


def missing(root):
    """What the code imports and this Python (the package's) does not have."""
    here = {"wily", "serve", "make_server"}   # the package's own: the root and plugin/ are put on the path by the code
    return {m: w for m, w in imports(root).items() if m not in here and m not in OPTIONAL and importlib.util.find_spec(m) is None}


def one_map(root, mp):
    """The sessions of a new player on that map. -> its line, BAD first when one failed"""
    sys.path.insert(0, root)
    os.chdir(root)
    from wily.training import train
    out, bad = [], False
    for k in (None,) + BLOCKS + ("wallbang",):
        t = time.time()
        try:
            s = train.build(NOBODY, 20, mp, focus=k, record=False)
            n = sum(len(b["drills"]) for b in s["blocks"])
            got = f"{n} drills" if k else "+".join(b["kind"] for b in s["blocks"])
            bad |= not n
        except ValueError as e:   # nothing of it on this map: said to the player, and wrong for a block every map has
            got, bad = str(e), bad or k != "wallbang"
        except Exception as e:
            got, bad = f"{type(e).__name__}: {e}", True
        out.append(f"{k or 'warm-up'}: {got} ({time.time() - t:.0f} s)")
    return f"{'BAD ' if bad else 'ok  '}{mp}: " + " · ".join(out)


def imported(root):
    """The situations of a player who has a match of Steam's, an imported demo and a FACEIT one, from made-up tables in a
    temporary folder (22/12: one imported demo, and the whole warm-up failed). -> its line"""
    sys.path.insert(0, root)
    import json
    import pandas as pd
    from wily.core import config
    tmp = tempfile.mkdtemp(prefix="wily_check_")
    config.OUT, config.PLAYERS = os.path.join(tmp, "out"), os.path.join(tmp, "out", "players")
    from wily.training import replay
    replay._has_demo = lambda mid: True
    other, mids = str(int(NOBODY) + 1), ("3800000000000000001", "import_0123456789abcdef", "faceit_1-0a1b2c3d")
    try:
        for mid in mids:
            deep, mine = os.path.join(config.OUT, "deep", mid), os.path.join(config.player_dir(NOBODY), "matches", mid)
            os.makedirs(deep)
            os.makedirs(mine)
            with open(os.path.join(mine, "stats.json"), "w", encoding="utf-8") as fh:
                json.dump({"map": "de_mirage"}, fh)
            pd.DataFrame([{"round": 1, "tick": 1000, "killer": other, "victim": NOBODY, "killer_name": "x", "weapon": "ak47", "distance": 12.0, "t": 20.0,
                           "traded": False, "opening": True, "victim_side": "CT", "victim_zone": "BombsiteA"}]).to_parquet(os.path.join(deep, "duels.parquet"))
            pd.DataFrame([{"round": 1, "steamid": s, "side": c, "won": c == "T", "primary": "M4A4", "pistol": "USP-S"}
                          for s, c in ((NOBODY, "CT"), (other, "T"))]).to_parquet(os.path.join(deep, "loadout.parquet"))
        got = {s["mid"] for s in replay.scenarios(NOBODY, 40)}
        return f"{'ok  ' if got == set(mids) else 'BAD '}imported demos: {len(got)} of {len(mids)} matches with their situations"
    except Exception as e:
        return f"BAD  imported demos: {type(e).__name__}: {e}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    root = os.path.abspath(sys.argv[1])
    if "--map" in sys.argv:
        print(one_map(root, sys.argv[sys.argv.index("--map") + 1]))
        return 0
    if "--imported" in sys.argv:
        print(imported(root))
        return 0
    bad = missing(root)
    for m, w in sorted(bad.items()):
        print(f"BAD  {m} is not in the package's Python: {', '.join(w[:4])}")
    print(f"libraries: {len(bad)} missing", flush=True)
    sys.path.insert(0, root)
    # each module of Wily's loaded once (25/12): a file left out of the package stopped Wily itself, and the sessions below
    # don't go through it
    own = sorted({w.split(":")[0][:-3].replace(os.sep, ".").removesuffix(".__init__") for ws in imports(root).values() for w in ws})
    for m in own:
        try:
            importlib.import_module(m)
        except Exception as e:
            bad[m] = [str(e)]
            print(f"BAD  {m} does not load: {type(e).__name__}: {e}")
    print(f"modules: {len(own)} loaded", flush=True)
    from wily.training import train
    server = tempfile.mkdtemp(prefix="wily_check_")
    env = dict(os.environ, COACH_CS2SERVER=server, PYTHONNOUSERSITE="1", PYTHONIOENCODING="utf-8")

    def run(mp):   # a map, or None: the imported demos
        r = subprocess.run([sys.executable, "-s", os.path.abspath(__file__), root, *(["--map", mp] if mp else ["--imported"])], cwd=root, env=env, capture_output=True, text=True, encoding="utf-8")
        line = next((x for x in r.stdout.splitlines() if x.startswith(("ok  ", "BAD "))), None)
        line = line or f"BAD  {mp or 'imported demos'}: {(r.stderr or r.stdout)[-400:]}"
        print(line, flush=True)
        return line.startswith("ok")
    jobs = int(sys.argv[sys.argv.index("--jobs") + 1]) if "--jobs" in sys.argv else 3
    maps = list(train.base_maps())
    try:
        with ThreadPoolExecutor(jobs) as ex:
            demos, *good = ex.map(run, [None, *maps])
    finally:
        shutil.rmtree(server, ignore_errors=True)
    print(f"sessions: {sum(good)} maps of {len(maps)}")
    return int(bool(bad) or not demos or not all(good) or not maps)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
