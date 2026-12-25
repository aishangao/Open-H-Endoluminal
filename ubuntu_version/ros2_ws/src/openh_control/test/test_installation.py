import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from openh_control.controller import Controller
from openh_control.installation import load_defaults, save_defaults, user_file


class InstallationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(os.environ, XDG_CONFIG_HOME=folder.name)
        env.start()
        self.addCleanup(env.stop)

    def test_first_run_and_saved_override(self):
        self.assertEqual(load_defaults(), (89., 91.))
        self.assertFalse(user_file().exists())
        save_defaults(Controller([90, 90], loaded=True))
        self.assertEqual(load_defaults(), (90., 90.))
        self.assertEqual(list(user_file().parent.iterdir()), [user_file()])

    def test_failed_replace_preserves_angles(self):
        save_defaults(Controller([89, 91], loaded=True))
        with patch.object(Path, "replace", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                save_defaults(Controller([90, 90], loaded=True))
        self.assertEqual(load_defaults(), (89., 91.))
        self.assertEqual(len(list(user_file().parent.iterdir())), 1)

    def test_invalid_yaml_fails_closed(self):
        user_file().parent.mkdir()
        for data in ("", "bad: [", "openh_control: {}", "openh_control: {ros__parameters: {left_initial_angle_deg: .nan, right_initial_angle_deg: 91}}"):
            user_file().write_text(data, encoding="utf8")
            with self.assertRaises(ValueError):
                load_defaults()

    def test_hidden_window(self):
        import tkinter as tk
        from openh_control.gui import Window
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(str(error))
        root.withdraw()
        self.addCleanup(root.destroy)
        with patch.object(tk, "Tk", return_value=root):
            window = Window(Controller(load_defaults(), loaded=True), True)
        field = window.entries[0]
        field.delete(0, "end")
        field.insert(0, "nan")
        window.start()
        self.assertFalse(window.running)
        field.delete(0, "end")
        field.insert(0, "90")
        self.assertTrue(window.apply())
        self.assertFalse(user_file().exists())
        window.save()
        self.assertEqual(load_defaults(), (90., 91.))
        window.start()
        self.assertTrue(window.running)
        window.draw("READY")
        self.assertTrue(all(e.instate(["disabled"]) for e in window.entries))
        with patch.object(root, "focus_get", return_value=None):
            window.check_focus()
        self.assertTrue(window.closed)
