"""Audio engine for the Pi build.

Uses pygame's music streamer (SDL_mixer under the hood), which gives us, for
free, the exact feature set the ESP32 firmware implemented by hand:

  - streaming playback of one track at a time   (mixer.music is a single stream)
  - fade-in on start / fade-out on stop         (play(fade_ms=...) / fadeout())
  - seamless looping                            (play(loops=-1))
  - per-track + master volume                   (set_volume)
  - on-the-fly resampling of any sample rate    (mixer resamples to MIXER_FREQ)

Because audio comes out the Pi's onboard (or USB) sound device — a finished,
ground-referenced output — the Class-D / I2S grounding noise that plagued the
breadboard build simply does not exist here.
"""
import os
import threading
import time
import wave

import pygame

import analytics
import hwconfig
import logbus


def wav_info(path):
    """Return (sample_rate, channels, bits, duration_s, size_bytes) or None."""
    try:
        size = os.path.getsize(path)
        with wave.open(path, "rb") as w:
            ch   = w.getnchannels()
            sr   = w.getframerate()
            bits = w.getsampwidth() * 8
            dur  = w.getnframes() / float(sr) if sr else 0
            return sr, ch, bits, dur, size
    except (OSError, wave.Error):
        return None


class AudioPlayer:
    def __init__(self, config):
        self.cfg  = config
        self.lock = threading.RLock()

        self.selected_button = 0      # pre-selected track (chosen while on-hook)
        self.active_button   = -1     # currently playing button, -1 if none/test
        self._delay_timer    = None
        self._current_path   = None
        self._current_len_s  = 0.0
        self._tone_sound     = None   # keeps a generated tone/noise alive
        # Clock-based position tracking — pygame's get_pos() ignores seeks, so we
        # track position ourselves: pos = base + (now - t0) while the stream runs.
        self._play_base_s    = 0.0
        self._play_t0        = 0.0

        # ── Volume ramping ───────────────────────────────────────────────────
        # A background thread eases the *applied* volume toward a target so gain
        # changes glide instead of jumping (jumps click/pop on loud signals).
        self._music_target = 0.0      # where the music-stream volume should be
        self._music_cur    = 0.0      # where it currently is
        self._music_step   = 0.0      # per-tick change for the current glide (fixed duration)
        self._music_stop0  = False    # stop the stream once it reaches 0 (fade-out)
        self._tone_target  = 0.0
        self._tone_cur     = 0.0
        self._tone_step    = 0.0
        self._tone_stop0   = False
        self._tone_channel = None     # the Channel the tone/noise plays on
        self.RAMP_GAIN_TIME = 0.30    # glide time for a volume-slider change (tune to taste)
        self.RAMP_TICK      = 0.01    # ramp update interval

        pygame.mixer.pre_init(hwconfig.MIXER_FREQ, hwconfig.MIXER_SIZE,
                              hwconfig.MIXER_CHANNELS, hwconfig.MIXER_BUFFER)
        pygame.mixer.init()
        print("Mixer: %dHz %dch buffer=%d" %
              (hwconfig.MIXER_FREQ, hwconfig.MIXER_CHANNELS, hwconfig.MIXER_BUFFER))

        self._running = True
        threading.Thread(target=self._ramp_loop, daemon=True, name="vol-ramp").start()

    # ── Internal helpers ─────────────────────────────────────────────────────
    def _effective_volume(self, button_idx):
        per = self.cfg.button_gain[button_idx] if 0 <= button_idx < hwconfig.NUM_BUTTONS else 1.0
        v = self.cfg.master_gain * per
        return max(0.0, min(1.0, v))          # pygame volume is capped at 1.0

    def _compute_music_target(self):
        """Intended music-stream volume from current state:
        a real button track uses master×button gain; a test file uses test gain."""
        if self.active_button >= 0:
            return self._effective_volume(self.active_button)
        return max(0.0, min(1.0, self.cfg.test_gain))   # test-file playback

    def _ramp_music_to(self, target, duration, stop0=False):
        """Glide music volume to target over `duration` seconds. Caller holds lock."""
        self._music_target = max(0.0, min(1.0, target))
        n = max(1, int(round(duration / self.RAMP_TICK)))
        self._music_step  = (self._music_target - self._music_cur) / n
        self._music_stop0 = stop0

    def _ramp_tone_to(self, target, duration, stop0=False):
        self._tone_target = max(0.0, min(1.0, target))
        n = max(1, int(round(duration / self.RAMP_TICK)))
        self._tone_step  = (self._tone_target - self._tone_cur) / n
        self._tone_stop0 = stop0

    @staticmethod
    def _reached(step, cur, target):
        """True once a glide has hit or passed its target."""
        return cur >= target if step > 0 else cur <= target

    def _ramp_loop(self):
        """Apply the per-tick glide for gain changes AND fade-in / fade-out —
        one click-free path for all volume motion, fixed duration per glide."""
        import time
        while self._running:
            with self.lock:
                # ── music stream ──
                if pygame.mixer.music.get_busy():
                    if self._music_step != 0.0 and not self._reached(
                            self._music_step, self._music_cur, self._music_target):
                        self._music_cur += self._music_step
                        if self._reached(self._music_step, self._music_cur, self._music_target):
                            self._music_cur = self._music_target
                            self._music_step = 0.0
                        pygame.mixer.music.set_volume(max(0.0, min(1.0, self._music_cur)))
                    elif self._music_stop0 and self._music_cur <= 1e-3:
                        pygame.mixer.music.stop()
                        self._music_stop0 = False
                # ── tone / noise channel ──
                if self._tone_channel is not None and self._tone_channel.get_busy():
                    if self._tone_step != 0.0 and not self._reached(
                            self._tone_step, self._tone_cur, self._tone_target):
                        self._tone_cur += self._tone_step
                        if self._reached(self._tone_step, self._tone_cur, self._tone_target):
                            self._tone_cur = self._tone_target
                            self._tone_step = 0.0
                        self._tone_channel.set_volume(max(0.0, min(1.0, self._tone_cur)))
                    elif self._tone_stop0 and self._tone_cur <= 1e-3:
                        self._tone_channel.stop()
                        self._tone_channel = None
                        self._tone_stop0 = False
            time.sleep(self.RAMP_TICK)

    def _cancel_delay(self):
        if self._delay_timer is not None:
            self._delay_timer.cancel()
            self._delay_timer = None

    def _start_path(self, path, volume, loop, fade_in_ms):
        """Low-level: load a file and start it. Caller holds the lock."""
        if not os.path.exists(path):
            logbus.log("Audio file missing: %s" % path)
            self._current_path = None
            return False
        info = wav_info(path)
        self._current_len_s = info[3] if info else 0.0
        self._current_path  = path
        self._tone_sound    = None
        pygame.mixer.stop()              # kill any test tone/noise channels first
        v = max(0.0, min(1.0, volume))
        pygame.mixer.music.load(path)
        pygame.mixer.music.set_volume(v)
        pygame.mixer.music.play(loops=-1 if loop else 0,
                                fade_ms=int(fade_in_ms) if fade_in_ms > 0 else 0)
        self._music_cur  = v     # ramp already at target — no Python stepping needed
        self._music_step = 0.0
        self._play_base_s = 0.0                          # reset position clock
        self._play_t0     = time.monotonic()
        return True

    # ── Public control surface (mirrors audio.h) ─────────────────────────────
    def select(self, idx):
        if 0 <= idx < hwconfig.NUM_BUTTONS:
            with self.lock:
                self.selected_button = idx
            logbus.log("Selected track %d" % (idx + 1))

    def play_button(self, idx, with_delay=False):
        """Play a dial button's assigned file (its own gain + loop)."""
        if not (0 <= idx < hwconfig.NUM_BUTTONS):
            return
        with self.lock:
            self._cancel_delay()
            self.selected_button = idx

            def _go():
                with self.lock:
                    fn = self.cfg.button_files[idx]
                    if not fn:
                        return
                    path = os.path.join(hwconfig.AUDIO_DIR, fn)
                    analytics.on_play_end()  # close out previous play if switching tracks mid-session
                    if self._start_path(path, self._effective_volume(idx),
                                        self.cfg.button_loop[idx], self.cfg.fade_in_ms):
                        self.active_button = idx
                        logbus.log("Playing btn%d: %s" % (idx + 1, fn))
                        analytics.on_play_start(
                            fn, idx, self.cfg.master_gain,
                            self.cfg.button_gain[idx] if 0 <= idx < hwconfig.NUM_BUTTONS else 1.0,
                            self._current_len_s
                        )

            if with_delay and self.cfg.start_delay > 0:
                self._delay_timer = threading.Timer(self.cfg.start_delay / 1000.0, _go)
                self._delay_timer.start()
            else:
                _go()

    def play_selected(self):
        """Handset lifted — play the pre-selected track after startDelay."""
        self.play_button(self.selected_button, with_delay=True)

    def play_file(self, name):
        """Test playback of an arbitrary file from the audio folder (web/console)."""
        with self.lock:
            self._cancel_delay()
            path = os.path.join(hwconfig.AUDIO_DIR, name)
            if self._start_path(path, max(0.0, min(1.0, self.cfg.test_gain)),
                                False, self.cfg.fade_in_ms):
                self.active_button = -1
                logbus.log("Test playing: %s" % name)

    def stop_fade(self):
        """Handset down / stop — SDL-native fade out (sample-level, no stepping)."""
        with self.lock:
            self._cancel_delay()
            analytics.on_play_end()
            ft_ms = max(1, int(self.cfg.fade_out_ms))
            if pygame.mixer.music.get_busy():
                pygame.mixer.music.fadeout(ft_ms)
                self._music_step = 0.0
                self._music_stop0 = False
            if self._tone_channel is not None and self._tone_channel.get_busy():
                self._ramp_tone_to(0.0, ft_ms / 1000.0, stop0=True)
            self.active_button = -1
        logbus.log("Stop (fade-out %dms)" % self.cfg.fade_out_ms)

    def stop_now(self):
        with self.lock:
            self._cancel_delay()
            analytics.on_play_end()
            pygame.mixer.music.stop()
            pygame.mixer.stop()                   # stop tone/noise channels too
            self._music_stop0 = False
            self._tone_stop0  = False
            self._tone_sound  = None
            self._tone_channel = None
            self.active_button = -1

    # ── Test tone / noise (best effort; needs numpy) ─────────────────────────
    def play_tone(self, freq=1000):
        self._play_generated("tone", freq)

    def play_noise(self):
        self._play_generated("noise", 0)

    def _play_generated(self, kind, freq):
        try:
            import numpy as np
        except ImportError:
            logbus.log("tone/noise needs numpy (pip install numpy) — skipped")
            return
        sr = hwconfig.MIXER_FREQ
        t  = np.linspace(0, 2.0, int(sr * 2.0), endpoint=False)
        if kind == "tone":
            wave_data = 0.5 * np.sin(2 * np.pi * freq * t)
        else:
            wave_data = 0.3 * np.random.uniform(-1, 1, t.shape)
        samples = (wave_data * 32767).astype(np.int16)
        stereo  = np.column_stack((samples, samples))
        with self.lock:
            self.stop_now()
            v = max(0.0, min(1.0, self.cfg.test_gain))
            self._tone_sound = pygame.sndarray.make_sound(np.ascontiguousarray(stereo))
            self._tone_channel = self._tone_sound.play(loops=-1)
            if self._tone_channel:
                self._tone_channel.set_volume(0.0)     # start silent…
            self._tone_cur = 0.0                       # …ramp fades it in
            self._ramp_tone_to(v, self.cfg.fade_in_ms / 1000.0)
        logbus.log("Test: %s %s" % (kind, freq if kind == "tone" else ""))

    # ── Live setting updates ─────────────────────────────────────────────────
    def set_master_gain(self, g):
        with self.lock:
            self.cfg.master_gain = g
            # Master gain only governs real button-track playback.
            if self.active_button >= 0:
                self._ramp_music_to(self._compute_music_target(), self.RAMP_GAIN_TIME)
        logbus.log("Gain -> %.2f" % g)

    def refresh_volume(self):
        """Re-apply current config volume to an already-playing stream (e.g. after per-button gain change)."""
        with self.lock:
            if pygame.mixer.music.get_busy() and self.active_button >= 0:
                self._ramp_music_to(self._compute_music_target(), self.RAMP_GAIN_TIME)

    def set_test_gain(self, g):
        with self.lock:
            self.cfg.test_gain = g
            self._ramp_tone_to(max(0.0, min(1.0, g)), self.RAMP_GAIN_TIME)   # tone/noise
            if self.active_button < 0:                     # test-file playback
                self._ramp_music_to(self._compute_music_target(), self.RAMP_GAIN_TIME)
        logbus.log("Test gain -> %.2f" % g)

    # ── Position / seek ───────────────────────────────────────────────────────
    def _pos_s_locked(self):
        """Clock-based playback position in seconds (caller holds the lock)."""
        if not pygame.mixer.music.get_busy():
            return 0.0
        pos = self._play_base_s + (time.monotonic() - self._play_t0)
        if self._current_len_s > 0:
            pos = max(0.0, min(self._current_len_s, pos))
        return pos

    def seek_seconds(self, sec):
        with self.lock:
            if not pygame.mixer.music.get_busy():
                return
            sec = max(0.0, sec)
            if self._current_len_s > 0:
                sec = min(sec, self._current_len_s)
            try:
                pygame.mixer.music.set_pos(sec)
            except Exception as e:
                logbus.log("seek failed: %s" % e)
                return
            self._play_base_s = sec          # re-anchor the position clock
            self._play_t0     = time.monotonic()
        logbus.log("Seek -> %d:%02d" % (int(sec) // 60, int(sec) % 60))

    # ── Status ───────────────────────────────────────────────────────────────
    def status(self):
        with self.lock:
            music_busy = pygame.mixer.music.get_busy()
            busy = music_busy or pygame.mixer.get_busy()   # incl. tone/noise
            return {
                "playing": bool(busy),
                "pos_s":   self._pos_s_locked(),
                "len_s":   self._current_len_s,
                "active":  self.active_button,
                "selected": self.selected_button,
                "path":    self._current_path,
            }
