#!/usr/bin/env python3
"""SimCue – repeatable test scenes on iOS Simulator."""
import argparse
import fcntl
import json
import os
import plistlib
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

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


def validate(c):
    if not isinstance(c, dict) or not isinstance(c.get("bundle"), str):
        raise ValueError("Expected a config object with a bundle")
    slug(c["bundle"])
    for key in ("name", "device"):
        if key in c and not isinstance(c[key], str):
            raise ValueError(f"{key} must be a string")
    if "networkHook" in c and type(c["networkHook"]) is not bool:
        raise ValueError("networkHook must be a boolean")
    locales = c.get("locales", [])
    if not isinstance(locales, list) or any(not isinstance(v, str) or not re.fullmatch("[a-z]{2}-[A-Z]{2}", v) for v in locales):
        raise ValueError("Expected locales like en-US")
    if not isinstance(c.get("scenes", {}), dict):
        raise ValueError("scenes must be an object")
    for key, scene in c.get("scenes", {}).items():
        slug(key)
        if not isinstance(scene, dict) or not isinstance(scene.get("title", key), str):
            raise ValueError(f"Invalid scene: {key}")
        for field in ("arguments", "adapter"):
            if field in scene:
                items = scene[field]
                if not isinstance(items, list) or not items or not all(isinstance(x, str) and "\x00" not in x for x in items):
                    raise ValueError(f"{key}: expected a nonempty string array for {field}")
        prefs = scene.get("preferences", {})
        if not isinstance(prefs, dict) or any(not k or k.startswith("-") or "\x00" in k or
                type(v) not in (str, int, bool, float) for k, v in prefs.items()):
            raise ValueError(f"{key}: expected scalar preferences")
        if not any(scene.get(k) for k in ("arguments", "adapter", "preferences")):
            raise ValueError(f"{key}: missing preferences, arguments or adapter")
    return c


def write_config(path, c, create=False):
    validate(c)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            json.dump(c, f, indent=2, ensure_ascii=False, allow_nan=False)
            f.write("\n")
            f.flush()
            if create:
                os.link(tmp, path)
            else:
                tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def add_scene(path, key, title, prefs, arguments):
    slug(key)
    # Serialize read-modify-write even when two agents add different scenes.
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        c = validate(json.loads(path.read_text()))
        scenes = c.setdefault("scenes", {})
        if key in scenes:
            raise ValueError(f"Scene {key} already exists")
        scene = {"title": title or key}
        if prefs is not None:
            scene["preferences"] = prefs
        if arguments is not None:
            scene["arguments"] = arguments
        scenes[key] = scene
        write_config(path, c)
    finally:
        os.close(fd)


def installed(uid):
    raw = sim("listapps", uid)
    apps = json.loads(run("plutil", "-convert", "json", "-o", "-", "-", input=raw))
    return {bundle: app.get("CFBundleDisplayName") or app.get("CFBundleName") or bundle
            for bundle, app in apps.items() if app.get("ApplicationType") == "User"}


def preferences(uid, bundle):
    data = Path(sim("get_app_container", uid, bundle, "data"))
    file = data / "Library/Preferences" / (bundle + ".plist")
    if file.resolve() != file:
        raise ValueError("Unsafe preferences path")
    try:
        return plistlib.loads(file.read_bytes()), file
    except FileNotFoundError:
        return {}, file
    except plistlib.InvalidFileException:
        raise ValueError("Cannot read app preferences")


def detect(c, prefs):
    matches = []
    for name, scene in c.get("scenes", {}).items():
        expected = scene.get("preferences")
        if not expected or scene.get("arguments") or scene.get("adapter"):
            continue
        if all(type(prefs.get(k)) is type(v) and prefs[k] == v for k, v in expected.items()):
            matches.append(name)
    candidates = {k: v for k, v in prefs.items() if type(v) is bool and
                  re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", k) and
                  re.search("onboard|tutorial|welcome|first[_-]?launch|intro|^completed$", k, re.I) and
                  not re.search("token|secret|password|auth|session|credential", k, re.I)}
    return {"matches": matches, "candidates": candidates}


LINK_LABEL = "dev.simcue.attach"


def unlink():
    job = HOME / (LINK_LABEL + ".plist")
    if job.exists():
        domain = f"gui/{os.getuid()}/{LINK_LABEL}"
        if subprocess.run(["launchctl", "print", domain], capture_output=True).returncode == 0:
            run("launchctl", "bootout", domain)
        job.unlink()


def link(config, uid, bundle):
    # Session-scoped. Let launchd watch CoreSimulator instead of leaving a polling daemon.
    device_file = Path.home() / "Library/Developer/CoreSimulator/Devices" / uid / "device.plist"
    if not device_file.is_file():
        raise ValueError("Link requires a Simulator in the default device set")
    job = HOME / (LINK_LABEL + ".plist")
    unlink()
    job.write_bytes(plistlib.dumps({
        "Label": LINK_LABEL,
        "ProgramArguments": [sys.executable, str(Path(__file__).resolve()), "--config", str(config),
                             "--device", uid, "--bundle", bundle, "attach"],
        "WatchPaths": [str(device_file)],
        "AbandonProcessGroup": True,
        "ThrottleInterval": 2,
    }))
    run("launchctl", "bootstrap", f"gui/{os.getuid()}", str(job))
    print("Linked for this login session. Run simcue unlink to disable.")


def agent_prompt(config, bundle, uid):
    cli = shlex.join([sys.executable, str(Path(__file__).resolve()), "--config", str(config),
                      "--bundle", bundle, "--device", uid])
    return f"""Set up reusable SimCue test scenes for my local iOS Simulator app {bundle}.
Use this exact command prefix in the app workspace:
{cli}
Append one subcommand per invocation. If the config is absent, use init. Inspect list and detect first.
Check the app source for actual onboarding flags, debug launch arguments and test-only fixtures.
Treat candidates as hints. Never infer premium, server state or a screen from local flags alone.
Use scene NAME --title TITLE --preferences '{{"verifiedKey":true}}' with real keys or --arguments '["-VerifiedFlag","YES"]'.
Preserve existing scenes. Do not add executable adapters, access production, or include secrets.
If I requested snapshots, save the starting state under a unique name before changes.
Use mock NAME, verify the UI and save NAME only for durable states. Restore the starting snapshot afterward.
Never reset data. Run validate and list, then report selectable scenes, verified results and missing hooks.
The open panel refreshes automatically. Avoid sharing local paths or app data."""


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("simcue.json"))
    parser.add_argument("--bundle")
    parser.add_argument("--device")
    subs = parser.add_subparsers(dest="command", required=True)
    for name in ("save", "restore", "mock", "locale", "network"):
        subs.add_parser(name).add_argument("value")
    subs.add_parser("init", help="Create a project config for --bundle")
    scene = subs.add_parser("scene", help="Register a reusable scene without launching the app")
    scene.add_argument("key")
    scene.add_argument("--title")
    scene.add_argument("--preferences", type=json.loads)
    scene.add_argument("--arguments", type=json.loads)
    for name in ("list", "undo", "bar", "launch", "apps", "detect", "validate", "link", "unlink", "attach", "agent", "panel-data"):
        subs.add_parser(name)
    subs.add_parser("reset").add_argument("--yes", action="store_true", required=True)
    a = parser.parse_args()
    config = a.config.resolve()
    if a.command == "unlink":
        unlink()
        return
    if a.command == "attach":
        if subprocess.run(["pgrep", "-x", "Simulator"], capture_output=True).returncode:
            return
        if not a.device or not re.fullmatch(r"[0-9a-fA-F-]{36}", a.device):
            return
        file = Path.home() / "Library/Developer/CoreSimulator/Devices" / a.device / "device.plist"
        info = plistlib.loads(file.read_bytes())
        if info.get("state") not in (2, 3) or info.get("UDID") != a.device:
            return
    if a.command == "apps":
        d = device(a.device)
        print(json.dumps({"device": d["udid"], "apps": installed(d["udid"])}))
        return
    if a.command == "init":
        if config.exists():
            parser.error("Config already exists")
        if not a.bundle:
            parser.error("Specify --bundle BEFORE init. Run apps to list installed apps.")
        d = device(a.device)
        apps = installed(d["udid"])
        if a.bundle not in apps:
            parser.error("Bundle not installed. Run apps to list installed apps.")
        initial = {"bundle": a.bundle, "name": apps[a.bundle], "scenes": {}}
        if a.device:
            initial["device"] = a.device
        write_config(config, initial, create=True)
        print(json.dumps(initial))
        return
    c = validate(json.loads(config.read_text())) if config.exists() else {}
    if a.command in ("scene", "validate"):
        if not c or (a.bundle and c["bundle"] != a.bundle):
            parser.error("Select the matching config, or run init first")
        if a.command == "scene":
            add_scene(config, a.key, a.title, a.preferences, a.arguments)
        print(json.dumps({"ok": True, "config": str(config)}))
        return
    if a.bundle and a.bundle != c.get("bundle"):
        if c and a.command in ("panel-data", "attach"):
            parser.error("Config target changed. Quit and reopen the panel.")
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
    d = ({"name": info["name"], "udid": a.device} if a.command == "attach" else device(target))
    uid = d["udid"]
    base = HOME / uid / bundle
    base.mkdir(parents=True, exist_ok=True)
    if a.command == "agent":
        print(agent_prompt(config, bundle, uid))
    elif a.command in ("list", "detect", "panel-data"):
        prefs, file = preferences(uid, bundle)
        result = detect(c, prefs)
        if a.command != "detect":
            result.pop("candidates")
            result.update(bundle=bundle, name=c.get("name"), simulator=d["name"],
                          scenes={k: {"title": v.get("title", k)} for k, v in c.get("scenes", {}).items()},
                          snapshots=snapshots(base), locales=c.get("locales"),
                          networkHook=c.get("networkHook", False), undo=(base / UNDO / ".ready").exists())
            if a.command == "panel-data":
                result.update(watch=[str(config), str(base), str(file)],
                              prompt=agent_prompt(config, bundle, uid))
        print(json.dumps(result))
    elif a.command in ("bar", "attach", "link"):
        guard = (HOME / ".bar.lock").open("a+")
        try:
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            guard.seek(0)
            if a.command == "attach" or guard.read() == json.dumps([str(config), uid, bundle]):
                if a.command == "link":
                    link(config, uid, bundle)
                return
            raise ValueError("Right-click the SimCue button and quit the existing panel first.")
        guard.truncate(0)
        guard.write(json.dumps([str(config), uid, bundle]))
        guard.flush()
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
        if a.command == "link":
            link(config, uid, bundle)
        subprocess.Popen([str(exe), d["name"], sys.executable, str(Path(__file__).resolve()),
                          "--config", str(config), "--bundle", bundle, "--device", uid],
                         pass_fds=(guard.fileno(),), start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        with (base / ".lock").open("w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("A change is already running")
            if config.exists():
                os.chdir(config.parent)
            change(c, uid, base, a.command, getattr(a, "value", None))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.TimeoutExpired, TypeError, KeyError) as e:
        sys.exit(f"SimCue: {e}")
