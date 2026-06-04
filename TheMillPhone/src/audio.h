#pragma once
#include <Arduino.h>
#include <stdint.h>

void audioSetup();
void requestTrack(int buttonIndex);  // play immediately (handset up)
void selectTrack(int buttonIndex);   // pre-select without playing (handset down)
void playSelected();                  // trigger selected track with start delay
void stopAndFadeOut();
void updateFade();

void playTestTone(int freqHz);
void playTestNoise();
void playTestFile(const char* filename);
void stopTest();
void setTargetGain(float g);
void audioSeek(uint32_t bytePos);

struct AudioProgress { bool playing; uint32_t pos; uint32_t size; uint32_t byteRate; };
AudioProgress audioGetProgress();

int  getActiveButton();
int  getSelectedButton();
bool isAudioActive();

// Unified command handler — callable from serial (loop) and web console (/api/cmd)
void processCmd(const String& cmd);

void startAudioTask();
