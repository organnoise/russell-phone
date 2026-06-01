#include "buttons.h"
#include "config.h"
#include "audio.h"
#include <Arduino.h>

static bool          lastButtonState[NUM_BUTTONS];
static unsigned long lastPressMs[NUM_BUTTONS];
static bool          handsetUp       = false;
static unsigned long hookLastChangeMs = 0;

bool isHandsetUp() { return handsetUp; }

void buttonsSetup() {
  for (int i = 0; i < NUM_BUTTONS; i++) {
    pinMode(BUTTON_PINS[i], INPUT_PULLUP);
    lastButtonState[i] = true;
    lastPressMs[i]     = 0;
  }
  pinMode(PIN_HOOK, INPUT_PULLUP);
  // Read initial hook state without triggering playback
  handsetUp = (digitalRead(PIN_HOOK) == HIGH);
}

void handleButtons() {
  unsigned long now = millis();

  // ── Hook switch ────────────────────────────────────────────────────────────
  bool hookNow = (digitalRead(PIN_HOOK) == HIGH);
  if (hookNow != handsetUp && (now - hookLastChangeMs >= HOOK_DEBOUNCE_MS)) {
    hookLastChangeMs = now;
    handsetUp        = hookNow;
    if (hookNow) {
      Serial.println("Handset lifted");
      playSelected();    // start selected track after delay
    } else {
      Serial.println("Handset down");
      stopAndFadeOut();
    }
  }

  // ── Dial buttons ───────────────────────────────────────────────────────────
  for (int i = 0; i < NUM_BUTTONS; i++) {
    bool pressed = (digitalRead(BUTTON_PINS[i]) == LOW);
    if (pressed && !lastButtonState[i] && (now - lastPressMs[i] > 50)) {
      lastPressMs[i] = now;
      Serial.printf("Button %d\n", i + 1);
      if (handsetUp) {
        requestTrack(i);   // play immediately
      } else {
        selectTrack(i);    // pre-select for when handset is lifted
      }
    }
    lastButtonState[i] = pressed;
  }
}
