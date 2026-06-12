---
title: Technical Reference
---

# The Mill Phone — Technical Reference

## Hardware

| Component | Detail |
|-----------|--------|
| Computer | Raspberry Pi 3A+ |
| Audio out | Onboard 3.5mm jack → handset speaker |
| Audio routing | PipeWire via SDL_AUDIODRIVER=pulse |
| LEDs | 6× standard LEDs, GPIO PWM via gpiozero |
| Buttons | 5× latching toggle switches |
| Hook switch | Normally-open, pull-up on PIN_HOOK |

## GPIO Pinout

**Buttons** — one leg to pin, other leg to GND

| Button | BCM | Physical |
|--------|-----|---------|
| Button 1 | 17 | 11 |
| Button 2 | 27 | 13 |
| Button 3 | 22 | 15 |
| Button 4 | 23 | 16 |
| Button 5 | 24 | 18 |

**Hook / Reset**

| | BCM | Physical |
|-|-----|---------|
| Hook switch | 25 | 22 |
| Reset switch | 26 | 37 |

**LEDs** — GPIO → 300Ω resistor → LED anode → cathode → GND

| LED | BCM | Physical |
|-----|-----|---------|
| Cancel (red) | 16 | 36 |
| Button 1 | 4 | 7 |
| Button 2 | 5 | 29 |
| Button 3 | 6 | 31 |
| Button 4 | 20 | 38 |
| Button 5 | 21 | 40 |

**Note:** BCM 12/13 are claimed by the Pi's analog audio PWM — do not use for GPIO.

## Software

### Service

```bash
sudo systemctl start millphone
sudo systemctl stop millphone
sudo systemctl restart millphone
sudo systemctl status millphone
journalctl -u millphone -f          # live log
journalctl -u millphone -n 100      # last 100 lines
```

### SSH

```bash
ssh phone@themillphone.local
# or by IP if mDNS isn't resolving
ssh phone@192.168.x.x
```

### Deploying code changes

```bash
# From your Mac, in the project root:
rsync -av --exclude='__pycache__' --exclude='*.pyc' --exclude='config.json' --exclude='audio/' pi/ phone@themillphone.local:millphone/
# Then on the Pi:
sudo systemctl restart millphone
```

config.json and audio/ are excluded — the Pi owns those.

### File locations on Pi

| Path | Contents |
|------|---------|
| `/home/phone/millphone/` | Application code |
| `/home/phone/millphone/audio/` | WAV files |
| `/home/phone/millphone/config.json` | Settings + button assignments |
| `/etc/systemd/system/millphone.service` | systemd unit |
| `/etc/sudoers.d/millphone` | Passwordless nmcli + shutdown |

## Web UI

Access at `http://themillphone.local` (or IP address).

| Tab | Purpose |
|-----|---------|
| Buttons | Assign audio files to buttons, set per-button volume and loop |
| Files | Upload audio, rename, delete. Converts to 44.1kHz mono 16-bit WAV in browser. |
| Settings | Master volume, fade in/out, LED brightness, test tones |
| WiFi | Add/remove networks, connect, AP mode status |

Browser console (bottom bar) shows live logs from the service.

## Audio

- **Format:** 44.1kHz, mono, 16-bit WAV. The web uploader converts automatically.
- **Avoid 48kHz files** — pygame has an edge case where fadeout clicks when file rate matches mixer rate. The uploader defaults to 44.1kHz.
- **Routing:** SDL → PipeWire pulse socket → BCM2835 headphones (3.5mm jack). ALSA direct access fails because PipeWire holds the device exclusively.
- **PipeWire quantum:** `~/.config/pipewire/pipewire.conf.d/99-quantum.conf` — set to 1024 to reduce underruns.

## LED Behaviour

| State | Cancel LED | Button LEDs |
|-------|-----------|------------|
| Idle, no selection | Off | Sine wave dim sweep |
| Button selected, handset down | Dim solid | Selected bright, others dim |
| Button selected, handset up (playing) | Pulsing | Selected bright, others dim |
| Shutdown sequence | All rapid flash | All rapid flash |

## Shutdown

**Safe shutdown:** hang up the handset **6 times within 5 seconds**. All LEDs flash rapidly for 3 seconds, then the Pi powers off cleanly. Wait for the LEDs to go dark before unplugging.

**Do not just unplug** while the system is running — the SD card can corrupt mid-write.

## WiFi

On boot, the system waits 8 seconds for a known network. If none found, it broadcasts a hotspot:
- **SSID:** MillPhone-Setup  
- **Password:** millphone12  
- Connect to it, then open `http://10.42.0.1` to configure WiFi.

## Config file structure

```json
{
  "settings": {
    "masterGain": 1.0,
    "testGain": 0.5,
    "startDelay": 500,
    "fadeInMs": 80,
    "fadeOutMs": 120,
    "ledBrightness": 1.0
  },
  "buttons": [
    { "file": "track1.wav", "gain": 1.0, "loop": true },
    ...
  ]
}
```

## Known issues / quirks

| Issue | Cause | Fix |
|-------|-------|-----|
| BCM12 unusable as GPIO | Audio PWM hardware claims it at boot | Use BCM16+ instead |
| 48kHz files click on fadeout | pygame edge case when file rate == mixer rate | Re-upload at 44.1kHz |
| `sudo systemctl daemon-reload` only needed when `.service` file changes | | Not needed for Python-only changes |
| WS2812 LEDs are fragile on breadboard | No overvoltage protection, susceptible to shorts | Use standard LEDs with resistors instead |
