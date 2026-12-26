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
