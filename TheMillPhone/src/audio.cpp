#include "audio.h"
#include "audio_test.h"
#include "config.h"
#include "storage.h"
#include "webserver.h"
#include <driver/i2s.h>
#include <AudioFileSource.h>
#include <AudioFileSourceSD.h>
#include <AudioFileSourceBuffer.h>
#include <AudioGeneratorWAV.h>
#include <AudioOutputI2S.h>
#include <SD.h>

// ─── Soft-limiting I2S output ─────────────────────────────────────────────────
// Wraps AudioOutputI2S to apply a soft-knee limiter above ~73% full scale.
// 32 DMA buffers × 512 samples = ~744ms headroom at 22kHz.
class AudioOutputLimited : public AudioOutputI2S {
public:
  AudioOutputLimited() : AudioOutputI2S(0, 0, 32, 0) {}

  bool begin() override {
    bool r = AudioOutputI2S::begin();
    if (r) i2s_zero_dma_buffer((i2s_port_t)0);
    return r;
  }

  bool ConsumeSample(int16_t sample[2]) override {
    int16_t lim[2] = { knee(sample[0]), knee(sample[1]) };
    return AudioOutputI2S::ConsumeSample(lim);
  }

private:
  static int16_t knee(int16_t s) {
    int32_t x = s;
    const int32_t K = 24000;
    if (x >  K) x =  K + ((x - K) >> 2);
    if (x < -K) x = -K + ((x + K) >> 2);
    return (int16_t)(x > 32767 ? 32767 : x < -32767 ? -32767 : x);
  }
};

static AudioOutputI2S*    out   = nullptr;
static AudioGeneratorWAV* wav   = nullptr;
static AudioFileSource*   src   = nullptr;   // AudioFileSourceBuffer wrapping sdSrc
static AudioFileSourceSD* sdSrc = nullptr;   // raw SD source — deleted separately
static FadeState          fadeState    = IDLE;
static float              currentGain  = 0.0f;
static int                pendingButton  = -1;
static int                delayedButton  = -1;
static unsigned long      delayedStartMs = 0;
static int                activeButton   = -1;
static int                selectedButton = 0;
static unsigned long      lastFadeMs     = 0;

enum TestCmd { TEST_NONE = 0, TEST_TONE, TEST_NOISE, TEST_STOP, TEST_FILE };
static volatile TestCmd  testCmd      = TEST_NONE;
static volatile int      testFreq     = 1000;
static volatile bool     pendingSeek  = false;
static volatile uint32_t seekPos      = 0;
static char              testFilePath[128] = "";
static uint32_t          audioByteRate    = 44100;

static void startGenerator(AudioFileSourceGenerator::Mode mode, int freq = 1000);

int  getActiveButton()   { return activeButton; }
int  getSelectedButton() { return selectedButton; }
bool isAudioActive()     { return fadeState != IDLE || delayedButton >= 0; }

static float effectiveGain() {
  float perBtn = (activeButton >= 0) ? buttonGain[activeButton] : 1.0f;
  return currentGain * settings.masterGain * perBtn;
}

void audioSetup() {
  out = new AudioOutputLimited();
  out->SetPinout(PIN_I2S_BCLK, PIN_I2S_WS, PIN_I2S_DOUT);
  out->SetGain(0.0f);
  // DMA buffer zeroing happens in AudioOutputLimited::begin(), which is called
  // by wav->begin() once the I2S driver is actually installed.
}

static void stopAudioInternal() {
  if (wav)   { wav->stop(); delete wav;  wav   = nullptr; }
  if (src)   { delete src;  src   = nullptr; }
  if (sdSrc) { delete sdSrc; sdSrc = nullptr; }
  fadeState    = IDLE;
  currentGain  = 0.0f;
  activeButton = -1;
  if (out) out->SetGain(0.0f);
}

// Open SD file, peek WAV header for logging, seek back to 0.
static AudioFileSourceSD* openSdSource(const char* path,
                                       uint16_t* outCh   = nullptr,
                                       uint32_t* outSr   = nullptr,
                                       uint16_t* outBits = nullptr) {
  auto* s = new AudioFileSourceSD(path);
  uint8_t hdr[44];
  if (s->read(hdr, 44) == 44 &&
      memcmp(hdr,     "RIFF", 4) == 0 &&
      memcmp(hdr + 8, "WAVE", 4) == 0) {
    uint16_t ch   = hdr[22] | (hdr[23] << 8);
    uint32_t sr   = hdr[24] | (hdr[25]<<8) | (hdr[26]<<16) | (hdr[27]<<24);
    uint16_t bits = hdr[34] | (hdr[35] << 8);
    uint32_t br   = sr * ch * (bits / 8);
    audioByteRate = br > 0 ? br : 44100;
    if (outCh)   *outCh   = ch;
    if (outSr)   *outSr   = sr;
    if (outBits) *outBits = bits;
  }
  s->seek(0, SEEK_SET);
  return s;
}

static void startTrackNow(int idx) {
  if (idx < 0 || idx >= NUM_BUTTONS || buttonFiles[idx].isEmpty()) return;

  stopAudioInternal();
  String path = String(AUDIO_PATH) + "/" + buttonFiles[idx];

  uint16_t ch = 0, bits = 0; uint32_t sr = 0;
  sdSrc = openSdSource(path.c_str(), &ch, &sr, &bits);
  src   = new AudioFileSourceBuffer(sdSrc, 16 * 1024);
  if (ch) LOG("Track btn%d: %uHz %uch %ubit — %s\n", idx+1, sr, ch, bits, path.c_str());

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
  selectTrack(idx);
  delayedButton = -1;
  if (fadeState == IDLE) {
    scheduleTrack(idx);
  } else {
    pendingButton = idx;
    if (fadeState == PLAYING || fadeState == FADE_IN) {
      fadeState  = FADE_OUT;
      lastFadeMs = millis();
    }
  }
}

void stopAndFadeOut() {
  delayedButton = -1;
  pendingButton = -1;
  if (fadeState == PLAYING || fadeState == FADE_IN) {
    fadeState  = FADE_OUT;
    lastFadeMs = millis();
  }
}

void updateFade() {
  if (pendingSeek) {
    pendingSeek = false;
    if (src && fadeState != IDLE) src->seek((int32_t)seekPos, SEEK_SET);
  }

  if (testCmd != TEST_NONE) {
    TestCmd cmd = testCmd;
    testCmd = TEST_NONE;
    if (cmd == TEST_TONE)       startGenerator(AudioFileSourceGenerator::TONE, testFreq);
    else if (cmd == TEST_NOISE) startGenerator(AudioFileSourceGenerator::WHITE_NOISE);
    else if (cmd == TEST_FILE) {
      stopAudioInternal();
      sdSrc = new AudioFileSourceSD(testFilePath);
      uint32_t sz = sdSrc->getSize();
      LOG("TEST_FILE: '%s'  size=%u\n", testFilePath, sz);
      if (sz == 0) {
        LOG("ERROR: file not found or empty: %s\n", testFilePath);
        delete sdSrc; sdSrc = nullptr;
      } else {
        uint8_t hdr[32];
        if (sdSrc->read(hdr, 32) == 32) {
          uint32_t br = hdr[28]|((uint32_t)hdr[29]<<8)|((uint32_t)hdr[30]<<16)|((uint32_t)hdr[31]<<24);
          audioByteRate = br > 0 ? br : 44100;
        }
        sdSrc->seek(0, SEEK_SET);
        src = new AudioFileSourceBuffer(sdSrc, 16 * 1024);
        wav = new AudioGeneratorWAV();
        currentGain = 0.0f; out->SetGain(0.0f);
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

  if (delayedButton >= 0 && fadeState == IDLE) {
    if (millis() - delayedStartMs >= (unsigned long)settings.startDelayMs) {
      int b = delayedButton; delayedButton = -1;
      startTrackNow(b);
    }
    return;
  }

  if (fadeState == IDLE) return;

  bool trackEnded = (wav && !wav->loop());

  bool timeToStep = (millis() - lastFadeMs >= (unsigned long)FADE_STEP_MS);
  if (timeToStep) lastFadeMs = millis();

  if (trackEnded) {
    if (pendingButton < 0 && activeButton >= 0 && buttonLoop[activeButton]) {
      int loopBtn = activeButton;
      stopAudioInternal();
      String path = String(AUDIO_PATH) + "/" + buttonFiles[loopBtn];
      sdSrc = new AudioFileSourceSD(path.c_str());
      src   = new AudioFileSourceBuffer(sdSrc, 16 * 1024);
      wav   = new AudioGeneratorWAV();
      if (wav->begin(src, out)) {
        activeButton = loopBtn;
        currentGain  = 1.0f;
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
  audioByteRate = 22050 * 2;
  src = new AudioFileSourceGenerator(mode, freq);
  wav = new AudioGeneratorWAV();
  // Start at full gain immediately — fading in from 0 triggers the MAX98357A
  // auto-mute and causes a "be be beeeeep" stuttered start.
  currentGain = 1.0f;
  out->SetGain(effectiveGain());
  if (wav->begin(src, out)) {
    fadeState    = PLAYING;
    activeButton = -1;
    LOG("Test: %s %dHz\n",
        mode == AudioFileSourceGenerator::TONE ? "tone" : "noise", freq);
  } else {
    stopAudioInternal();
  }
}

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
  if (out && (fadeState == PLAYING || fadeState == FADE_IN))
    out->SetGain(effectiveGain());
  LOG("Gain → %.2f\n", g);
}

// ─── Audio task ───────────────────────────────────────────────────────────────

static void audioTaskFunc(void*) {
  for (;;) {
    updateFade();
    vTaskDelay(1);
  }
}

void startAudioTask() {
  xTaskCreatePinnedToCore(audioTaskFunc, "audio", 8192, nullptr, 10, nullptr, 1);
}

// ─── Command handler ──────────────────────────────────────────────────────────

void processCmd(const String& raw) {
  String cmd = raw; cmd.trim();
  String lc  = cmd; lc.toLowerCase();

  if (lc == "help" || lc == "?") {
    LOG("── Playback ──────────────────────────────\n"
        "  ls                  list audio files\n"
        "  play <file>         play file from /audio/\n"
        "  stop                stop playback\n"
        "  status              progress + state\n"
        "  seek <sec>          seek to time in current file\n"
        "── Levels ────────────────────────────────\n"
        "  gain <0-4>          master gain (default 1.0)\n"
        "  fadein <ms>         fade-in duration\n"
        "  fadeout <ms>        fade-out duration\n"
        "  startdelay <ms>     delay before playback starts\n"
        "── Buttons ───────────────────────────────\n"
        "  buttons             show button assignments\n"
        "  btn <n> <file>      assign file to button n (1-6)\n"
        "  loop <n> [on|off]   get/set loop for button n\n"
        "── Test signals ──────────────────────────\n"
        "  tone [Hz]           test tone (default 1kHz)\n"
        "  noise               white noise\n"
        "── Info ──────────────────────────────────\n"
        "  info <file>         detailed WAV file info\n"
        "  config              show all current settings\n"
        "──────────────────────────────────────────\n");
    return;
  }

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
        if (e.read(hdr, 44) == 44 && memcmp(hdr, "RIFF", 4) == 0) {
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
    LOG("─────────────────────────────────────────\n");
    return;
  }

  if (lc.startsWith("play ")) {
    String name = cmd.substring(5); name.trim();
    if (name.isEmpty()) { LOG("Usage: play <filename>\n"); return; }
    LOG("Playing: %s\n", name.c_str());
    playTestFile(name.c_str());
    return;
  }

  if (lc == "stop" || lc == "st") {
    stopTest();
    LOG("Stopped\n");
    return;
  }

  if (lc == "status") {
    AudioProgress p = audioGetProgress();
    if (p.playing && p.byteRate > 0) {
      float pos = (float)(p.pos > 44 ? p.pos - 44 : 0) / p.byteRate;
      float dur = (float)(p.size > 44 ? p.size - 44 : 0) / p.byteRate;
      uint32_t ps = (uint32_t)pos, ds = (uint32_t)dur;
      LOG("Playing: %u:%02u / %u:%02u  (%.0f%%)  byteRate=%u\n",
          ps/60, ps%60, ds/60, ds%60,
          dur > 0 ? 100.0f * pos / dur : 0.0f, p.byteRate);
    } else {
      LOG("Idle\n");
    }
    return;
  }

  if (lc.startsWith("seek ")) {
    float sec = cmd.substring(5).toFloat();
    AudioProgress p = audioGetProgress();
    if (!p.playing || p.byteRate == 0) { LOG("Not playing\n"); return; }
    uint32_t bytePos = 44 + (uint32_t)(sec * p.byteRate);
    if (bytePos > p.size) bytePos = p.size;
    audioSeek(bytePos);
    LOG("Seek → %u:%02u\n", (uint32_t)sec/60, (uint32_t)sec%60);
    return;
  }

  if (lc.startsWith("gain ") || lc.startsWith("g ")) {
    float g = cmd.substring(cmd.indexOf(' ') + 1).toFloat();
    setTargetGain(g);
    return;
  }

  if (lc.startsWith("fadein ")) {
    settings.fadeInMs = cmd.substring(7).toFloat();
    LOG("Fade-in → %.0fms\n", settings.fadeInMs);
    return;
  }

  if (lc.startsWith("fadeout ")) {
    settings.fadeOutMs = cmd.substring(8).toFloat();
    LOG("Fade-out → %.0fms\n", settings.fadeOutMs);
    return;
  }

  if (lc.startsWith("startdelay ")) {
    settings.startDelayMs = cmd.substring(11).toInt();
    LOG("Start delay → %dms\n", settings.startDelayMs);
    return;
  }

  if (lc == "buttons" || lc == "btn") {
    LOG("── Button assignments ────────────────────\n");
    for (int i = 0; i < NUM_BUTTONS; i++) {
      LOG("  btn %d: %-40s  gain=%.2f  loop=%s\n",
          i + 1,
          buttonFiles[i].isEmpty() ? "(unassigned)" : buttonFiles[i].c_str(),
          buttonGain[i], buttonLoop[i] ? "on" : "off");
    }
    LOG("─────────────────────────────────────────\n");
    return;
  }

  if (lc.startsWith("btn ") && cmd.indexOf(' ', 4) > 0) {
    int sp = cmd.indexOf(' ', 4);
    int n  = cmd.substring(4, sp).toInt();
    String f = cmd.substring(sp + 1); f.trim();
    if (n < 1 || n > NUM_BUTTONS) { LOG("Button must be 1-%d\n", NUM_BUTTONS); return; }
    buttonFiles[n - 1] = f;
    LOG("btn %d → %s\n", n, f.c_str());
    return;
  }

  if (lc.startsWith("loop ")) {
    String rest = cmd.substring(5); rest.trim();
    int n = rest.toInt();
    if (n < 1 || n > NUM_BUTTONS) { LOG("Usage: loop <1-%d> [on|off]\n", NUM_BUTTONS); return; }
    int sp2 = rest.indexOf(' ');
    if (sp2 < 0) {
      LOG("btn %d loop: %s\n", n, buttonLoop[n-1] ? "on" : "off");
    } else {
      String v = rest.substring(sp2 + 1); v.trim(); v.toLowerCase();
      buttonLoop[n-1] = (v == "on" || v == "1");
      LOG("btn %d loop → %s\n", n, buttonLoop[n-1] ? "on" : "off");
    }
    return;
  }

  if (lc.startsWith("tone")) {
    int freq = 1000;
    String rest = cmd.substring(4); rest.trim();
    if (rest.length()) freq = rest.toInt();
    if (freq <= 0) freq = 1000;
    playTestTone(freq);
    return;
  }

  if (lc == "noise") {
    playTestNoise();
    return;
  }

  if (lc.startsWith("info ")) {
    String name = cmd.substring(5); name.trim();
    String path = String(AUDIO_PATH) + "/" + name;
    File f = SD.open(path.c_str());
    if (!f) { LOG("Not found: %s\n", path.c_str()); return; }
    uint32_t fsize = f.size();
    uint8_t hdr[44];
    if (f.read(hdr, 44) == 44 && memcmp(hdr, "RIFF", 4) == 0) {
      uint16_t ch   = hdr[22]|(hdr[23]<<8);
      uint32_t sr   = hdr[24]|(hdr[25]<<8)|(hdr[26]<<16)|(hdr[27]<<24);
      uint16_t bits = hdr[34]|(hdr[35]<<8);
      uint32_t br   = hdr[28]|(hdr[29]<<8)|(hdr[30]<<16)|(hdr[31]<<24);
      uint32_t dSz  = hdr[40]|(hdr[41]<<8)|(hdr[42]<<16)|(hdr[43]<<24);
      uint32_t dur  = br > 0 ? dSz / br : 0;
      LOG("── %s\n"
          "  Rate:     %uHz  |  Ch: %u (%s)  |  Bits: %u\n"
          "  Duration: %u:%02u  |  Byte rate: %u/s\n"
          "  Data: %u bytes  |  File: %u bytes\n",
          name.c_str(), sr, ch, ch==1?"mono":"stereo", bits,
          dur/60, dur%60, br, dSz, fsize);
    } else {
      LOG("Not a valid WAV: %s\n", path.c_str());
    }
    f.close();
    return;
  }

  if (lc == "config") {
    LOG("── Settings ──────────────────────────────\n"
        "  gain:       %.2f\n"
        "  fadein:     %.0fms\n"
        "  fadeout:    %.0fms\n"
        "  startdelay: %dms\n"
        "─────────────────────────────────────────\n",
        settings.masterGain, settings.fadeInMs,
        settings.fadeOutMs, settings.startDelayMs);
    return;
  }

  LOG("Unknown: '%s'  (try: help)\n", cmd.c_str());
}
