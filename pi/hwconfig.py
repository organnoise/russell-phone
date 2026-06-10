"""Hardware + path configuration for the Pi build of The Mill Phone.

Mirrors the ESP32 firmware's config.h. GPIO numbers are BCM (Broadcom) pin
numbers — the same numbering gpiozero and RPi.GPIO use by default.

Wiring (Raspberry Pi 3 A+):
  - Audio out:   onboard 3.5 mm jack  ->  telephone handset speaker
                 (no I2S amp needed — the Pi has a real ground-referenced output)
  - Dial buttons: each button one leg to its BCM pin, other leg to GND.
                  Internal pull-up enabled; pressed = pin pulled LOW.
  - Hook switch:  one leg to PIN_HOOK, other leg to GND. Internal pull-up.
                  Cradle (on-hook)  = switch closed = LOW.
                  Lifted (off-hook) = switch open   = HIGH.
"""

# ── Dial buttons (5) — BCM pin numbers ───────────────────────────────────────
# Note: the ESP32 pins (12,13,14,32,33) are ESP32 GPIOs and do NOT map to the
# Pi. Pick any free Pi BCM pins below; these are sensible defaults that avoid
# the I2C/SPI/UART pins. Re-wire to whatever is convenient and edit here.
BUTTON_PINS = [17, 27, 22, 23, 24]
NUM_BUTTONS = len(BUTTON_PINS)

# ── Hook switch (cradle) ─────────────────────────────────────────────────────
PIN_HOOK = 25
HOOK_DEBOUNCE_S = 0.20          # was HOOK_DEBOUNCE_MS = 200
BUTTON_DEBOUNCE_S = 0.05        # dial-button debounce

# ── Mechanical reset / clear switch ─────────────────────────────────────────
# Pressing this untoggled all dial buttons physically, so the software should
# treat it as "stop everything" — same effect as putting the handset down.
# Wire one leg to this pin, other leg to GND (same as all other buttons).
PIN_RESET = 26
RESET_DEBOUNCE_S = 0.05

# ── Paths ────────────────────────────────────────────────────────────────────
import os
BASE_DIR    = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
AUDIO_DIR   = os.path.join(BASE_DIR, "audio")
WEB_DIR     = os.path.join(BASE_DIR, "web")

# ── Network ──────────────────────────────────────────────────────────────────
HOSTNAME  = "themillphone"
# Port 80 needs root (or the systemd CAP_NET_BIND_SERVICE). For a manual run as
# a normal user, set MILLPHONE_WEB_PORT=8080 in the environment.
WEB_PORT  = int(os.environ.get("MILLPHONE_WEB_PORT", "80"))

# ── LEDs (standard, GPIO PWM) ────────────────────────────────────────────────
PIN_CANCEL_LED   = 16              # BCM 16, physical pin 36 — red LED, cancel button
BUTTON_LED_PINS  = [4, 5, 6, 20, 21]  # BCM pins, physical pins 7/29/31/38/40 — one per button

# ── Status LED (single WS2812 RGB, SPI MOSI) ─────────────────────────────────
# Wiring: BCM10 (SPI MOSI, physical pin 19) → 470Ω → DIN, 5V → VCC, GND → GND
# Requires SPI enabled: sudo raspi-config → Interface Options → SPI → Enable
# Library: pip3 install adafruit-circuitpython-neopixel-spi adafruit-blinka
PIN_STATUS_LED = 10

# ── Audio ────────────────────────────────────────────────────────────────────
# Mixer output format. The music streamer resamples each file to this on the fly,
# so files of any sample rate (8k / 11k / 22k / 44.1k) play correctly.
MIXER_FREQ     = 44100          # pygame fadeout has edge-case bug when file rate == mixer rate (48k)
MIXER_SIZE     = -16            # signed 16-bit
MIXER_CHANNELS = 2             # stereo output (mono files are upmixed)
MIXER_BUFFER   = 4096          # large buffer for underrun protection; fades use SDL-native methods so buffer size doesn't affect them
