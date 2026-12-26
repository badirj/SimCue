# SimCue

Replay onboarding, jump to a saved profile, or test a new language without reinstalling your app. SimCue puts a small button next to the iOS Simulator toolbar. Click it to open the side panel, or run the same scenarios from your terminal.

**macOS · iOS Simulator · SwiftUI + Python · MIT**

SimCue runs as a separate macOS utility. It follows the Simulator window without changing Xcode or Apple’s Simulator app.

## Copy this into your coding agent

Open your iOS app project in Codex, Claude Code, or another agent with terminal access. Copy the entire prompt below.

```text
Set up SimCue for this iOS app so I can pick test scenarios from a panel beside Simulator.

Use https://github.com/badirj/SimCue for the CLI and read AGENT_GUIDE.md. If SimCue
is missing, clone it to a tools directory outside this app and use its simcue.py
with the absolute path to this project's simcue.json.

Inspect the app source, routes, saved preferences, debug hooks and test fixtures.
Identify the installed app and booted simulator. Create or extend simcue.json
without overwriting existing scenes or snapshots.

Cover first launch, onboarding in progress and complete, signed-in and signed-out
states, free and premium, credits or limits, empty and populated screens, and
app-specific success, loading, error and offline states where supported. Use verified
local preferences, existing debug hooks, or sandbox fixtures. Build a debug-only
test entry point if needed. Use test identities and keep live accounts, payments
and production data outside this workflow.

Save a uniquely named starting snapshot before changing local data. Register scenes
with simcue scene, use simcue mock to launch them, and verify the visible result.
Capture with simcue save only when a scenario survives relaunch, then check it with
simcue restore. Validate the config, open simcue bar, and leave the requested
scenarios selectable. Tell me which worked visibly and which need a fixture or
backend adapter. Keep app data, credentials and machine-specific paths out of commits.
```

## Try it

Requires macOS, Xcode with an iOS Simulator runtime, Python 3.9+, and an APFS home directory. Start one iPhone Simulator first.

```sh
git clone https://github.com/badirj/SimCue.git
cd SimCue
./examples/install-demo.sh
cp examples/demo.json simcue.json  # in a fresh checkout
./simcue.py bar
```

Click **SimCue** beside the toolbar, then **Onboarding**. Tap **Get started** in Cue Lab and save a snapshot with **Save current**. Now switch back to onboarding and click your snapshot to return home.

Click **SimCue** again or **×** to collapse. Right-click **SimCue** and choose **Quit SimCue** before switching projects. Double-click SimCue.command to start it again. Closing the device window or quitting Simulator exits the panel after pending changes finish. Both controls hide when you switch apps or minimize Simulator. They return in their previous state when you switch back.

The panel tracks the named window and pins commands to the device UDID. Use a single visible phone if macOS hides window titles. The launcher waits up to 30 seconds for a window on startup.

Run `./simcue.py link` with the target booted to have macOS reopen the panel on that device’s next boot during this login session. This replaces any previous link. It registers a launchd file watch for the local CoreSimulator device plist. No always-running helper is needed. Run `./simcue.py unlink` to remove the watch. The feature uses the default device directory and depends on the local runtime writing boot events. Use `bar` manually if needed.

## Set up an app with a coding agent

Click **Copy AI prompt** in the panel and paste it into your local coding assistant in the app workspace. The prompt includes local paths, bundle and device ID. Review it before sharing. SimCue itself never calls an AI service.

For a fresh project, give your assistant [the agent guide](AGENT_GUIDE.md) or run these commands in the project directory with the CLI on PATH.

```sh
simcue apps
simcue --bundle dev.simcue.lab init
simcue detect
simcue scene intro --title "Welcome" --preferences '{"completed":false}'
simcue scene home --title "Home" --preferences '{"completed":true}'
simcue validate
simcue list
simcue bar
```

These flags are for Cue Lab. Confirm your own keys in source. The panel watches the config, local snapshot directory and preferences for changes. A checkmark means that exactly one preferences-only scene matches the values on disk. Launch arguments, backend state, current screen and missing keys cannot be inferred. No snapshot is captured automatically.

## Try more commands with the demo config

```sh
./simcue.py mock onboarding
./simcue.py save welcome
./simcue.py mock home
./simcue.py save onboarding-complete
./simcue.py restore welcome
./simcue.py restore onboarding-complete
./simcue.py mock premium-user
./simcue.py mock streak-30
./simcue.py network offline
./simcue.py locale tr-TR
./simcue.py reset --yes
./simcue.py undo
```

Optional shortcut: run `ln -s "$PWD/simcue.py" ~/.local/bin/simcue` if that directory is on PATH. Config is read from the working directory. Use Refresh if an external change is delayed.

## Use your app

For basic snapshots, run `./simcue.py --bundle com.example.app save first-run` with your installed app. For scenes, copy an example to simcue.json, edit the bundle and optional device name or UDID, and use the preference keys your build actually reads. The panel can boot a configured simulator. A launch always starts a new process, disconnecting any debugger. Saving captures persistent data only. An in-memory navigation stack, permission prompts, Keychain, app groups and server accounts are outside the snapshot.

- **preferences** sets scalar UserDefaults values. A flag can skip an onboarding gate. Use a saved profile when later screens require complete data.
- **arguments** passes strings to this launch only. Cue Lab reads mock values from UserDefaults launch arguments. See examples/Lab.swift. The locale command supplies AppleLanguages and AppleLocale. An app-specific language override may take precedence.
- **networkHook** enables the SimCueNetwork launch argument. Connect it to a debug-only network client that returns an offline error. The demo shows the UI state. Connectivity on the Mac and simulator stays unchanged.
- **adapter** runs a trusted executable before launch. For example, add `"adapter": ["./scripts/seed-test-user", "30"]` to a scene. It receives SIMCUE_DEVICE, SIMCUE_BUNDLE and SIMCUE_SCENE in its environment. Exit nonzero to abort the scene. Use a sandbox backend and test identities only. Local undo cannot roll back external changes. Review config before running because adapters execute with your permissions.

Use `--config examples/demo.json` before the command to select another config. Premium and streak require integration in each app.

## Storage and recovery

SimCue clones Documents, Library and tmp under ~/Library/Application Support/SimCue/<device>/<bundle>. These private, unencrypted files may contain credentials. Keep them local and remove old snapshots when no longer needed. Use disposable test data. Restore, reset and preference scenes keep one previous sandbox for undo. Save a named backup before experiments. Named saves refuse to overwrite. Restore snapshots on the same app version. After an interrupted operation, check `list` and restore a known backup.

Run `python3 -m unittest discover -s tests` for local tests. The demo script builds directly with the active Xcode toolchain. No third-party dependencies.

## Contributing

Issues and pull requests are welcome. Include the macOS, Xcode and simulator runtime versions when reporting an issue. Reproduce with Cue Lab where possible. Keep app data, credentials and local configurations out of reports and commits.

## License

[MIT](LICENSE)
