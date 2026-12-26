# SimCue for coding agents

Goal: give the developer named, repeatable scenarios that appear in the panel on their next launch. Use the installed `simcue` executable or the absolute path to `simcue.py`. All global flags go before the subcommand. Use `--config /path/to/simcue.json` consistently when working outside the project directory.

## Discover

1. Read the app source, including routing, defaults, debug entry points and test fixtures. Check the intended target with `simcue apps`. Pass `--device UDID` if several devices are booted.
2. Preserve the existing config and named snapshots. For an unconfigured installed app, run `simcue --bundle BUNDLE init`. Use `simcue agent` for a project-specific prompt.
3. Read `simcue list` and `simcue detect`. Both print JSON. Detection reports exact local preference matches and a filtered set of boolean hints. Confirm the key, value type and direction in code before using a hint. Missing, stale or ambiguous values do not establish the current screen.

## Choose a representation

- For an app-owned boolean gate, register a scene. For Cue Lab, run `simcue scene intro --title "Welcome" --preferences '{"completed":false}'`.
- For launch-only fixtures, use an existing debug hook. For Cue Lab, run `simcue scene pro --title "Premium preview" --arguments '["-SimCuePremium","YES"]'`. Never represent a fixture as a real subscription.
- For durable local state, capture a named snapshot with `simcue save NAME`. This stops and relaunches the app. It cannot capture the navigation stack, server, Keychain or launch arguments.
- If a scenario needs a new test hook, explain the gap. Do not invent flags or run unknown adapters. Review existing adapters before invoking them. Do not modify production accounts.

## Verify and hand off

Register scenes before starting the app. Registration is atomic, fails on duplicate names and never executes the scene. Validate the config with `simcue validate`. When asked to test or capture states, save a unique starting snapshot before changes, apply each scene with `simcue mock NAME`, and verify the visible UI. For snapshot scenarios verify again after `simcue restore NAME`. Restore the starting snapshot when finished unless the developer requested a different final state. Never reset data as a discovery step.

Finish with `simcue list`. Check that the requested entries appear. Run `simcue bar` to open the controls. The developer can use `simcue link` to follow simulator boots for this login session. Report which scenarios were visually verified, which rely on launch flags and which still need fixtures. Keep paths, simulator identifiers, saved app data and secrets out of shared artifacts.
