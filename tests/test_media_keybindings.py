"""Check evaluated Hyprland bindings without sending keys or controlling playback.

Usage:
  nix eval --json .#nixosConfigurations.kirax1.config.home-manager.users.sumeet.wayland.windowManager.hyprland.settings.bind | python3 tests/test_media_keybindings.py
"""
import json
import sys
import unittest


BINDINGS = [entry["_args"] for entry in json.load(sys.stdin)]


class MediaKeybindingsTest(unittest.TestCase):
    def matching(self, key):
        return [entry for entry in BINDINGS if entry[0].lower() == key.lower()]

    def test_laptop_cluster(self):
        for key, command in {
            "SUPER + Prior": "previous",
            "SUPER + up": "play-pause",
            "SUPER + Next": "next",
        }.items():
            with self.subTest(key=key):
                self.assertEqual(self.matching(key), [[
                    key,
                    {"_type": "lua-inline", "expr": f'hl.dsp.exec_cmd("playerctl {command}")'},
                    {},
                ]])

    def test_no_super_arrow_focus_or_plain_navigation_capture(self):
        for key in ("left", "right", "down"):
            self.assertEqual(self.matching(f"SUPER + {key}"), [])
        for key in ("left", "right", "up", "down", "Prior", "Next"):
            self.assertEqual(self.matching(key), [])
        self.assertFalse(any(
            entry[0].lower() in {"super + left", "super + right", "super + up", "super + down"}
            and "hl.dsp.focus" in entry[1].get("expr", "")
            for entry in BINDINGS
        ))

    def test_volume_and_existing_media_controls_preserved(self):
        for key, command in {
            "XF86AudioRaiseVolume": "wpctl set-volume -l 1 @DEFAULT_AUDIO_SINK@ 5%+",
            "XF86AudioLowerVolume": "wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%-",
            "XF86AudioMute": "wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle",
        }.items():
            entries = self.matching(key)
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0][1]["expr"], f'hl.dsp.exec_cmd("{command}")')
            self.assertEqual(entries[0][2], {"locked": True, "repeating": True})
        for key, command in {
            "XF86AudioPrev": "previous", "XF86AudioNext": "next",
            "XF86AudioPlay": "play-pause", "XF86AudioPause": "play-pause",
        }.items():
            entries = self.matching(key)
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0][1]["expr"], f'hl.dsp.exec_cmd("playerctl {command}")')
            self.assertEqual(entries[0][2], {"locked": True})


if __name__ == "__main__":
    unittest.main()
