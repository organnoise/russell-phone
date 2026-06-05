# The Mill Phone — Raspberry Pi build

A port of the ESP32 dial-telephone audio installation to a Raspberry Pi
(targeting the **Pi 3 Model A+**, but any Pi with an analog jack or a USB audio
adapter works).

## Why a Pi?

The ESP32 build chased intermittent clicks / dropouts / white-noise bursts for a
long time. Two controlled tests pinned the cause down:

1. Playing a clip **from flash (no SD card)** still glitched → not the SD card.
2. **Pressing the audio cable against your body silenced the noise** → classic
   common-mode EMI / grounding signature.

The real culprit was a **Class-D I2S amplifier (MAX98357A) hand-wired on a
breadboard** with floating grounds — its ~300 kHz switching output radiated into
unshielded cables. That's a hardware problem, not a code problem.

A Pi sidesteps it entirely: audio comes out a **finished, shielded,
ground-referenced sound device** (the onboard 3.5 mm jack or a USB dongle), and
Linux/ALSA handles buffering, so the whole class of underrun-click bugs is gone.

## Hardware wiring (Pi 3 A+)

| Function        | Connection                                                        |
|-----------------|-------------------------------------------------------------------|
| Audio out       | Onboard 3.5 mm jack → telephone handset speaker (**no amp**)       |
| Dial button ×5  | One leg → a BCM pin in `BUTTON_PINS`, other leg → GND              |
| Hook switch     | One leg → `PIN_HOOK`, other leg → GND                              |

Default BCM pins (edit in `hwconfig.py` to match your wiring):

- Buttons: **17, 27, 22, 23, 24**
- Hook switch: **25**

> The ESP32 pin numbers from the old build do **not** apply — those were ESP32
> GPIOs. Use the BCM numbers above (or any free Pi pins).

Buttons use the Pi's internal pull-ups, so no external resistors are needed —
just switch each pin to GND, exactly like the firmware's `INPUT_PULLUP` wiring.

The hook switch reads **closed (LOW) in the cradle** and **open (HIGH) when
lifted**, matching the original.

## Setup

```bash
cd pi
bash install.sh            # installs pygame, gpiozero, flask, numpy; sets audio to jack
python3 main.py            # run it
```

Put your `.wav` files in `pi/audio/`. A sample clip is already there.

### Auto-start on boot

```bash
bash install.sh service    # installs + enables a systemd service
sudo systemctl status millphone
journalctl -u millphone -f # live logs
```

## How it behaves (identical to the firmware)

- Press a dial button while the handset is **down** → pre-selects that track.
- **Lift the handset** → plays the selected track (after `startDelay`), looping.
- Press a dial button while the handset is **up** → plays that track immediately.
- **Hang up** → fades out and stops.

## Web interface

The original web UI is reused as-is (`web/`). Once running, open:

- `http://themillphone.local/`  (or the Pi's IP shown at startup)

You get the same file manager, per-button assignment, gain/fade/start-delay
settings, test playback, and live console. Console commands match the firmware
(`help`, `ls`, `play`, `gain`, `fadein`, `btn`, `loop`, …) and also work over
SSH on stdin.

> The **WiFi** tab is a stub here — on the Pi, manage WiFi with
> `sudo raspi-config` or `nmcli`. Everything else is fully wired.

## Files

| File              | Role                                                       |
|-------------------|------------------------------------------------------------|
| `hwconfig.py`     | GPIO pins, paths, mixer format (mirrors `config.h`)        |
| `config_store.py` | Load/save `config.json` (mirrors `storage.cpp`)            |
| `player.py`       | Audio engine: fade / loop / gain via pygame (`audio.cpp`)  |
| `buttons.py`      | Dial buttons + hook switch via gpiozero (`buttons.cpp`)    |
| `console.py`      | Text command handler (`processCmd`)                        |
| `webapp.py`       | Flask web server + `/api/*` + SSE log (`webserver.cpp`)    |
| `main.py`         | Wires it all together (`main.cpp`)                         |
| `web/`            | The reused browser frontend                                |
| `audio/`          | Your `.wav` files                                          |

## Notes / tradeoffs vs the ESP32

- **Boot time** ~20 s (Linux) vs instant. Fine for a permanent install.
- **Power loss:** to avoid SD-card corruption from someone yanking the plug,
  consider a **read-only root filesystem** (`raspi-config` → Performance →
  Overlay FS). Config writes are atomic (`os.replace`), so the JSON is safe even
  without that, but the OS itself benefits from overlay FS.
- **Master gain > 1.0:** the ESP32 could amplify with a limiter; pygame caps
  output volume at 1.0, so values above 1.0 are clamped. Record sources a touch
  hotter if you need more level, or boost with `amixer`.
- **tone / noise** test generators need `numpy` (installed by `install.sh`).
