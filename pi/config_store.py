"""Persistent settings + button assignments — mirrors the ESP32 config.json.

Structure (identical to the firmware so configs are interchangeable):

  {
    "settings": { "masterGain": 1.0, "startDelay": 500,
                  "fadeInMs": 80, "fadeOutMs": 120 },
    "buttons":  [ { "file": "track1.wav", "gain": 1.0, "loop": true }, ... ]
  }
"""
import json
import threading

import hwconfig

_lock = threading.Lock()


class Config:
    def __init__(self):
        # Defaults match storage.cpp loadConfig()
        self.master_gain  = 1.0
        self.test_gain    = 0.5     # separate gain for test tone/noise/test-file
        self.start_delay  = 500     # ms before playback after lifting the handset
        self.fade_in_ms   = 80.0
        self.fade_out_ms  = 120.0
        self.button_files = ["track%d.wav" % (i + 1) for i in range(hwconfig.NUM_BUTTONS)]
        self.button_gain  = [1.0] * hwconfig.NUM_BUTTONS
        self.button_loop  = [True] * hwconfig.NUM_BUTTONS
        self.led_playback_color = [220, 100,  0]   # warm amber
        self.led_cancel_color   = [200,  15,  0]   # red

    # ── Load / save ──────────────────────────────────────────────────────────
    def load(self):
        try:
            with open(hwconfig.CONFIG_PATH, "r") as f:
                doc = json.load(f)
        except (FileNotFoundError, ValueError):
            print("No config.json — using defaults")
            return self

        s = doc.get("settings", {})
        self.master_gain = float(s.get("masterGain", self.master_gain))
        self.test_gain   = float(s.get("testGain", self.test_gain))
        self.start_delay = int(s.get("startDelay", self.start_delay))
        self.fade_in_ms  = float(s.get("fadeInMs", self.fade_in_ms))
        self.fade_out_ms = float(s.get("fadeOutMs", self.fade_out_ms))
        self.led_playback_color = s.get("ledPlaybackColor", self.led_playback_color)
        self.led_cancel_color   = s.get("ledCancelColor",   self.led_cancel_color)

        buttons = doc.get("buttons", [])
        for i in range(min(hwconfig.NUM_BUTTONS, len(buttons))):
            b = buttons[i]
            if isinstance(b, dict):
                self.button_files[i] = b.get("file", self.button_files[i])
                self.button_gain[i]  = float(b.get("gain", 1.0))
                self.button_loop[i]  = bool(b.get("loop", True))
            else:                                   # legacy: plain filename string
                self.button_files[i] = str(b)
        return self

    def save(self):
        doc = {
            "settings": {
                "masterGain": self.master_gain,
                "testGain":   self.test_gain,
                "startDelay": self.start_delay,
                "fadeInMs":         self.fade_in_ms,
                "fadeOutMs":        self.fade_out_ms,
                "ledPlaybackColor": self.led_playback_color,
                "ledCancelColor":   self.led_cancel_color,
            },
            "buttons": [
                {"file": self.button_files[i],
                 "gain": self.button_gain[i],
                 "loop": self.button_loop[i]}
                for i in range(hwconfig.NUM_BUTTONS)
            ],
        }
        with _lock:
            tmp = hwconfig.CONFIG_PATH + ".tmp"
            with open(tmp, "w") as f:
                json.dump(doc, f, indent=2)
            import os
            os.replace(tmp, hwconfig.CONFIG_PATH)   # atomic — survives power loss mid-write
