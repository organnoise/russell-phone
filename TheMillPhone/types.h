#pragma once
#include <Arduino.h>
#include <vector>

enum FadeState { IDLE, FADE_IN, PLAYING, FADE_OUT };

struct Settings {
  float masterGain   = 1.0f;   // 0.0–4.0
  int   startDelayMs = 500;    // ms after handset lift before audio starts
  float fadeInMs     = 80.0f;
  float fadeOutMs    = 120.0f;
};

struct SavedNetwork {
  String ssid;
  String pass;
};
