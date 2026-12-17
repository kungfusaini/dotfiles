"""Headless picker tests: no live audio server or desktop is touched."""
import importlib.util
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "picker", Path(__file__).resolve().parents[1] / "home/scripts/desktop/audio-output-picker.py")
picker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(picker)


def sink(index, name, availability="availability unknown"):
    return {"index": index, "name": name, "description": "Same device",
            "ports": [{"availability": availability}]}


class PickerTests(unittest.TestCase):
    def test_choices_hide_disconnected_keep_unknown_and_duplicate_names(self):
        items = picker.choices([sink(1, "a"), sink(2, "b"),
                                sink(3, "hdmi", "not available")], "b")
        self.assertEqual(set(items.values()), {"a", "b"})
        self.assertTrue(any("(current)" in key and value == "b" for key, value in items.items()))

    def test_friendly_laptop_labels(self):
        prefix = "alsa_output.pci-0000_00_1f.3-platform-sof_sdw.HiFi__"
        self.assertEqual(picker.label(sink(1, prefix + "Speaker__sink")), "Laptop speakers")
        self.assertEqual(picker.label(sink(2, prefix + "Headphones__sink")), "3.5 mm speakers / headphones (manual)")

    @patch.object(picker, "pactl")
    @patch.object(picker, "audio_list")
    def test_moves_every_app_and_sets_future_default_without_changing_volume(self, listing, command):
        listing.side_effect = [[sink(2, "target")],
                               [{"index": 10, "sink": 1}, {"index": 11, "sink": 3},
                                {"index": 12, "sink": 2}]]
        command.return_value.returncode = 0
        picker.switch_output("target")
        self.assertEqual(command.call_args_list, [
            unittest.mock.call("set-default-sink", "target"),
            unittest.mock.call("move-sink-input", "10", "target", check=False),
            unittest.mock.call("move-sink-input", "11", "target", check=False)])

    @patch.object(picker, "pactl")
    @patch.object(picker, "audio_list", return_value=[])
    def test_unplugged_target_is_not_selected(self, listing, command):
        with self.assertRaises(RuntimeError):
            picker.switch_output("gone")
        command.assert_not_called()

    @patch.object(picker, "pactl")
    @patch.object(picker, "audio_list")
    def test_closed_stream_is_harmless(self, listing, command):
        listing.side_effect = [[sink(2, "target")], [{"index": 10, "sink": 1}], []]
        command.return_value.returncode = 1
        picker.switch_output("target")

    @patch.object(picker, "pactl")
    @patch.object(picker, "audio_list")
    def test_failed_live_stream_is_reported(self, listing, command):
        listing.side_effect = [[sink(2, "target")], [{"index": 10, "sink": 1}],
                               [{"index": 10, "sink": 1}]]
        command.return_value.returncode = 1
        with self.assertRaisesRegex(RuntimeError, "could not be moved"):
            picker.switch_output("target")

    def test_input_choices_exclude_monitor_sources(self):
        mic = sink(1, "mic")
        monitor = {**sink(2, "output.monitor"), "monitor_of_sink": 4}
        renamed_monitor = {**sink(3, "renamed"), "monitor_source": "output"}
        self.assertEqual(set(picker.choices([mic, monitor, renamed_monitor], "mic", True).values()), {"mic"})

    @patch.object(picker, "pactl")
    @patch.object(picker, "audio_list")
    def test_input_moves_calls_not_system_audio_capture(self, listing, command):
        listing.side_effect = [[sink(2, "microphone"), {**sink(4, "renamed"), "monitor_source": "speaker"}], [
            {"index": 10, "source": 1},
            {"index": 13, "source": 4},
            {"index": 11, "source": 3, "properties": {"stream.capture.sink": "true"}},
            {"index": 12, "source": 2}]]
        command.return_value.returncode = 0
        picker.switch_device("microphone", True)
        self.assertEqual(command.call_args_list, [
            unittest.mock.call("set-default-source", "microphone"),
            unittest.mock.call("move-source-output", "10", "microphone", check=False)])

    @patch.object(picker, "pactl")
    @patch.object(picker, "audio_list", return_value=[sink(1, "output.monitor")])
    def test_monitor_cannot_be_selected_as_microphone(self, listing, command):
        with self.assertRaises(RuntimeError):
            picker.switch_device("output.monitor", True)
        command.assert_not_called()

    @patch.object(picker, "switch_device")
    @patch.object(picker, "pactl")
    @patch.object(picker, "audio_list", return_value=[sink(1, "a"), sink(2, "b")])
    def test_input_cycle_uses_shared_selector(self, listing, command, switch):
        command.return_value.stdout = "a\n"
        with patch.object(sys, "argv", ["picker", "--input", "--cycle"]):
            picker.main()
        switch.assert_called_once_with("b", True)

    @patch.object(picker.subprocess, "run")
    @patch.object(picker, "switch_output")
    @patch.object(picker, "pactl")
    @patch.object(picker, "audio_list", return_value=[sink(1, "a")])
    def test_cancel_does_not_switch(self, listing, command, switch, run):
        command.return_value.stdout = "a\n"
        run.return_value = subprocess.CompletedProcess([], 1, "", "")
        with patch.object(sys, "argv", ["picker"]):
            picker.main()
        switch.assert_not_called()

    @patch.object(picker.subprocess, "run")
    @patch.object(picker, "switch_output")
    @patch.object(picker, "pactl")
    @patch.object(picker, "audio_list", return_value=[sink(1, "a")])
    def test_menu_selection_switches(self, listing, command, switch, run):
        command.return_value.stdout = "a\n"
        run.return_value = subprocess.CompletedProcess([], 0, "Same device (current) [1]\n", "")
        with patch.object(sys, "argv", ["picker"]):
            picker.main()
        switch.assert_called_once_with("a")


if __name__ == "__main__":
    unittest.main()
