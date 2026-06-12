---
title: Artist Guide
---

# The Mill Phone — Artist Guide

## What it does

The Mill Phone plays audio recordings when you pick up the handset. Each of the five dial buttons plays a different track. The phone connects to your WiFi and has a simple web interface for managing audio files and settings.

---

## Playing audio

1. **Select a track** — press one of the five dial buttons. The button's LED will glow brightly to show it's selected.
2. **Pick up the handset** — audio starts playing (with a short fade in).
3. **Hang up** — audio fades out and stops.

You can also select a track first and then lift the handset, or lift the handset first and then press a button — both work.

---

## Powering on

Plug in the USB-C power cable. The green LED on the Pi board will flash, and within about 15 seconds the phone is ready to use.

---

## Powering off safely

**Important: do not just unplug the power.** The phone runs a small computer and unplugging mid-operation can corrupt it, like pulling the plug on a laptop.

**To shut down safely:** hang up the handset **six times in a row** within about five seconds. All the LEDs will flash rapidly — that means it heard you. Wait for the LEDs to go completely dark (about 3 seconds), then unplug.

---

## Connecting to the web interface

The phone hosts a simple web page where you can upload audio files, assign them to buttons, and adjust volume and fades.

1. Make sure your phone or laptop is on the same WiFi network as the Mill Phone.
2. Open a browser and go to: **http://themillphone.local**

If that doesn't load, try connecting to the phone's own WiFi hotspot instead (see WiFi section below).

---

## Uploading audio files

1. Open the web interface and tap the **Files** tab.
2. Drag audio files onto the upload area, or tap to browse.
3. The phone converts them automatically — WAV, MP3, AIFF, FLAC and M4A are all supported.
4. Once uploaded, go to the **Buttons** tab to assign a file to a button.

---

## Assigning files to buttons

1. Open the **Buttons** tab.
2. Each button has a dropdown — select the audio file you want it to play.
3. Changes save automatically.

You can also set a per-button volume and whether the track loops.

---

## Volume and fades

In the **Settings** tab:

- **Volume** — master volume for all playback.
- **Fade In / Fade Out** — how long the audio takes to ramp up when the handset is lifted, and fade down when it's hung up.
- **LED Brightness** — how bright the button LEDs glow.

All settings save automatically when you move the sliders.

---

## WiFi

The phone tries to connect to known WiFi networks on startup. If it can't connect within 8 seconds, it creates its own WiFi hotspot so you can still reach the web interface:

- **Hotspot name:** MillPhone-Setup
- **Password:** millphone12
- Once connected to the hotspot, open: **http://10.42.0.1**

From there you can add your WiFi network under the **WiFi** tab, and the phone will connect to it automatically next time.

---

## Troubleshooting

**Audio plays but sounds distorted or too loud**
→ Lower the Volume slider in Settings.

**A button doesn't play anything**
→ Check the Buttons tab — the button may not have a file assigned, or the file may have been deleted.

**The web interface won't load**
→ Make sure you're on the same WiFi as the phone. Try connecting to the MillPhone-Setup hotspot instead.

**The phone seems frozen**
→ Hold the handset to your ear — if you hear nothing and the LEDs aren't responding, it may have crashed. Connect to WiFi, open the web interface, and check the console at the bottom of the page for error messages. If it's completely unresponsive, do the safe shutdown sequence (6 hang-ups) — if that doesn't work, you can unplug as a last resort.

**Nothing happens when I pick up the handset**
→ Make sure a button is selected first (its LED should be glowing). Then lift the handset.

---

## LED guide

| LED | What it means |
|-----|--------------|
| All LEDs off | No button selected — phone is idle |
| Button LED glowing | That button's track is selected |
| Button LED bright | That track is currently playing |
| Cancel LED dim | A track is selected but handset is down |
| Cancel LED pulsing | Audio is playing |
| All LEDs flashing rapidly | Shutting down — wait for them to go dark |
