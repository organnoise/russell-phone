#pragma once

void audioSetup();
void requestTrack(int buttonIndex);  // play immediately (handset up)
void selectTrack(int buttonIndex);   // pre-select without playing (handset down)
void playSelected();                  // trigger selected track with start delay
void stopAndFadeOut();
void updateFade();

int  getActiveButton();    // currently playing button index, -1 if none
int  getSelectedButton();  // pre-selected button index
bool isAudioActive();
