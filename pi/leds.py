"""Standard LED controller via GPIO PWM.

Physical layout:
  Cancel LED      → BCM PIN_CANCEL_LED (physical pin 36), red LED
  Button LEDs 0–4 → BCM BUTTON_LED_PINS (physical pins 7/29/31/38/40), orange LEDs

Behaviour:
  No button toggled:
    Cancel LED off.
    Button LEDs dim with sine wave sweeping left→right.

  Button toggled, handset down:
    Cancel LED solid dim.
    Selected button LED bright.
    Other button LEDs static dim.

  Button toggled, handset up (audio playing):
    Cancel LED pulsing.
    Selected button LED bright.
    Other button LEDs static dim.

All state changes lerp smoothly — fast to brighten, slower to dim.
Global brightness is user-configurable via web UI (stored in config as led_brightness).
"""
import math
import threading
import time

import act_led
import hwconfig

WAVE_PERIOD_S    = 3.0
PULSE_PERIOD_S   = 1.4
POLL_INTERVAL_S  = 0.05

PLAYBACK_DIM     = 0.08
PLAYBACK_BRIGHT  = 1.0
WAVE_BASE        = 0.12
WAVE_PEAK        = 0.38
CANCEL_DIM       = 0.20
CANCEL_PULSE_MIN = 0.10
CANCEL_PULSE_MAX = 0.55

# Lerp factors per 50ms frame.
# LERP_UP:   ~190ms to reach 90% — snappy brightening
# LERP_DOWN: ~400ms to reach 90% — smooth dimming / state transitions
LERP_UP   = 0.45
LERP_DOWN = 0.25

GAMMA = 2.2   # perceptual correction — makes low-brightness steps appear uniform


def _lerp(cur, target):
    alpha = LERP_UP if target > cur else LERP_DOWN
    return cur + (target - cur) * alpha


def _gamma(v):
    return pow(max(0.0, min(1.0, v)), GAMMA)


class LedController:
    def __init__(self):
        self._btn_leds      = []
        self._cancel_led    = None
        self._player        = None
        self._controller    = None
        self.available      = False
        self._shutdown_mode = False
        self._cancel_cur    = 0.0
        self._btn_cur       = []

    def setup(self):
        import logbus
        try:
            from gpiozero import PWMLED
            self._btn_leds = [PWMLED(pin) for pin in hwconfig.BUTTON_LED_PINS]
            for led in self._btn_leds:
                led.value = 0
            self._btn_cur = [0.0] * len(self._btn_leds)
            self.available = True
            logbus.log("Button LEDs ready on BCM %s" % list(hwconfig.BUTTON_LED_PINS))
        except Exception as e:
            logbus.log("Button LEDs unavailable: %s" % e)

        try:
            from gpiozero import PWMLED
            self._cancel_led = PWMLED(hwconfig.PIN_CANCEL_LED)
            self._cancel_led.value = 0
            logbus.log("Cancel LED ready on BCM%d" % hwconfig.PIN_CANCEL_LED)
        except Exception as e:
            logbus.log("Cancel LED unavailable on BCM%d: %s" % (hwconfig.PIN_CANCEL_LED, e))

    def set_sources(self, player, controller):
        self._player     = player
        self._controller = controller
        threading.Thread(target=self._poll_loop, daemon=True, name="leds").start()

    def _poll_loop(self):
        act_led.setup()
        while True:
            if self._player and self._controller:
                try:
                    if self._player.active_button >= 0:
                        act_led.playing()
                    else:
                        act_led.idle()
                except Exception:
                    pass
            if (self.available or self._cancel_led) and self._player and self._controller:
                try:
                    self._render()
                except Exception:
                    pass
            time.sleep(POLL_INTERVAL_S)

    def _render(self):
        if self._shutdown_mode:
            return
        t          = time.monotonic()
        btn_on     = self._controller._btn_on
        handset_up = self._controller.handset_up
        brightness = getattr(self._player.cfg, 'led_brightness', 1.0)

        selected = next((i for i, on in enumerate(btn_on) if on), -1)
        wave_on  = (selected < 0)

        # Cancel LED — compute target then lerp current toward it
        if selected >= 0:
            if handset_up:
                pulse    = 0.5 + 0.5 * math.sin(2 * math.pi * t / PULSE_PERIOD_S)
                cancel_t = CANCEL_PULSE_MIN + (CANCEL_PULSE_MAX - CANCEL_PULSE_MIN) * pulse
            else:
                cancel_t = CANCEL_DIM
        else:
            cancel_t = 0.0

        self._cancel_cur = _lerp(self._cancel_cur, cancel_t)
        if self._cancel_led:
            self._cancel_led.value = _gamma(self._cancel_cur * brightness)

        if not self.available:
            return

        # Button LEDs — compute target per LED then lerp current toward it
        n = len(self._btn_leds)
        for i, led in enumerate(self._btn_leds):
            if i == selected:
                btn_t = PLAYBACK_BRIGHT
            elif wave_on:
                phase = (t / WAVE_PERIOD_S - i / n) % 1.0
                btn_t = WAVE_BASE + (WAVE_PEAK - WAVE_BASE) * (0.5 + 0.5 * math.sin(2 * math.pi * phase))
            else:
                btn_t = PLAYBACK_DIM

            self._btn_cur[i] = _lerp(self._btn_cur[i], btn_t)
            led.value = _gamma(self._btn_cur[i] * brightness)

    def shutdown_blink(self):
        self._shutdown_mode = True
        def _run():
            end = time.monotonic() + 3.0
            while time.monotonic() < end:
                for led in self._btn_leds:
                    led.value = 1.0
                if self._cancel_led:
                    self._cancel_led.value = 1.0
                time.sleep(0.1)
                for led in self._btn_leds:
                    led.value = 0
                if self._cancel_led:
                    self._cancel_led.value = 0
                time.sleep(0.1)
        threading.Thread(target=_run, daemon=True, name="shutdown-blink").start()

    def off(self):
        self._cancel_cur = 0.0
        self._btn_cur    = [0.0] * len(self._btn_leds)
        if self._cancel_led:
            self._cancel_led.value = 0
        for led in self._btn_leds:
            led.value = 0

    def test_pixel(self, index=0):
        """index 0 → cancel LED; index 1–5 → button LED 0–4."""
        if index == 0:
            if not self._cancel_led:
                return "Cancel LED not available (BCM%d)" % hwconfig.PIN_CANCEL_LED
            def _run():
                for v in [0.8, 0.3, 0.8, 0.0]:
                    self._cancel_led.value = v
                    time.sleep(0.35)
            threading.Thread(target=_run, daemon=True).start()
            return "Testing cancel LED (BCM%d)" % hwconfig.PIN_CANCEL_LED
        else:
            i = index - 1
            if not self.available or not (0 <= i < len(self._btn_leds)):
                return "LED %d not available" % index
            led = self._btn_leds[i]
            def _run():
                for v in [1.0, 0.4, 1.0, 0.0]:
                    led.value = v
                    time.sleep(0.3)
            threading.Thread(target=_run, daemon=True).start()
            return "Testing button LED %d (BCM%d)" % (index, hwconfig.BUTTON_LED_PINS[i])
