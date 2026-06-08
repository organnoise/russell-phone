"""WS2812 NeoPixel LED strip via SPI MOSI (GPIO10/BCM10/physical pin 19).

Chain wiring:
  Pi 5V  (pin 2 or 4)  →  VCC of every LED
  Pi GND (pin 6/9/…)   →  GND of every LED
  Pi GPIO10 (pin 19)   →  DIN  of LED 0
  LED 0 DOUT           →  DIN  of LED 1  … and so on

Requires SPI enabled and adafruit-circuitpython-neopixel-spi installed.
See comments in main.py for setup instructions.

The LED controller polls player + button state every 100 ms — no coupling
changes needed in player.py or buttons.py.
"""
import threading
import time

import hwconfig

COL_OFF      = (0,   0,   0)
COL_SELECTED = (20,  12,  0)    # dim amber  — button toggled ON, not playing
COL_PLAYING  = (0,   60, 255)   # blue       — actively playing
COL_HOOK     = (0,   25,  0)    # dim green  — handset lifted (hook LED only)


class LedController:
    def __init__(self):
        self._px         = None
        self._lock       = threading.Lock()
        self._player     = None
        self._controller = None
        self.available   = False

    # ── Setup ─────────────────────────────────────────────────────────────────
    def setup(self):
        """Initialise SPI NeoPixel strip. Safe to call on non-Pi or if library missing."""
        try:
            import board, busio, neopixel_spi
            spi = busio.SPI(board.SCLK, MOSI=board.MOSI)
            self._px = neopixel_spi.NeoPixel_SPI(
                spi, hwconfig.NUM_LEDS,
                brightness=hwconfig.LED_BRIGHTNESS,
                auto_write=False,
                pixel_order=neopixel_spi.GRB,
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
        """Register player + controller for state polling and start the update thread."""
        self._player     = player
        self._controller = controller
        threading.Thread(target=self._poll_loop, daemon=True, name="leds").start()

    # ── Internal ──────────────────────────────────────────────────────────────
    def _poll_loop(self):
        while True:
            if self.available and self._player and self._controller:
                try:
                    self._render()
                except Exception:
                    pass
            time.sleep(0.1)

    def _render(self):
        btn_on     = self._controller._btn_on
        active     = self._player.active_button
        handset_up = self._controller.handset_up
        colours    = []
        for i in range(hwconfig.NUM_BUTTONS):
            if i == active:
                colours.append(COL_PLAYING)
            elif i < len(btn_on) and btn_on[i]:
                colours.append(COL_SELECTED)
            else:
                colours.append(COL_OFF)
        # Hook indicator LED (index NUM_BUTTONS, if a 6th LED exists)
        if hwconfig.NUM_LEDS > hwconfig.NUM_BUTTONS:
            colours.append(COL_HOOK if handset_up else COL_OFF)
        with self._lock:
            for i, c in enumerate(colours):
                self._px[i] = c
            self._px.show()

    # ── Low-level helpers ─────────────────────────────────────────────────────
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

    # ── Test ──────────────────────────────────────────────────────────────────
    def test_pixel(self, index=0):
        """Cycle one LED through red → green → blue → off (~1.2 s). Non-blocking via thread."""
        if not self.available:
            return "LEDs not available — check SPI enabled and library installed"
        def _run():
            for colour in [(180, 0, 0), (0, 180, 0), (0, 0, 180), COL_OFF]:
                self._set_one(index, colour)
                time.sleep(0.3)
        threading.Thread(target=_run, daemon=True).start()
        return "Testing LED %d (red → green → blue)" % index
