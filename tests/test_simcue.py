import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import simcue


class Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.live = self.root / "device/Application/id"
        self.doc = self.live / "Documents/progress"
        self.doc.parent.mkdir(parents=True)
        self.doc.write_text("first")
        self.saved = self.root / "saved"

    def test_round_trip(self):
        simcue.save(self.live, self.saved)
        self.doc.write_text("second")
        with self.assertRaises(ValueError):
            simcue.save(self.live, self.saved)
        simcue.restore(self.live, self.saved)
        self.assertEqual(self.doc.read_text(), "first")
        self.assertEqual(simcue.snapshots(self.root), ["saved"])

    def test_unsafe_names(self):
        for name in ["", "/tmp", "../a", ".", "..", "_previous", "a/b", "-test"]:
            with self.assertRaises(ValueError):
                simcue.slug(name)

    def test_incomplete(self):
        with self.assertRaises(ValueError):
            simcue.restore(self.live, self.saved)
        self.assertEqual(self.doc.read_text(), "first")

    @patch("simcue.sim")
    def test_reset_undo(self, sim):
        sim.return_value = str(self.live)
        config = {"bundle": "test.app"}
        simcue.change(config, "device", self.root, "reset", None)
        self.assertFalse(self.doc.exists())
        simcue.change(config, "device", self.root, "undo", None)
        self.assertEqual(self.doc.read_text(), "first")
        self.assertTrue(any("import" in c.args for c in sim.call_args_list))

    @patch("simcue.sim")
    def test_no_fake_offline_or_premium(self, sim):
        for command, value in [("network", "offline"), ("mock", "premium-user"), ("locale","xx")]:
            with self.assertRaises(ValueError):
                simcue.change({"bundle": "test.app"}, "device", self.root, command, value)
        sim.assert_not_called()

    @patch("simcue.sim")
    def test_ambiguous_device(self, sim):
        sim.return_value = '{"devices":{"iOS":[{"name":"A","udid":"1"},{"name":"A","udid":"2"}]}}'
        with self.assertRaises(ValueError):
            simcue.device("A")
        self.assertEqual(simcue.device("2")["udid"], "2")

    def test_agent_can_build_config_without_overwriting(self):
        config = self.root / "simcue.json"
        initial = {"bundle": "test.app", "networkHook": True}
        simcue.write_config(config, initial, create=True)
        simcue.add_scene(config, "intro", "Start", {"done": False}, None)
        simcue.add_scene(config, "pro", "Pro", None, ["-TestPro", "YES"])
        original = config.read_bytes()
        for name in ("intro", "../bad"):
            with self.assertRaises(ValueError):
                simcue.add_scene(config, name, None, {"done": True}, None)
        with self.assertRaises(FileExistsError):
            simcue.write_config(config, initial, create=True)
        self.assertEqual(config.read_bytes(), original)
        import json
        result = json.loads(original)
        self.assertTrue(result["networkHook"])
        self.assertEqual(set(result["scenes"]), {"intro", "pro"})

    def test_detection_requires_exact_typed_local_evidence(self):
        config = {"scenes": {
            "intro": {"preferences": {"done": False}},
            "zero": {"preferences": {"done": 0}},
            "partial": {"preferences": {"done": False, "seen": True}},
            "pro": {"arguments": ["-Pro", "YES"]},
            "server": {"preferences": {"done": False}, "adapter": ["./seed"]}
        }}
        self.assertEqual(simcue.detect(config, {"done": False})["matches"], ["intro"])
        self.assertFalse(simcue.detect(config, {})["matches"])

    def test_detection_filters_personal_data(self):
        prefs = {"flutter.onboarding_completed": True, "introAuth": False,
                 "secret": "value", "tutorialSession": True, "name": "tester",
                 "welcomeEmail": "private", "streak": 5}
        self.assertEqual(simcue.detect({}, prefs)["candidates"], {"flutter.onboarding_completed": True})

    def test_invalid_scene_keeps_original(self):
        config = self.root / "simcue.json"
        simcue.write_config(config, {"bundle": "test.app"})
        original = config.read_bytes()
        for prefs, args in [({}, None), (["a"], None), ({"key": []}, None),
                            ({"-bad": 1}, None), (None, "unsafe"), (None, [3])]:
            with self.assertRaises(ValueError):
                simcue.add_scene(config, "bad", None, prefs, args)
            self.assertEqual(config.read_bytes(), original)

    def test_agent_prompt_quotes_workspace_and_pins_device(self):
        config = self.root / "shared workspace/simcue.json"
        prompt = simcue.agent_prompt(config, "test.app", "test-device")
        import shlex
        command = shlex.split(prompt.splitlines()[2])
        self.assertEqual(command[-6:], ["--config", str(config), "--bundle", "test.app",
                                        "--device", "test-device"])

    def test_link_watches_only_selected_device_for_this_session(self):
        import plistlib
        device_file = self.root / "Library/Developer/CoreSimulator/Devices/test-device/device.plist"
        device_file.parent.mkdir(parents=True)
        device_file.touch()
        with patch.object(simcue, "HOME", self.root), patch.object(Path, "home", return_value=self.root), \
                patch("simcue.run") as launch:
            simcue.link(self.root / "simcue.json", "test-device", "test.app")
            args = launch.call_args.args
            self.assertEqual(args[:2], ("launchctl", "bootstrap"))
            job = plistlib.loads(Path(args[-1]).read_bytes())
            self.assertEqual(job["WatchPaths"], [str(device_file)])
            self.assertEqual(job["ProgramArguments"][-1], "attach")
            self.assertNotIn("KeepAlive", job)
