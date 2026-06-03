#include "audio.h"
#include "audio_test.h"
#include "config.h"
#include "storage.h"
#include "webserver.h"
#include <AudioFileSource.h>
#include <AudioFileSourceSD.h>
#include <AudioGeneratorWAV.h>
#include <AudioOutputI2S.h>
#include <SD.h>

#define LOG(fmt, ...) do { \
  char _lb[256]; snprintf(_lb, sizeof(_lb), fmt, ##__VA_ARGS__); \
  Serial.print(_lb); wsLog(_lb); \
} while(0)

static AudioGeneratorWAV* wav          = nullptr;
static AudioFileSource*   src          = nullptr;
static AudioOutputI2S*    out          = nullptr;
static FadeState          fadeState    = IDLE;
static float              currentGain  = 0.0f;
static int                pendingButton  = -1;
static int                delayedButton  = -1;
static unsigned long      delayedStartMs = 0;
static int                activeButton   = -1;
static int                selectedButton = 0;
static unsigned long      lastFadeMs     = 0;

// Cross-core safe test request — written by webserver (Core 0), read by loop (Core 1)
enum TestCmd { TEST_NONE = 0, TEST_TONE, TEST_NOISE, TEST_STOP, TEST_FILE };
static volatile TestCmd testCmd      = TEST_NONE;
static volatile int     testFreq     = 1000;
static volatile bool    pendingSeek  = false;
static volatile uint32_t seekPos     = 0;
static char             testFilePath[128] = "";
static uint32_t         audioByteRate    = 44100;

static void startGenerator(AudioFileSourceGenerator::Mode mode, int freq = 1000);  // forward decl

int  getActiveButton()   { return activeButton; }
int  getSelectedButton() { return selectedButton; }
bool isAudioActive()     { return fadeState != IDLE || delayedButton >= 0; }

// currentGain is the fade position (0–1). Actual I2S gain = currentGain × master × per-button.
static float effectiveGain() {
  float perBtn = (activeButton >= 0) ? buttonGain[activeButton] : 1.0f;
  return currentGain * settings.masterGain * perBtn;
}

void audioSetup() {
  out = new AudioOutputI2S();
  out->SetPinout(PIN_I2S_BCLK, PIN_I2S_WS, PIN_I2S_DOUT);
  out->SetGain(0.0f);
}

static void stopAudioInternal() {
  if (wav) { wav->stop(); delete wav; wav = nullptr; }
  if (src) { delete src;  src = nullptr; }
  fadeState    = IDLE;
  currentGain  = 0.0f;
  activeButton = -1;
  if (out) out->SetGain(0.0f);
}

static void startTrackNow(int idx) {
  if (idx < 0 || idx >= NUM_BUTTONS || buttonFiles[idx].isEmpty()) return;

  stopAudioInternal();
  String path = String(AUDIO_PATH) + "/" + buttonFiles[idx];
  src = new AudioFileSourceSD(path.c_str());

  // Read WAV header to log specs and capture byte rate for scrubber
  uint8_t hdr[44];
  if (src->read(hdr, 44) == 44 &&
      memcmp(hdr,     "RIFF", 4) == 0 &&
      memcmp(hdr + 8, "WAVE", 4) == 0) {
    uint16_t ch   = hdr[22] | (hdr[23] << 8);
    uint32_t sr   = hdr[24] | (hdr[25]<<8) | (hdr[26]<<16) | (hdr[27]<<24);
    uint16_t bits = hdr[34] | (hdr[35] << 8);
    uint32_t br   = sr * ch * (bits / 8);
    audioByteRate = br > 0 ? br : 44100;
    LOG("Track btn%d: %uHz %uch %ubit — %s\n", idx + 1, sr, ch, bits, path.c_str());
  }
  src->seek(0, SEEK_SET);

  wav = new AudioGeneratorWAV();
  currentGain = 0.0f;
  out->SetGain(0.0f);

  if (wav->begin(src, out)) {
    fadeState    = FADE_IN;
    lastFadeMs   = millis();
    activeButton = idx;
  } else {
    LOG("ERROR: failed to open %s\n", path.c_str());
    stopAudioInternal();
  }
}

static void scheduleTrack(int idx) {
  if (settings.startDelayMs > 0) {
    delayedButton  = idx;
    delayedStartMs = millis();
  } else {
    startTrackNow(idx);
  }
}

void selectTrack(int idx) {
  if (idx >= 0 && idx < NUM_BUTTONS) selectedButton = idx;
}

void playSelected() {
  if (selectedButton >= 0) requestTrack(selectedButton);
}

void requestTrack(int idx) {
  selectTrack(idx);      // also update selection
  delayedButton = -1;    // cancel any pending delayed start

  if (fadeState == IDLE) {
    scheduleTrack(idx);
  } else {
    pendingButton = idx;
    if (fadeState == PLAYING || fadeState == FADE_IN) {
      fadeState  = FADE_OUT;
      lastFadeMs = millis();
    }
    // already fading out: pendingButton update is sufficient
  }
}

void stopAndFadeOut() {
  delayedButton = -1;
  pendingButton = -1;
  if (fadeState == PLAYING || fadeState == FADE_IN) {
    fadeState  = FADE_OUT;
    lastFadeMs = millis();
  } else if (fadeState == IDLE) {
    // nothing to do
  }
}

void updateFade() {
  // Process cross-core test requests (set by webserver on Core 0)
  if (pendingSeek) {
    pendingSeek = false;
    if (src && fadeState != IDLE) src->seek((int32_t)seekPos, SEEK_SET);
  }

  if (testCmd != TEST_NONE) {
    TestCmd cmd = testCmd;
    testCmd = TEST_NONE;
    if      (cmd == TEST_TONE)  startGenerator(AudioFileSourceGenerator::TONE, testFreq);
    else if (cmd == TEST_NOISE) startGenerator(AudioFileSourceGenerator::WHITE_NOISE);
    else if (cmd == TEST_FILE)  {
      stopAudioInternal();
      src = new AudioFileSourceSD(testFilePath);
      uint32_t sz = src->getSize();
      LOG("TEST_FILE: '%s'  size=%u\n", testFilePath, sz);
      if (sz == 0) {
        LOG("ERROR: file not found or empty: %s\n", testFilePath);
        delete src; src = nullptr;
      } else {
        wav = new AudioGeneratorWAV();
        currentGain = 0.0f; out->SetGain(0.0f);
        // Read byte rate from WAV header (bytes 28-31) before decoder consumes it
        uint8_t hdr[32];
        if (src->read(hdr, 32) == 32) {
          uint32_t br = hdr[28] | ((uint32_t)hdr[29]<<8) | ((uint32_t)hdr[30]<<16) | ((uint32_t)hdr[31]<<24);
          audioByteRate = (br > 0) ? br : 44100;
        }
        src->seek(0, SEEK_SET);
        if (wav->begin(src, out)) {
          fadeState = FADE_IN; lastFadeMs = millis(); activeButton = -1;
          LOG("Test file playing  byteRate=%u\n", audioByteRate);
        } else {
          LOG("ERROR: WAV decode failed: %s\n", testFilePath);
          stopAudioInternal();
        }
      }
    }
    else stopAndFadeOut();
  }

  // Check start-delay timer (handset-up delay before audio begins)
  if (delayedButton >= 0 && fadeState == IDLE) {
    if (millis() - delayedStartMs >= (unsigned long)settings.startDelayMs) {
      int b = delayedButton;
      delayedButton = -1;
      startTrackNow(b);
    }
    return;
  }

  if (fadeState == IDLE) return;

  // Always pump the audio decoder every loop iteration
  bool trackEnded = (wav && !wav->loop());

  bool timeToStep = (millis() - lastFadeMs >= (unsigned long)FADE_STEP_MS);
  if (timeToStep) lastFadeMs = millis();

  if (trackEnded) {
    // Loop: reopen and restart the same file (pendingButton takes priority)
    if (pendingButton < 0 && activeButton >= 0 && buttonLoop[activeButton]) {
      int loopBtn = activeButton;
      stopAudioInternal();
      String path = String(AUDIO_PATH) + "/" + buttonFiles[loopBtn];
      src = new AudioFileSourceSD(path.c_str());
      wav = new AudioGeneratorWAV();
      if (wav->begin(src, out)) {
        activeButton = loopBtn;
        currentGain  = 1.0f;           // no fade-in on loop restart
        out->SetGain(effectiveGain());
        fadeState = PLAYING;
      } else {
        stopAudioInternal();
      }
      return;
    }
    stopAudioInternal();
    if (pendingButton >= 0) { int n = pendingButton; pendingButton = -1; scheduleTrack(n); }
    return;
  }

  if (!timeToStep) return;

  float step;
  switch (fadeState) {
    case FADE_IN:
      step = (float)FADE_STEP_MS / settings.fadeInMs;
      currentGain = min(currentGain + step, 1.0f);
      out->SetGain(effectiveGain());
      if (currentGain >= 1.0f) fadeState = PLAYING;
      break;

    case FADE_OUT:
      step = (float)FADE_STEP_MS / settings.fadeOutMs;
      currentGain = max(currentGain - step, 0.0f);
      out->SetGain(effectiveGain());
      if (currentGain <= 0.0f) {
        stopAudioInternal();
        if (pendingButton >= 0) { int n = pendingButton; pendingButton = -1; scheduleTrack(n); }
      }
      break;

    default: break;
  }
}

// ─── Test tone / noise ────────────────────────────────────────────────────────

static void startGenerator(AudioFileSourceGenerator::Mode mode, int freq) {
  stopAudioInternal();
  audioByteRate = 22050 * 2;  // generator: 22050 Hz mono 16-bit
  src = new AudioFileSourceGenerator(mode, freq);
  wav = new AudioGeneratorWAV();
  currentGain = 0.0f;
  out->SetGain(0.0f);
  if (wav->begin(src, out)) {
    fadeState    = FADE_IN;
    lastFadeMs   = millis();
    activeButton = -1;
    LOG("Test tone: %s %dHz\n",
      mode == AudioFileSourceGenerator::TONE ? "tone" : "noise", freq);
  } else {
    stopAudioInternal();
  }
}

// Called from webserver (Core 0) — only sets flags, never touches audio objects
void playTestTone(int freqHz)      { testFreq = freqHz; testCmd = TEST_TONE; }
void playTestNoise()                {                    testCmd = TEST_NOISE; }
void stopTest()                     {                    testCmd = TEST_STOP; }
void playTestFile(const char* name) {
  snprintf(testFilePath, sizeof(testFilePath), "%s/%s", AUDIO_PATH, name);
  testCmd = TEST_FILE;
}
void audioSeek(uint32_t pos) { seekPos = pos; pendingSeek = true; }

AudioProgress audioGetProgress() {
  if (fadeState == IDLE || !src) return {false, 0, 0, 0};
  return {true, src->getPos(), src->getSize(), audioByteRate};
}

void setTargetGain(float g) {
  settings.masterGain = g;
  if (out && (fadeState == PLAYING || fadeState == FADE_IN)) {
    out->SetGain(effectiveGain());
    LOG("Gain set to %.2f (effective %.2f)\n", g, effectiveGain());
  }
}

// ─── Unified command handler ──────────────────────────────────────────────────
// Safe to call from Core 1 (serial/loop) or Core 0 (webserver).
// SD access in "ls" is guarded only by FatFs's internal mutex — acceptable for
// a single-user installation but would need a proper lock in production.

void processCmd(const String& raw) {
  String cmd = raw; cmd.trim();
  String lc  = cmd;  lc.toLowerCase();

  // ── help ──────────────────────────────────────────────────────────────────
  if (lc == "help" || lc == "?") {
    LOG("── Commands ─────────────────────────────\n"
        "  ls              list audio files\n"
        "  play <file>     play file from /audio/\n"
        "  stop            stop playback\n"
        "  status          show current state\n"
        "  gain <0-4>      set master gain\n"
        "  tone [Hz]       test tone (default 1kHz)\n"
        "  noise           white noise\n"
        "─────────────────────────────────────────\n");
    return;
  }

  // ── ls ────────────────────────────────────────────────────────────────────
  if (lc == "ls" || lc == "files") {
    LOG("── /audio/ ──────────────────────────────\n");
    File dir = SD.open(AUDIO_PATH);
    int cnt = 0;
    if (dir) {
      for (File e = dir.openNextFile(); e; e = dir.openNextFile()) {
        if (e.isDirectory()) continue;
        String n = String(e.name());
        int sl = n.lastIndexOf('/'); if (sl >= 0) n = n.substring(sl + 1);
        if (!n.endsWith(".wav") && !n.endsWith(".WAV")) continue;
        char info[80] = "";
        uint8_t hdr[44];
        if (e.read(hdr, 44) == 44 && memcmp(hdr,"RIFF",4)==0) {
          uint16_t ch   = hdr[22]|(hdr[23]<<8);
          uint32_t sr   = hdr[24]|(hdr[25]<<8)|(hdr[26]<<16)|(hdr[27]<<24);
          uint16_t bits = hdr[34]|(hdr[35]<<8);
          uint32_t dSz  = hdr[40]|(hdr[41]<<8)|(hdr[42]<<16)|(hdr[43]<<24);
          uint32_t br   = sr * ch * (bits/8);
          uint32_t dur  = br > 0 ? dSz / br : 0;
          snprintf(info, sizeof(info), "  [%uHz %uch %ubit %lus]",
                   sr, ch, bits, (unsigned long)dur);
        }
        LOG("  %s%s\n", n.c_str(), info);
        cnt++;
      }
      dir.close();
    }
    if (!cnt) LOG("  (no .wav files)\n");
    LOG("─────────────────────────────────────────\n"
        "  play <filename>  to play\n");
    return;
  }

  // ── play ──────────────────────────────────────────────────────────────────
  if (lc.startsWith("play ")) {
    String name = cmd.substring(5); name.trim();
    if (name.isEmpty()) { LOG("Usage: play <filename>\n"); return; }
    LOG("Requesting: play %s\n", name.c_str());
    playTestFile(name.c_str());
    return;
  }

  // ── stop ──────────────────────────────────────────────────────────────────
  if (lc == "stop" || lc == "st") {
    stopTest();
    LOG("Stop requested\n");
    return;
  }

  // ── status ────────────────────────────────────────────────────────────────
  if (lc == "status") {
    AudioProgress p = audioGetProgress();
    if (p.playing && p.byteRate > 0) {
      float pos = (float)(p.pos > 44 ? p.pos - 44 : 0) / p.byteRate;
      float dur = (float)(p.size > 44 ? p.size - 44 : 0) / p.byteRate;
      LOG("Playing: %.1f / %.1f sec  byteRate=%u\n", pos, dur, p.byteRate);
    } else {
      LOG("Not playing\n");
    }
    return;
  }

  // ── gain ──────────────────────────────────────────────────────────────────
  if (lc.startsWith("gain ") || lc.startsWith("g ")) {
    int sp = cmd.indexOf(' ');
    float g = cmd.substring(sp + 1).toFloat();
    setTargetGain(g);
    LOG("Gain → %.2f\n", g);
    return;
  }

  // ── tone ──────────────────────────────────────────────────────────────────
  if (lc.startsWith("tone")) {
    int freq = 1000;
    String rest = cmd.substring(4); rest.trim();
    if (rest.length() > 0) freq = rest.toInt();
    if (freq <= 0) freq = 1000;
    playTestTone(freq);
    LOG("Test tone %dHz\n", freq);
    return;
  }

  // ── noise ─────────────────────────────────────────────────────────────────
  if (lc == "noise" || lc == "no") {
    playTestNoise();
    LOG("White noise\n");
    return;
  }

  LOG("Unknown: '%s'  (type 'help')\n", cmd.c_str());
}
