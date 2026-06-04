#include <Arduino.h>
#include <SPI.h>
#include <SD.h>
#include <WiFi.h>

#include "config.h"
#include "storage.h"
#include "audio.h"
#include "buttons.h"

// WiFi noise test — toggle radio on/off while audio plays to hear the difference
static void wifiCmd(const String& arg) {
  if (arg == "scan") {
    // Lightest RF load: radio on, scanning beacons, no AP or connection
    WiFi.mode(WIFI_STA);
    Serial.println("WiFi radio ON (scan mode, no AP) — listen for noise change");
  } else if (arg == "ap") {
    // Full AP mode — matches production RF load
    WiFi.mode(WIFI_AP);
    WiFi.softAP(AP_SSID, AP_PASS);
    Serial.printf("WiFi AP started: SSID=%s  IP=%s\n",
                  AP_SSID, WiFi.softAPIP().toString().c_str());
    Serial.println("  This matches production RF load — listen for noise change");
  } else if (arg == "off") {
    WiFi.softAPdisconnect(true);
    WiFi.disconnect(true);
    WiFi.mode(WIFI_OFF);
    Serial.println("WiFi radio OFF — noise baseline restored");
  } else if (arg == "status") {
    wifi_mode_t m = WiFi.getMode();
    const char* modes[] = {"OFF", "STA", "AP", "STA+AP"};
    Serial.printf("WiFi mode: %s\n", m < 4 ? modes[m] : "?");
  } else {
    Serial.println("wifi scan  — radio on, beacon scan (lightest RF load)");
    Serial.println("wifi ap    — full AP mode like production");
    Serial.println("wifi off   — radio fully disabled");
    Serial.println("wifi status");
  }
}

void setup() {
  Serial.begin(115200);
  delay(200);

  WiFi.mode(WIFI_OFF); // ensure radio is off at boot

  Serial.printf("SD pins — CS:%d SCK:%d MOSI:%d MISO:%d\n",
    PIN_SD_CS, PIN_SD_SCK, PIN_SD_MOSI, PIN_SD_MISO);
  SPI.begin(PIN_SD_SCK, PIN_SD_MISO, PIN_SD_MOSI, PIN_SD_CS);
  if (!SD.begin(PIN_SD_CS, SPI, 12000000)) {
    Serial.println("SD card mount failed — halting");
    while (true) delay(1000);
  }

  if (!SD.exists(AUDIO_PATH)) SD.mkdir(AUDIO_PATH);

  loadConfig();
  audioSetup();
  buttonsSetup();
  startAudioTask();

  Serial.println("\naudio-test build — WiFi radio OFF at boot.");
  Serial.println("Use 'wifi scan/ap/off' to test radio noise impact.");
  processCmd("help");
}

void loop() {
  handleButtons();
  if (Serial.available()) {
    String cmd = Serial.readStringUntil('\n');
    cmd.trim();
    if (cmd.startsWith("wifi")) {
      String arg = cmd.length() > 5 ? cmd.substring(5) : "";
      arg.trim();
      wifiCmd(arg);
    } else if (cmd.length()) {
      processCmd(cmd);
    }
  }
}
