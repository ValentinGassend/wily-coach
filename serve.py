"""Wily's launcher: python serve.py (the app at http://127.0.0.1:8765; --no-browser starts it without opening it).

The app is the package wily/ (its web server: wily/app/serve.py). This file stays at the root for everything that starts
serve.py: the installer's shortcuts, Wily.bat, wily.sh, and the relaunch after an update by the version before it."""
import os
import runpy
import shutil
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def move_in(here=HERE):
    """An update's new code, unpacked whole into _code_new (.ready says so: wily/app/updater.py, apply_code), moved over the
    app's files one by one, VERSION.json last. Called by the update, and at every start: a PC switched off in the middle
    left the two versions mixed, maybe unable to start, so the rest goes in before anything of wily/ is read."""
    new = os.path.join(here, "_code_new")
    if not os.path.exists(os.path.join(new, ".ready")):
        return
    files = [os.path.relpath(os.path.join(d, n), new) for d, _, names in os.walk(new) for n in names if n != ".ready"]
    for n in sorted(files, key=lambda n: (n == "VERSION.json", n)):
        src, to = os.path.join(new, n), os.path.join(here, n)
        os.makedirs(os.path.dirname(to), exist_ok=True)
        for i in range(100):   # a file being read (an antivirus) is waited for
            try:
                if os.name == "posix" and os.path.exists(to):   # wily.sh stays a file one can run: a zip carries no rights
                    shutil.copymode(to, src)
                os.replace(src, to)
                break
            except FileNotFoundError:   # already moved: Wily was started a second time meanwhile
                break
            except PermissionError:
                if i == 99:
                    raise
                time.sleep(0.05)
    shutil.rmtree(new, ignore_errors=True)


if __name__ == "__main__":
    try:
        move_in()
    except OSError as e:
        print("update: its files did not all go in, tried again at the next start:", e, flush=True)
    runpy.run_module("wily.app.serve", run_name="__main__", alter_sys=True)
