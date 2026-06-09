"""LED controller: WS2812 chain via SPI MOSI for playback buttons,
plus a standard red LED on BCM12 (hardware PWM) for the cancel button.

Physical layout:
  Cancel LED  → BCM 12 (physical pin 32), standard red LED + 470 Ω resistor
  LEDs 0–4    → WS2812 chain on SPI MOSI, playback buttons 0–4

Behaviour:
  No button toggled:
    Cancel LED off.
    Playback LEDs dim amber with sine wave sweeping left→right.

  Button toggled, handset down:
    Cancel LED solid dim red.
    Selected button LED bright.
    Other playback LEDs static dim (no wave).

  Button toggled, handset up (audio playing):
    Cancel LED pulsing red.
    Selected button LED bright.
    Other playback LEDs static dim.

Playback LED color is user-configurable via web UI.
"""
import math
import threading
import time

import act_led
import hwconfig

COL_OFF = (0, 0, 0)

WAVE_PERIOD_S    = 3.0   # seconds for wave peak to travel across all 5 LEDs
PULSE_PERIOD_S   = 1.4   # seconds for cancel LED pulse cycle
POLL_INTERVAL_S  = 0.05  # 50ms → ~20 fps

PLAYBACK_DIM     = 0.10  # non-selected playback LEDs
PLAYBACK_BRIGHT  = 0.75  # selected / active button
WAVE_BASE        = 0.10  # wave trough
WAVE_PEAK        = 0.38  # wave crest
CANCEL_DIM       = 0.22  # cancel LED solid, handset down
CANCEL_PULSE_MIN = 0.12  # cancel LED pulse trough
CANCEL_PULSE_MAX = 0.58  # cancel LED pulse peak


def _scale(color, factor):
    f = max(0.0, min(1.0, factor))
    return tuple(int(c * f) for c in color)


class LedController:
    def __init__(self):
        self._px           = None
        self._cancel_led   = None
        self._lock         = threading.Lock()
        self._player       = None
        self._controller   = None
        self.available     = False

    def setup(self):
        import logbus

        # WS2812 chain (5 playback LEDs via SPI)
        try:
            import board, busio, neopixel_spi
            spi = busio.SPI(board.SCLK, MOSI=board.MOSI)
            self._px = neopixel_spi.NeoPixel_SPI(
                spi, hwconfig.NUM_LEDS,
                brightness=hwconfig.LED_BRIGHTNESS,
                auto_write=False,
                pixel_order=neopixel_spi.RGB,
            )
            self._px.fill(COL_OFF)
            self._px.show()
            self.available = True
            logbus.log("WS2812 LEDs ready: %d pixels on SPI MOSI" % hwconfig.NUM_LEDS)
        except Exception as e:
            logbus.log("WS2812 LEDs unavailable: %s" % e)

        # Cancel LED: standard red LED, PWM brightness control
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
        t          = time.monotonic()
        btn_on     = self._controller._btn_on
        handset_up = self._controller.handset_up
        pb_color   = tuple(self._player.cfg.led_playback_color)

        selected = next((i for i, on in enumerate(btn_on) if on), -1)
        wave_on  = (selected < 0)

        # Cancel LED (standard red, PWM)
        if self._cancel_led:
            if selected >= 0:
                if handset_up:
                    pulse    = 0.5 + 0.5 * math.sin(2 * math.pi * t / PULSE_PERIOD_S)
                    cancel_v = CANCEL_PULSE_MIN + (CANCEL_PULSE_MAX - CANCEL_PULSE_MIN) * pulse
                else:
                    cancel_v = CANCEL_DIM
            else:
                cancel_v = 0.0
            self._cancel_led.value = cancel_v

        if not self.available:
            return

        # WS2812 LEDs 0–4 → playback buttons 0–4
        colours = [COL_OFF] * hwconfig.NUM_LEDS
        for i in range(hwconfig.NUM_BUTTONS):
            if i == selected:
                colours[i] = _scale(pb_color, PLAYBACK_BRIGHT)
            elif wave_on:
                phase    = (t / WAVE_PERIOD_S - i / hwconfig.NUM_BUTTONS) % 1.0
                wave_v   = WAVE_BASE + (WAVE_PEAK - WAVE_BASE) * (0.5 + 0.5 * math.sin(2 * math.pi * phase))
                colours[i] = _scale(pb_color, wave_v)
            else:
                colours[i] = _scale(pb_color, PLAYBACK_DIM)

        with self._lock:
            for i, c in enumerate(colours):
                self._px[i] = c
            self._px.show()

    def _set_one(self, index, colour):
        """Set WS2812 pixel at chain index 0–4."""
        if not self.available or not (0 <= index < hwconfig.NUM_LEDS):
            return
        with self._lock:
            self._px[index] = colour
            self._px.show()

    def off(self):
        if self._cancel_led:
            self._cancel_led.value = 0
        if not self.available:
            return
        with self._lock:
            self._px.fill(COL_OFF)
            self._px.show()

    def test_pixel(self, index=0):
        """Test LED by user-visible number.
        index 0 → cancel LED (red PWM); index 1–5 → WS2812 pixel 0–4."""
        if index == 0:
            if not self._cancel_led:
                return "Cancel LED not available (BCM%d)" % hwconfig.PIN_CANCEL_LED
            def _run():
                for v in [0.8, 0.4, 0.8, 0.0]:
                    self._cancel_led.value = v
                    time.sleep(0.35)
            threading.Thread(target=_run, daemon=True).start()
            return "Testing cancel LED (red PWM, BCM%d)" % hwconfig.PIN_CANCEL_LED
        else:
            px_idx = index - 1
            if not self.available or not (0 <= px_idx < hwconfig.NUM_LEDS):
                return "LED %d not available" % index
            def _run():
                for colour in [(180, 0, 0), (0, 180, 0), (0, 0, 180), COL_OFF]:
                    self._set_one(px_idx, colour)
                    time.sleep(0.3)
            threading.Thread(target=_run, daemon=True).start()
            return "Testing LED %d — WS2812 pixel %d (R→G→B)" % (index, px_idx)
