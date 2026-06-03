#pragma once
#include <Arduino.h>

void setupWebServer();
void wsLog(const char* msg);

// LOG(fmt, ...) — prints to Serial and streams to the web console via SSE.
// Defined here so any .cpp that includes webserver.h gets it automatically.
#define LOG(fmt, ...) do { \
  char _lb[256]; snprintf(_lb, sizeof(_lb), fmt, ##__VA_ARGS__); \
  Serial.print(_lb); wsLog(_lb); \
} while(0)
