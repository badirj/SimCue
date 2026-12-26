#!/usr/bin/env python3
"""SimCue – repeatable test scenes on iOS Simulator."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import plistlib

ROOT = Path(__file__).resolve().parent
HOME = Path.home() / "Library/Application Support/SimCue"
FOLDERS = ("Documents", "Library", "tmp")
UNDO = "_previous"


def run(*args, **kwargs):
    p = subprocess.run(args, capture_output=True, text=True, timeout=90, **kwargs)
    if p.returncode:
        raise ValueError(p.stderr.strip() or f"{args[0]} failed")
    return p.stdout.strip()


def sim(*args):
    return run("xcrun", "simctl", *args)


def slug(s):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}", s):
        raise ValueError(f"Invalid name: {s}")
    return s


def device(target):
    groups = json.loads(sim("list", "devices", "booted", "-j"))["devices"]
    devices = [d for group in groups.values() for d in group
               if target in (None, "booted", d["name"], d["udid"])]
    if len(devices) != 1:
        raise ValueError(f"Boot exactly one matching Simulator ({target or 'any'}).")
    return devices[0]


def snapshots(base):
    return sorted(p.name for p in base.glob("[A-Za-z0-9]*") if (p / ".ready").is_file())


def copy_data(src, dest):
    for name in FOLDERS:
        if (src / name).is_symlink():
            raise ValueError(f"Unsafe directory: {name}")
        if (src / name).exists():
            run("/bin/cp", "-cR", str(src / name), str(dest / name))
        else:
            (dest / name).mkdir()


def save(data, path):
    if path.exists() and path.name != UNDO:
        raise ValueError("Already saved. Choose another name.")
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        stage = Path(tmp) / "new"
        stage.mkdir()
        copy_data(data, stage)
        (stage / ".ready").touch()
        if path.exists():
            path.rename(Path(tmp) / "old")
        stage.rename(path)


def restore(data, path, before_swap=None):
    if not (path / ".ready").is_file():
        raise ValueError("Snapshot missing or incomplete")
    with tempfile.TemporaryDirectory(dir=data) as tmp:
        stage = Path(tmp)
        copy_data(path, stage)
        if before_swap:
            before_swap()
        swapped = []
        try:
            for name in FOLDERS:
                live = data / name
                old = stage / ("old-" + name)
                if live.exists():
                    live.rename(old)
                swapped.append((live, old))
                (stage / name).rename(live)
        except OSError:
            for live, old in reversed(swapped):
                if live.exists():
                    live.rename(stage / live.name)
                if old.exists():
                    old.rename(live)
            raise


def apply_snapshot(data, path, uid, bundle):
    # Replacing a plist alone leaves the Simulator preferences daemon stale.
    relative = Path("Library/Preferences") / (bundle + ".plist")
    src = path / relative
    if src.resolve() != src:
        raise ValueError("Unsafe preferences path")
    domain = data / "Library/Preferences" / bundle
    if (data / relative).resolve() != data / relative:
        raise ValueError("Unsafe live preferences path")

    def invalidate():
        if (data / relative).exists():
            try:
                sim("spawn", uid, "defaults", "delete", str(domain))
            except ValueError as e:
                if "not found" not in str(e):
                    raise

    restore(data, path, invalidate)
    domain.parent.mkdir(exist_ok=True, parents=True)
    if not src.exists():
        src = data / relative
        src.write_bytes(plistlib.dumps({}))
    sim("spawn", uid, "defaults", "import", str(domain), str(src))


def launch_args(command, value, scene):
    if command == "locale":
        if not re.fullmatch("[a-z]{2}-[A-Z]{2}", value):
            raise ValueError("Expected a locale like en-US")
        return ["-AppleLanguages", f"({value})", "-AppleLocale", value.replace("-", "_")]
    if command == "network":
        if value not in ("online", "offline"):
            raise ValueError("Expected online or offline")
        return ["-SimCueNetwork", value]
    return scene.get("arguments", [])


def change(c, uid, base, command, value):
    bundle = c["bundle"]
    scene = {}
    if command == "mock":
        scene = c.get("scenes", {}).get(value)
        if not scene or not any(scene.get(k) for k in ("preferences", "arguments", "adapter")):
            raise ValueError("Configure this test scene in simcue.json first.")
    if command == "network" and not c.get("networkHook"):
        raise ValueError("Enable a debug SimCueNetwork hook in this app first.")
    args = launch_args(command, value, scene)
    if command in ("save", "restore"):
        path = base / slug(value)
        if command == "save" and path.exists():
            raise ValueError("Already saved. Choose another name.")
        if command == "restore" and value not in snapshots(base):
            raise ValueError("Unknown snapshot")
    if command == "undo" and not (base / UNDO / ".ready").exists():
        raise ValueError("No previous state")
    data = Path(sim("get_app_container", uid, bundle, "data"))
    if not data.is_dir() or data.parent.name != "Application" or uid not in data.parts:
        raise ValueError("Expected an iOS Simulator app sandbox")
    try:
        sim("terminate", uid, bundle)
    except ValueError as e:
        if "found nothing to terminate" not in str(e):
            raise
    try:
        if command == "save":
            save(data, path)
        elif command == "undo":
            apply_snapshot(data, base / UNDO, uid, bundle)
            shutil.rmtree(base / UNDO)
        elif command in ("restore", "reset"):
            save(data, base / UNDO)
            if command == "restore":
                apply_snapshot(data, path, uid, bundle)
            else:
                with tempfile.TemporaryDirectory(dir=base) as tmp:
                    empty = Path(tmp)
                    (empty / ".ready").touch()
                    apply_snapshot(data, empty, uid, bundle)
        elif command == "mock":
            if scene.get("adapter"):
                run(*scene["adapter"], env=dict(os.environ, SIMCUE_DEVICE=uid,
                                                 SIMCUE_BUNDLE=bundle, SIMCUE_SCENE=value))
            prefs = scene.get("preferences", {})
            if prefs:
                dest = data / "Library/Preferences" / bundle
                if dest.resolve() != dest or Path(str(dest)+".plist").is_symlink():
                    raise ValueError("Unsafe preferences path")
                dest.parent.mkdir(exist_ok=True, parents=True)
                flags = {bool: "-bool", int: "-int", str: "-string", float: "-float"}
                for key, val in prefs.items():
                    if type(val) not in flags:
                        raise ValueError("Expected a scalar preference")
                save(data, base / UNDO)
                for key, val in prefs.items():
                    sim("spawn", uid, "defaults", "write", str(dest), key,
                        flags[type(val)], str(val))
    except Exception:
        sim("launch", uid, bundle)
        raise
    print(sim("launch", uid, bundle, *args))
    print(command, value or "", "·", bundle)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("simcue.json"))
    parser.add_argument("--bundle")
    parser.add_argument("--device")
    subs = parser.add_subparsers(dest="command", required=True)
    for name in ("save", "restore", "mock", "locale", "network"):
        subs.add_parser(name).add_argument("value")
    for name in ("list", "undo", "bar", "launch"):
        subs.add_parser(name)
    subs.add_parser("reset").add_argument("--yes", action="store_true", required=True)
    a = parser.parse_args()
    config = a.config.resolve()
    c = json.loads(config.read_text()) if config.exists() else {}
    if a.bundle and a.bundle != c.get("bundle"):
        c = {"bundle": a.bundle}
    if not c.get("bundle"):
        parser.error("Provide --bundle or a simcue.json in the current directory")
    bundle = slug(c["bundle"])
    target = a.device or c.get("device")
    if a.command == "bar":
        if target and target != "booted":
            groups = json.loads(sim("list", "devices", "available", "-j"))["devices"]
            matches = [item for group in groups.values() for item in group
                       if target in (item["name"], item["udid"])]
            if len(matches) != 1:
                raise ValueError("Set a unique Simulator name or UDID in simcue.json")
            target = matches[0]["udid"]
            if matches[0]["state"] == "Shutdown":
                sim("boot", target)
            run("open", "-a", "Simulator", "--args", "-CurrentDeviceUDID", target)
        else:
            run("open", "-a", "Simulator")
    d = device(target)
    uid = d["udid"]
    base = HOME / uid / bundle
    base.mkdir(parents=True, exist_ok=True)
    if a.command == "list":
        print(json.dumps(dict(c, snapshots=snapshots(base), simulator=d["name"],
                              undo=(base / UNDO / ".ready").exists())))
    elif a.command == "bar":
        contents = ROOT / ".build/SimCue.app/Contents"
        exe = contents / "MacOS/SimCue"
        exe.parent.mkdir(parents=True, exist_ok=True)
        source = ROOT / "Bar.swift"
        if not exe.exists() or source.stat().st_mtime > exe.stat().st_mtime:
            (contents / "Info.plist").write_bytes(plistlib.dumps({
                "CFBundleIdentifier": "dev.simcue.panel", "CFBundleName": "SimCue",
                "CFBundleVersion": "1", "CFBundleExecutable": "SimCue",
                "CFBundlePackageType": "APPL", "LSUIElement": True
            }))
            run("xcrun", "swiftc", str(source), "-o", str(exe))
            run("codesign", "--force", "--sign", "-", str(contents.parent))
        guard = (HOME / ".bar.lock").open("w")
        try:
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Right-click the SimCue button and quit the existing panel first.")
        subprocess.Popen([str(exe), sys.executable, str(Path(__file__).resolve()),
                          "--config", str(config), "--bundle", bundle, "--device", uid],
                         pass_fds=(guard.fileno(),), start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        with (base / ".lock").open("w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("A change is already running")
            change(c, uid, base, a.command, getattr(a, "value", None))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.TimeoutExpired, TypeError, KeyError) as e:
        sys.exit(f"SimCue: {e}")
