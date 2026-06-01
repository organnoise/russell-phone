#pragma once
#include "types.h"
#include "config.h"
#include <Arduino.h>
#include <vector>

// Shared config state — defined in storage.cpp, extern everywhere else
extern Settings                  settings;
extern String                    buttonFiles[NUM_BUTTONS];
extern float                     buttonGain[NUM_BUTTONS];  // per-button multiplier, default 1.0
extern bool                      buttonLoop[NUM_BUTTONS];  // per-button loop, default true
extern std::vector<SavedNetwork> savedNetworks;

void loadConfig();
void saveFullConfig();
