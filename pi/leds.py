"""Standard LED controller via GPIO PWM.

Physical layout:
  Cancel LED      → BCM PIN_CANCEL_LED (physical pin 36), red LED
  Button LEDs 0–4 → BCM BUTTON_LED_PINS (physical pins 7/29/31/38/40), orange LEDs

Behaviour:
  No button toggled:
    Cancel LED off.
    Button LEDs animate in idle wave (see WAVE_MODE).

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

# ── Wave animation mode ───────────────────────────────────────────────────────
# "sine" — sine generator sets target each frame, lerp follows it
# "lerp" — LEDs lerp between WAVE_BASE and WAVE_PEAK with staggered timing,
#           no sine; creates a soft organic breathing sweep
WAVE_MODE = "sine"

# ── Timing ────────────────────────────────────────────────────────────────────
WAVE_PERIOD_S    = 3.0    # sine mode: seconds for wave to sweep all 5 LEDs
PULSE_PERIOD_S   = 1.4    # cancel LED pulse cycle
POLL_INTERVAL_S  = 0.05   # 50ms → ~20 fps

# ── Brightness levels (0.0–1.0) ───────────────────────────────────────────────
PLAYBACK_DIM     = 0.18   # non-selected button LEDs (raised to avoid quantization zone)
PLAYBACK_BRIGHT  = 1.0
WAVE_BASE        = 0.03   # wave / breathe trough
WAVE_PEAK        = 0.72   # wave / breathe crest
CANCEL_DIM       = 0.20
CANCEL_PULSE_MIN = 0.10
CANCEL_PULSE_MAX = 0.55

# ── Lerp factors (per 50ms frame) ─────────────────────────────────────────────
LERP_UP        = 0.45   # ~190ms to 90% — snappy brightening
LERP_DOWN      = 0.25   # ~400ms to 90% — smooth dimming
WAVE_LERP_UP   = 0.07   # ~1.5s to 90% — slow wave rise  (lerp mode)
WAVE_LERP_DOWN = 0.05   # ~2.1s to 90% — slow wave fall  (lerp mode)

# Status LED colors (RGB tuples for each system state)
STATUS_IDLE_BASE  = (0,   0,  18)   # dim blue trough of idle pulse
STATUS_IDLE_PEAK  = (0,   0,  70)   # blue crest
STATUS_SELECTED   = (80,  30,  0)   # dim amber — button selected, handset down
STATUS_PLAYING    = (220, 80,  0)   # bright amber — audio active
STATUS_LERP       = 0.12            # ~350ms color transition


def _lerp(cur, target):
    alpha = LERP_UP if target > cur else LERP_DOWN
    return cur + (target - cur) * alpha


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
        self._btn_wave_dir  = []   # lerp mode: 1=rising, -1=falling per LED
        self._status_px     = None
        self._status_cur    = [0.0, 0.0, 0.0]
        self.status_available = False

    def setup(self):
        import logbus
        try:
            from gpiozero import PWMLED
            self._btn_leds = [PWMLED(pin) for pin in hwconfig.BUTTON_LED_PINS]
            for led in self._btn_leds:
                led.value = 0
            n = len(self._btn_leds)
            # Stagger starting positions so LEDs don't all breathe in sync
            self._btn_cur      = [WAVE_BASE + (WAVE_PEAK - WAVE_BASE) * (i / n) for i in range(n)]
            self._btn_wave_dir = [1 if i < n / 2 else -1 for i in range(n)]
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

        try:
            import board, busio, neopixel_spi
            spi = busio.SPI(board.SCLK, MOSI=board.MOSI)
            self._status_px = neopixel_spi.NeoPixel_SPI(
                spi, 1, brightness=1.0, auto_write=False,
                pixel_order=neopixel_spi.RGB,
            )
            self._status_px[0] = (220, 80, 0)   # orange = booting
            self._status_px.show()
            self.status_available = True
            logbus.log("Status LED ready on SPI MOSI (BCM%d)" % hwconfig.PIN_STATUS_LED)
        except Exception as e:
            logbus.log("Status LED unavailable: %s" % e)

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
            if self.status_available and self._player and self._controller:
                try:
                    self._render_status()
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

        # ── Cancel LED ────────────────────────────────────────────────────────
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
            self._cancel_led.value = min(1.0, self._cancel_cur * brightness)

        if not self.available:
            return

        # ── Button LEDs ───────────────────────────────────────────────────────
        n = len(self._btn_leds)
        for i, led in enumerate(self._btn_leds):
            if i == selected:
                self._btn_cur[i] = _lerp(self._btn_cur[i], PLAYBACK_BRIGHT)

            elif wave_on and WAVE_MODE == "lerp":
                cur = self._btn_cur[i]
                # Flip direction when close to target
                if self._btn_wave_dir[i] == 1 and cur >= WAVE_PEAK - 0.01:
                    self._btn_wave_dir[i] = -1
                elif self._btn_wave_dir[i] == -1 and cur <= WAVE_BASE + 0.01:
                    self._btn_wave_dir[i] = 1
                wave_t = WAVE_PEAK if self._btn_wave_dir[i] == 1 else WAVE_BASE
                alpha  = WAVE_LERP_UP if wave_t > cur else WAVE_LERP_DOWN
                self._btn_cur[i] = cur + (wave_t - cur) * alpha

            elif wave_on:  # sine mode
                phase = (t / WAVE_PERIOD_S - i / n) % 1.0
                wave_t = WAVE_BASE + (WAVE_PEAK - WAVE_BASE) * (0.5 + 0.5 * math.sin(2 * math.pi * phase))
                self._btn_cur[i] = _lerp(self._btn_cur[i], wave_t)

            else:
                self._btn_cur[i] = _lerp(self._btn_cur[i], PLAYBACK_DIM)

            led.value = min(1.0, self._btn_cur[i] * brightness)

    def _render_status(self):
        if self._shutdown_mode:
            return
        t          = time.monotonic()
        active     = self._player.active_button >= 0
        selected   = any(self._controller._btn_on)

        if active:
            target = list(STATUS_PLAYING)
        elif selected:
            target = list(STATUS_SELECTED)
        else:
            pulse  = 0.5 + 0.5 * math.sin(2 * math.pi * t / 3.0)
            target = [
                STATUS_IDLE_BASE[j] + (STATUS_IDLE_PEAK[j] - STATUS_IDLE_BASE[j]) * pulse
                for j in range(3)
            ]

        self._status_cur = [
            self._status_cur[j] + (target[j] - self._status_cur[j]) * STATUS_LERP
            for j in range(3)
        ]
        self._status_px[0] = tuple(int(c) for c in self._status_cur)
        self._status_px.show()

    def shutdown_blink(self):
        self._shutdown_mode = True
        def _run():
            end = time.monotonic() + 3.0
            while time.monotonic() < end:
                for led in self._btn_leds:
                    led.value = 1.0
                if self._cancel_led:
                    self._cancel_led.value = 1.0
                if self._status_px:
                    self._status_px[0] = (255, 0, 0)
                    self._status_px.show()
                time.sleep(0.1)
                for led in self._btn_leds:
                    led.value = 0
                if self._cancel_led:
                    self._cancel_led.value = 0
                if self._status_px:
                    self._status_px[0] = (0, 0, 0)
                    self._status_px.show()
                time.sleep(0.1)
        threading.Thread(target=_run, daemon=True, name="shutdown-blink").start()

    def off(self):
        self._cancel_cur  = 0.0
        self._btn_cur     = [0.0] * len(self._btn_leds)
        self._status_cur  = [0.0, 0.0, 0.0]
        if self._cancel_led:
            self._cancel_led.value = 0
        for led in self._btn_leds:
            led.value = 0
        if self._status_px:
            self._status_px[0] = (0, 0, 0)
            self._status_px.show()

    def test_pixel(self, index=0):
        """index 0 → cancel LED; index 1–5 → button LED 0–4; index 6 → status LED."""
        if index == 6:
            if not self.status_available:
                return "Status LED not available (BCM%d)" % hwconfig.PIN_STATUS_LED
            def _run():
                for color in [(200, 0, 0), (0, 200, 0), (0, 0, 200), (200, 100, 0), (0, 0, 0)]:
                    self._status_px[0] = color
                    self._status_px.show()
                    time.sleep(0.4)
            threading.Thread(target=_run, daemon=True).start()
            return "Testing status LED (R→G→B→amber)"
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
