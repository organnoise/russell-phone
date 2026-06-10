"""Text command handler — mirrors processCmd() in audio.cpp.

Returns its output as a string so the same command set works from the local
stdin console (over SSH) and from the web console (/api/cmd).
"""
import os

import hwconfig
from player import wav_info

HELP = """\
-- Playback --------------------------------
  ls                  list audio files
  play <file>         play file from audio/
  stop                stop playback
  status              progress + state
-- Levels ----------------------------------
  gain <0-1>          master gain (default 1.0)
  testgain <0-1>      gain for test tone/noise/test playback
  fadein <ms>         fade-in duration
  fadeout <ms>        fade-out duration
  startdelay <ms>     delay before playback starts
-- Buttons ---------------------------------
  buttons             show button assignments
  btn <n> <file>      assign file to button n (1-%d)
  loop <n> [on|off]   get/set loop for button n
-- Test signals ----------------------------
  tone [Hz]           test tone (default 1kHz)
  noise               white noise
-- LEDs ------------------------------------
  led test [n]        flash LED n: red→green→blue (default 0)
  led off             all LEDs off
-- Info ------------------------------------
  info <file>         detailed WAV file info
  config              show all current settings
--------------------------------------------""" % hwconfig.NUM_BUTTONS


def _list_audio():
    out = ["-- audio/ ----------------------------------"]
    try:
        names = sorted(f for f in os.listdir(hwconfig.AUDIO_DIR)
                       if f.lower().endswith(".wav"))
    except FileNotFoundError:
        names = []
    for n in names:
        info = wav_info(os.path.join(hwconfig.AUDIO_DIR, n))
        if info:
            sr, ch, bits, dur, _ = info
            out.append("  %s  [%dHz %dch %dbit %ds]" % (n, sr, ch, bits, int(dur)))
        else:
            out.append("  %s" % n)
    if not names:
        out.append("  (no .wav files)")
    out.append("--------------------------------------------")
    return "\n".join(out)


def run_command(raw, player, cfg, controller=None, leds=None):
    cmd = raw.strip()
    lc = cmd.lower()

    if lc in ("help", "?"):
        return HELP

    if lc in ("ls", "files"):
        return _list_audio()

    if lc.startswith("play "):
        name = cmd[5:].strip()
        if not name:
            return "Usage: play <filename>"
        player.play_file(name)
        return "Playing: %s" % name

    if lc in ("stop", "st"):
        player.stop_fade()
        return "Stopped"

    if lc == "status":
        s = player.status()
        if s["playing"]:
            return ("Playing: %.0f:%02.0f / %.0f:%02.0f  (active=%s selected=%d)" % (
                s["pos_s"] // 60, s["pos_s"] % 60,
                s["len_s"] // 60, s["len_s"] % 60,
                s["active"] + 1 if s["active"] >= 0 else "test",
                s["selected"] + 1))
        return "Idle (selected=%d)" % (player.selected_button + 1)

    if lc.startswith("seek "):
        try:
            sec = float(cmd[5:])
            import pygame
            pygame.mixer.music.set_pos(sec)
            return "Seek -> %d:%02d" % (int(sec) // 60, int(sec) % 60)
        except Exception as e:
            return "Seek failed: %s" % e

    if lc.startswith("gain ") or lc.startswith("g "):
        player.set_master_gain(float(cmd.split()[1]))
        cfg.save()
        return "Gain -> %.2f" % cfg.master_gain

    if lc.startswith("testgain "):
        player.set_test_gain(float(cmd.split()[1]))
        cfg.save()
        return "Test gain -> %.2f" % cfg.test_gain

    if lc.startswith("fadein "):
        cfg.fade_in_ms = float(cmd[7:]); cfg.save()
        return "Fade-in -> %.0fms" % cfg.fade_in_ms

    if lc.startswith("fadeout "):
        cfg.fade_out_ms = float(cmd[8:]); cfg.save()
        return "Fade-out -> %.0fms" % cfg.fade_out_ms

    if lc.startswith("startdelay "):
        cfg.start_delay = int(cmd[11:]); cfg.save()
        return "Start delay -> %dms" % cfg.start_delay

    if lc in ("buttons", "btn"):
        out = ["-- Button assignments ----------------------"]
        for i in range(hwconfig.NUM_BUTTONS):
            out.append("  btn %d: %-30s  gain=%.2f  loop=%s" % (
                i + 1, cfg.button_files[i] or "(unassigned)",
                cfg.button_gain[i], "on" if cfg.button_loop[i] else "off"))
        out.append("--------------------------------------------")
        return "\n".join(out)

    if lc.startswith("btn "):
        parts = cmd.split(None, 2)
        if len(parts) == 3:
            n = int(parts[1])
            if 1 <= n <= hwconfig.NUM_BUTTONS:
                cfg.button_files[n - 1] = parts[2].strip(); cfg.save()
                return "btn %d -> %s" % (n, parts[2].strip())
        return "Usage: btn <n> <file>"

    if lc.startswith("loop "):
        parts = cmd.split()
        if len(parts) >= 2:
            n = int(parts[1])
            if 1 <= n <= hwconfig.NUM_BUTTONS:
                if len(parts) >= 3:
                    cfg.button_loop[n - 1] = parts[2].lower() in ("on", "1"); cfg.save()
                return "btn %d loop: %s" % (n, "on" if cfg.button_loop[n - 1] else "off")
        return "Usage: loop <n> [on|off]"

    if lc.startswith("tone"):
        parts = cmd.split()
        freq = int(parts[1]) if len(parts) > 1 else 1000
        player.play_tone(freq)
        return "Tone %dHz" % freq

    if lc == "noise":
        player.play_noise()
        return "Noise"

    if lc.startswith("info "):
        name = cmd[5:].strip()
        info = wav_info(os.path.join(hwconfig.AUDIO_DIR, name))
        if not info:
            return "Not a valid WAV: %s" % name
        sr, ch, bits, dur, size = info
        return ("-- %s\n  Rate: %dHz | Ch: %d (%s) | Bits: %d\n"
                "  Duration: %d:%02d | File: %d bytes" % (
                name, sr, ch, "mono" if ch == 1 else "stereo", bits,
                int(dur) // 60, int(dur) % 60, size))

    if lc == "config":
        lines = [
            "-- Settings --------------------------------",
            "  gain:       %.2f" % cfg.master_gain,
            "  testgain:   %.2f" % cfg.test_gain,
            "  fadein:     %.0fms" % cfg.fade_in_ms,
            "  fadeout:    %.0fms" % cfg.fade_out_ms,
            "  startdelay: %dms" % cfg.start_delay,
            "  ledbrightness: %.2f" % cfg.led_brightness,
            "-- Buttons ---------------------------------",
        ]
        for i in range(hwconfig.NUM_BUTTONS):
            lines.append("  btn %d: %-30s  gain=%.2f  loop=%s" % (
                i + 1, cfg.button_files[i] or "(unassigned)",
                cfg.button_gain[i], "on" if cfg.button_loop[i] else "off"))
        lines.append("--------------------------------------------")
        return "\n".join(lines)

    if lc.startswith("led"):
        if not leds:
            return "LED controller not available"
        parts = lc.split()
        if len(parts) >= 2 and parts[1] == "off":
            leds.off()
            return "LEDs off"
        n = int(parts[2]) if len(parts) >= 3 and parts[2].isdigit() else 0
        return leds.test_pixel(n)

    return "Unknown: '%s'  (try: help)" % cmd
