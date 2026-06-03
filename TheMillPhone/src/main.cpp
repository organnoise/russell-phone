#include <Arduino.h>
#include <SPI.h>
#include <SD.h>

#include "config.h"
#include "storage.h"
#include "audio.h"
#include "buttons.h"
#include "wifi_mgr.h"
#include "webserver.h"
#include "webdav.h"

void setup() {
  Serial.begin(115200);

  Serial.printf("SD pins — CS:%d SCK:%d MOSI:%d MISO:%d\n",
    PIN_SD_CS, PIN_SD_SCK, PIN_SD_MOSI, PIN_SD_MISO);
  SPI.begin(PIN_SD_SCK, PIN_SD_MISO, PIN_SD_MOSI, PIN_SD_CS);
  if (!SD.begin(PIN_SD_CS, SPI, 4000000)) {  // 4MHz — safe for most modules
    Serial.println("SD card mount failed — halting");
    while (true) delay(1000);
  }

  // Ensure required folders exist
  if (!SD.exists(AUDIO_PATH)) SD.mkdir(AUDIO_PATH);
  if (!SD.exists(WEB_PATH))   SD.mkdir(WEB_PATH);

  loadConfig();
  audioSetup();
  buttonsSetup();
  wifiSetup();
  setupWebServer();
  startDavTask();

  Serial.println("Ready.");
}

void loop() {
  handleButtons();
  updateFade();
  checkWifi();

  if (Serial.available()) {
    String cmd = Serial.readStringUntil('\n');
    processCmd(cmd);
  }
}
