"""GPIO dial buttons + hook switch — mirrors buttons.cpp.

Interaction model (toggle-switch buttons):
  - Toggle a button ON while handset DOWN  -> pre-select that track.
  - Toggle a button ON while handset UP    -> play that track immediately.
  - Toggle a button OFF while it's playing -> fade out and stop.
  - Lift the handset with a button ON      -> play the selected/active button.
  - Lift the handset with no button ON     -> wait; do nothing until a button is toggled ON.
  - Put the handset DOWN                   -> fade out and stop.
  - Reset switch                           -> physically untoggles buttons (their when_released
                                             handlers fire and stop audio); also calls stop_fade
                                             directly as a safety net.

The phone's dial buttons are LATCHING (toggle) switches, not momentary.
gpiozero Button(pull_up=True):
  when_pressed  = switch closed = pin LOW  = button toggled ON
  when_released = switch opened = pin HIGH = button toggled OFF
"""
import subprocess
import time
from collections import deque

import analytics
import hwconfig
import logbus

_SHUTDOWN_COUNT  = 6    # hang-ups needed
_SHUTDOWN_WINDOW = 5.0  # seconds


class HandsetController:
    def __init__(self, player):
        self.player = player
        self.handset_up = False
        self._buttons = []
        self._hook = None
        self._reset = None
        # Logical toggle state for each button (True = ON = currently latched down)
        self._btn_on = [False] * hwconfig.NUM_BUTTONS
        self._hangup_times = deque(maxlen=_SHUTDOWN_COUNT)
        self._leds = None

    def is_handset_up(self):
        return self.handset_up

    def _active_button(self):
        """Return the index of the first ON button, or -1 if none are ON."""
        for i, on in enumerate(self._btn_on):
            if on:
                return i
        return -1

    def setup(self):
        from gpiozero import Button   # imported here so the rest runs off-Pi

        for i, pin in enumerate(hwconfig.BUTTON_PINS):
            b = Button(pin, pull_up=True, bounce_time=hwconfig.BUTTON_DEBOUNCE_S)
            b.when_pressed  = self._make_press_handler(i)
            b.when_released = self._make_release_handler(i)
            self._buttons.append(b)

        # Sync initial toggle state from actual hardware (buttons may already be ON at boot)
        self._btn_on = [b.is_pressed for b in self._buttons]

        self._hook = Button(hwconfig.PIN_HOOK, pull_up=True,
                            bounce_time=hwconfig.HOOK_DEBOUNCE_S)
        self._hook.when_released = self._on_lift
        self._hook.when_pressed  = self._on_hook_down
        self.handset_up = not self._hook.is_pressed

        self._reset = Button(hwconfig.PIN_RESET, pull_up=True,
                             bounce_time=hwconfig.RESET_DEBOUNCE_S)
        self._reset.when_pressed = self._on_reset

        logbus.log("Buttons ready on pins %s, hook on pin %d, reset on pin %d (handset %s)" %
              (hwconfig.BUTTON_PINS, hwconfig.PIN_HOOK, hwconfig.PIN_RESET,
               "up" if self.handset_up else "down"))

    def _make_press_handler(self, idx):
        """Toggle ON: button latched down (pin LOW)."""
        def handler():
            self._btn_on[idx] = True
            logbus.log("Button %d ON" % (idx + 1))
            analytics.on_button_event(idx, True, self.handset_up)
            if self.handset_up:
                self.player.play_button(idx)      # play immediately
            else:
                self.player.select(idx)           # pre-select for when lifted
        return handler

    def _make_release_handler(self, idx):
        """Toggle OFF: button released back to open (pin HIGH)."""
        def handler():
            self._btn_on[idx] = False
            logbus.log("Button %d OFF" % (idx + 1))
            analytics.on_button_event(idx, False, self.handset_up)
            # If this button's track is currently playing, stop it
            if self.player.active_button == idx:
                self.player.stop_fade()
        return handler

    def _on_lift(self):
        self.handset_up = True
        analytics.on_session_start()
        active = self._active_button()
        if active >= 0:
            logbus.log("Handset lifted — playing button %d" % (active + 1))
            self.player.play_button(active, with_delay=True)
        else:
            logbus.log("Handset lifted — no button selected, waiting")

    def _on_hook_down(self):
        self.handset_up = False
        logbus.log("Handset down")
        self.player.stop_fade()  # records play_end before clearing active_button
        analytics.on_session_end()
        now = time.monotonic()
        self._hangup_times.append(now)
        if (len(self._hangup_times) == _SHUTDOWN_COUNT and
                now - self._hangup_times[0] <= _SHUTDOWN_WINDOW):
            self._trigger_shutdown()

    def set_leds(self, leds):
        self._leds = leds

    def _trigger_shutdown(self):
        logbus.log("Shutdown sequence — powering off in 3s")
        if self._leds:
            self._leds.shutdown_blink()
        import threading
        def _do():
            time.sleep(3)
            subprocess.run(["sudo", "/usr/sbin/shutdown", "-h", "now"])
        threading.Thread(target=_do, daemon=False, name="shutdown").start()

    def _on_reset(self):
        # The reset switch physically unlatches all toggle buttons, so their
        # when_released handlers fire and stop audio. Call stop_fade here too
        # as a safety net in case the release events arrive late or out of order.
        logbus.log("Reset switch — stopping audio")
        self.player.stop_fade()

    def raw_states(self):
        """Return current input state for the web UI GPIO monitor."""
        try:
            reset = self._reset.is_pressed if self._reset else False
        except Exception:
            reset = False
        return {
            "buttons": list(self._btn_on),
            "hook": self.handset_up,
            "reset": reset,
        }
