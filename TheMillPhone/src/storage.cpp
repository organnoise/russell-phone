#include "storage.h"
#include <SD.h>
#include <ArduinoJson.h>

// Global definitions
Settings                  settings;
String                    buttonFiles[NUM_BUTTONS];
float                     buttonGain[NUM_BUTTONS];
bool                      buttonLoop[NUM_BUTTONS];
std::vector<SavedNetwork> savedNetworks;

void loadConfig() {
  settings = Settings{};
  for (int i = 0; i < NUM_BUTTONS; i++) {
    buttonFiles[i] = "track" + String(i + 1) + ".wav";
    buttonGain[i]  = 1.0f;
    buttonLoop[i]  = true;
  }
  savedNetworks.clear();

  File f = SD.open(CONFIG_PATH, "r");
  if (!f) { Serial.println("No config.json — using defaults"); return; }

  JsonDocument doc;
  if (deserializeJson(doc, f) != DeserializationError::Ok) { f.close(); return; }
  f.close();

  if (doc["settings"].is<JsonObject>()) {
    settings.masterGain   = doc["settings"]["masterGain"]  | 1.0f;
    settings.startDelayMs = doc["settings"]["startDelay"]  | 500;
    settings.fadeInMs     = doc["settings"]["fadeInMs"]    | 80.0f;
    settings.fadeOutMs    = doc["settings"]["fadeOutMs"]   | 120.0f;
  }

  // Buttons: accept both legacy plain-string format and current object format
  JsonArray buttons = doc["buttons"];
  for (int i = 0; i < NUM_BUTTONS && i < (int)buttons.size(); i++) {
    if (buttons[i].is<JsonObject>()) {
      buttonFiles[i] = buttons[i]["file"] | buttonFiles[i];
      buttonGain[i]  = buttons[i]["gain"]  | 1.0f;
      buttonLoop[i]  = buttons[i]["loop"]  | true;
    } else {
      buttonFiles[i] = buttons[i].as<String>();  // legacy
    }
  }

  for (JsonObject net : doc["wifi"].as<JsonArray>())
    savedNetworks.push_back({net["ssid"].as<String>(), net["password"].as<String>()});
}

void saveFullConfig() {
  JsonDocument doc;

  JsonObject s = doc["settings"].to<JsonObject>();
  s["masterGain"] = settings.masterGain;
  s["startDelay"] = settings.startDelayMs;
  s["fadeInMs"]   = settings.fadeInMs;
  s["fadeOutMs"]  = settings.fadeOutMs;

  JsonArray buttons = doc["buttons"].to<JsonArray>();
  for (int i = 0; i < NUM_BUTTONS; i++) {
    JsonObject b = buttons.add<JsonObject>();
    b["file"] = buttonFiles[i];
    b["gain"] = buttonGain[i];
    b["loop"] = buttonLoop[i];
  }

  JsonArray wifi = doc["wifi"].to<JsonArray>();
  for (auto& n : savedNetworks) {
    JsonObject o = wifi.add<JsonObject>();
    o["ssid"] = n.ssid; o["password"] = n.pass;
  }

  SD.remove(CONFIG_PATH);
  File f = SD.open(CONFIG_PATH, FILE_WRITE);
  if (f) { serializeJsonPretty(doc, f); f.close(); }
}
