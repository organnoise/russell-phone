"""WS2812 NeoPixel LED controller via SPI MOSI (GPIO10/BCM10/physical pin 19).

Physical layout:
  LED 0          → cancel/reset button indicator
  LEDs 1–5       → playback buttons 0–4

Behaviour:
  No button toggled:
    Cancel LED off.
    Playback LEDs dim amber with sine wave sweeping left→right.
    Wave also runs when handset is up with no button selected.

  Button toggled, handset down:
    Cancel LED solid dim red.
    Selected button LED bright.
    Other playback LEDs static dim (no wave).

  Button toggled, handset up (audio playing / starting):
    Cancel LED pulsing red.
    Selected button LED bright.
    Other playback LEDs static dim.

Colors are user-configurable via web UI and stored in config.
"""
import math
import threading
import time

import act_led
import hwconfig

COL_OFF = (0, 0, 0)

WAVE_PERIOD_S    = 3.0   # seconds for wave peak to travel across all 5 LEDs
PULSE_PERIOD_S   = 1.4   # seconds for cancel LED pulse cycle
POLL_INTERVAL_S  = 0.05  # 50ms → ~20 fps, smooth enough for sine animation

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
        self._px         = None
        self._lock       = threading.Lock()
        self._player     = None
        self._controller = None
        self.available   = False

    def setup(self):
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
            import logbus
            logbus.log("LEDs ready: %d pixels on GPIO%d" % (hwconfig.NUM_LEDS, hwconfig.PIN_LEDS))
        except Exception as e:
            import logbus
            logbus.log("LEDs unavailable: %s" % e)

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
            if self.available and self._player and self._controller:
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
        cx_color   = tuple(self._player.cfg.led_cancel_color)

        selected = next((i for i, on in enumerate(btn_on) if on), -1)
        wave_on  = (selected < 0)

        colours = [COL_OFF] * hwconfig.NUM_LEDS

        # LED 0 — cancel button
        if selected >= 0:
            if handset_up:
                pulse = 0.5 + 0.5 * math.sin(2 * math.pi * t / PULSE_PERIOD_S)
                level = CANCEL_PULSE_MIN + (CANCEL_PULSE_MAX - CANCEL_PULSE_MIN) * pulse
                colours[0] = _scale(cx_color, level)
            else:
                colours[0] = _scale(cx_color, CANCEL_DIM)

        # LEDs 1–5 — playback buttons (button i → LED i+1)
        for i in range(hwconfig.NUM_BUTTONS):
            if i == selected:
                colours[i + 1] = _scale(pb_color, PLAYBACK_BRIGHT)
            elif wave_on:
                phase = (t / WAVE_PERIOD_S - i / hwconfig.NUM_BUTTONS) % 1.0
                level = WAVE_BASE + (WAVE_PEAK - WAVE_BASE) * (0.5 + 0.5 * math.sin(2 * math.pi * phase))
                colours[i + 1] = _scale(pb_color, level)
            else:
                colours[i + 1] = _scale(pb_color, PLAYBACK_DIM)

        with self._lock:
            for i, c in enumerate(colours):
                self._px[i] = c
            self._px.show()

    def _set_one(self, index, colour):
        if not self.available or not (0 <= index < hwconfig.NUM_LEDS):
            return
        with self._lock:
            self._px[index] = colour
            self._px.show()

    def off(self):
        if not self.available:
            return
        with self._lock:
            self._px.fill(COL_OFF)
            self._px.show()

    def test_pixel(self, index=0):
        if not self.available:
            return "LEDs not available — check SPI enabled and library installed"
        def _run():
            for colour in [(180, 0, 0), (0, 180, 0), (0, 0, 180), COL_OFF]:
                self._set_one(index, colour)
                time.sleep(0.3)
        threading.Thread(target=_run, daemon=True).start()
        return "Testing LED %d (red → green → blue)" % index
