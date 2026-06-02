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

  // Serial commands for testing: "g2.5" sets gain, "tn" plays tone, "no" plays noise, "st" stops
  if (Serial.available()) {
    String cmd = Serial.readStringUntil('\n');
    cmd.trim();
    if (cmd.startsWith("g")) {
      float g = cmd.substring(1).toFloat();
      setTargetGain(g);
      Serial.printf("gain -> %.2f\n", g);
    } else if (cmd == "tn") {
      playTestTone(1000);
      Serial.println("test tone 1kHz");
    } else if (cmd == "no") {
      playTestNoise();
      Serial.println("test noise");
    } else if (cmd == "st") {
      stopTest();
      Serial.println("stop");
    } else if (cmd.startsWith("pf ")) {
      String name = cmd.substring(3);
      name.trim();
      playTestFile(name.c_str());
      Serial.printf("play file: %s\n", name.c_str());
    }
  }
}
