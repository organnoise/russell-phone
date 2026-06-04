#pragma once
#include <Arduino.h>

// audio-test branch: no web server — LOG goes to Serial only
inline void wsLog(const char*) {}
#define LOG(fmt, ...) Serial.printf(fmt, ##__VA_ARGS__)
