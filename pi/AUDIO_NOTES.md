# Mill Phone — Audio Architecture & Troubleshooting Notes

## Signal Chain

```
WAV file (48 kHz mono 16-bit)
  → pygame mixer: mono→stereo upmix + software fade/volume (0.0–1.0)
  → SDL_AUDIODRIVER=pulse → pipewire-pulse socket
  → PipeWire: passthrough at 48 kHz, no resampling
  → bcm2835 Headphones (Pi 3.5mm jack)
```

## Key Settings (pi/hwconfig.py)

| Setting | Value | Why |
|---|---|---|
| MIXER_FREQ | 48000 | Matches PipeWire native rate — avoids double-resampling |
| MIXER_SIZE | -16 | Signed 16-bit |
| MIXER_CHANNELS | 2 | Stereo (mono files upmixed by pygame) |
| MIXER_BUFFER | 4096 | Large buffer (~85ms) to absorb PipeWire scheduling jitter |

## Service Settings (pi/millphone.service)

- `SDL_AUDIODRIVER=pulse` — routes through PipeWire's PulseAudio interface
- `PULSE_SERVER=unix:/run/user/1000/pulse/native` — explicit socket path (UID 1000 = phone user)
- `Nice=-10` — higher OS scheduling priority
- `CPUSchedulingPolicy=rr` + `CPUSchedulingPriority=50` — real-time round-robin scheduling to prevent audio underruns
- `ExecStartPre` — runs `wpctl set-volume @DEFAULT_AUDIO_SINK@ 1.0` at boot to ensure PipeWire output is at 100%

## PipeWire Quantum Config

File: `/home/phone/.config/pipewire/pipewire.conf.d/99-quantum.conf`

```
context.properties = {
    default.clock.quantum     = 4096
    default.clock.min-quantum = 2048
}
```

Increases PipeWire's audio cycle from ~21ms to ~85ms, reducing how often it
requests data from pygame and absorbing scheduling hiccups.

## Why SDL_AUDIODRIVER=alsa Fails

Direct ALSA access (`SDL_AUDIODRIVER=alsa`) fails with `pygame.error: ALSA: Couldn't open audio device: Unknown error 524` on this system. PipeWire (running as a user service for the `phone` user) holds the BCM2835 audio device. Note: `pipewire-alsa` is NOT installed, so the exact mechanism is unclear, but it has been consistent and reproducible. The pulse route is the correct long-term solution for a PipeWire system.

## Installed Audio Packages

```
pipewire, pipewire-bin, pipewire-pulse, pipewire-libcamera
libpipewire-0.3-0t64, libpipewire-0.3-modules
```

`pipewire-alsa` is NOT installed (confirmed June 2026).

## LED Library Note

`adafruit-blinka` pulls in `rpi_ws281x` as a dependency. This library is known
to conflict with BCM2835 audio in PWM/PCM mode on Raspberry Pi. We use SPI mode
(GPIO10) so it should not conflict — but the ALSA failure appeared around the
time this library was installed. The exact causal link was not confirmed.

## Volume Controls

- **Master volume slider** (web UI): controls pygame `set_volume()`, range 0–100%
- **Per-button volume sliders**: multiplied with master gain, capped at 1.0. Useful for balancing relative levels between tracks. Double-click resets to 100%.
- **System volume**: managed by PipeWire, set to 100% at service start via `wpctl`

## Troubleshooting Checklist

**No audio / service crashes:**
```bash
sudo journalctl -u millphone -n 30 --no-pager
```
Look for `pygame.error` — if ALSA error 524, check SDL_AUDIODRIVER=pulse is set in service.

**Clicks and pops:**
1. Check MIXER_BUFFER is 4096 in hwconfig.py
2. Check PipeWire quantum config exists at `~/.config/pipewire/pipewire.conf.d/99-quantum.conf`
3. Check CPUSchedulingPolicy=rr is in the service file
4. Try increasing MIXER_BUFFER to 8192 as next step
5. Try CPUSchedulingPolicy=fifo (stronger but risks system stall if process hangs)

**Volume too low:**
```bash
wpctl set-volume @DEFAULT_AUDIO_SINK@ 1.0
```

**LEDs not working:**
```bash
sudo journalctl -u millphone | grep -i led
python3 -c "import neopixel_spi; print('ok')"   # note: neopixel_spi not adafruit_neopixel_spi
```
Library is in `~/.local/lib/python3.13/site-packages/neopixel_spi.py`
