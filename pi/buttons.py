"""GPIO dial buttons + hook switch — mirrors buttons.cpp.

Interaction model (identical to the firmware):
  - Press a dial button while the handset is DOWN  -> pre-select that track.
  - Lift the handset                               -> play the selected track
                                                      (after startDelay).
  - Press a dial button while the handset is UP    -> play that track now.
  - Put the handset DOWN                           -> fade out and stop.

gpiozero Button(pull_up=True) reports is_pressed == True when the pin is pulled
LOW (i.e. the switch closes to GND), which matches the firmware's INPUT_PULLUP
+ "other leg to GND" wiring.

Hook switch wiring: closed (LOW) in the cradle, open (HIGH) when lifted. So in
gpiozero terms the hook button is "pressed" when on-hook and "released" when
the handset is lifted.
"""
import hwconfig
import logbus


class HandsetController:
    def __init__(self, player):
        self.player = player
        self.handset_up = False
        self._buttons = []
        self._hook = None

    def is_handset_up(self):
        return self.handset_up

    def setup(self):
        from gpiozero import Button   # imported here so the rest runs off-Pi

        for i, pin in enumerate(hwconfig.BUTTON_PINS):
            b = Button(pin, pull_up=True, bounce_time=hwconfig.BUTTON_DEBOUNCE_S)
            b.when_pressed = self._make_button_handler(i)
            self._buttons.append(b)

        self._hook = Button(hwconfig.PIN_HOOK, pull_up=True,
                            bounce_time=hwconfig.HOOK_DEBOUNCE_S)
        # released == handset lifted, pressed == handset returned to cradle
        self._hook.when_released = self._on_lift
        self._hook.when_pressed  = self._on_hook_down
        # Initial state without triggering playback
        self.handset_up = not self._hook.is_pressed
        logbus.log("Buttons ready on pins %s, hook on pin %d (handset %s)" %
              (hwconfig.BUTTON_PINS, hwconfig.PIN_HOOK,
               "up" if self.handset_up else "down"))

    def _make_button_handler(self, idx):
        def handler():
            logbus.log("Button %d" % (idx + 1))
            if self.handset_up:
                self.player.play_button(idx)      # play immediately
            else:
                self.player.select(idx)           # pre-select for when lifted
        return handler

    def _on_lift(self):
        self.handset_up = True
        logbus.log("Handset lifted")
        self.player.play_selected()

    def _on_hook_down(self):
        self.handset_up = False
        logbus.log("Handset down")
        self.player.stop_fade()
