#include "audio.h"
#include "config.h"
#include "storage.h"
#include <AudioFileSourceSD.h>
#include <AudioGeneratorWAV.h>
#include <AudioOutputI2S.h>
#include <SD.h>

static AudioGeneratorWAV* wav          = nullptr;
static AudioFileSourceSD* src          = nullptr;
static AudioOutputI2S*    out          = nullptr;
static FadeState          fadeState    = IDLE;
static float              currentGain  = 0.0f;
static int                pendingButton  = -1;  // queued after fade-out
static int                delayedButton  = -1;  // queued after start delay
static unsigned long      delayedStartMs = 0;
static int                activeButton   = -1;
static int                selectedButton = 0;   // default: button 1 pre-selected
static unsigned long      lastFadeMs     = 0;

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
  wav = new AudioGeneratorWAV();
  currentGain = 0.0f;
  out->SetGain(0.0f);

  if (wav->begin(src, out)) {
    fadeState    = FADE_IN;
    lastFadeMs   = millis();
    activeButton = idx;
    Serial.printf("Playing btn %d: %s\n", idx + 1, path.c_str());
  } else {
    Serial.printf("Failed to open: %s\n", path.c_str());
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
