#include "webserver.h"
#include "config.h"
#include "storage.h"
#include "audio.h"
#include "buttons.h"
#include <ESPAsyncWebServer.h>
#include <AsyncTCP.h>
#include <ArduinoJson.h>
#include <WiFi.h>
#include <SD.h>

static AsyncWebServer server(80);
static File           uploadFile;

void setupWebServer() {
  // ── State: active/selected button, handset ──────────────────────────────
  server.on("/api/state", HTTP_GET, [](AsyncWebServerRequest* req) {
    JsonDocument doc;
    doc["activeButton"]   = getActiveButton();
    doc["selectedButton"] = getSelectedButton();
    doc["handsetUp"]      = isHandsetUp();
    String j; serializeJson(doc, j);
    req->send(200, "application/json", j);
  });

  // ── Full device status ───────────────────────────────────────────────────
  server.on("/api/status", HTTP_GET, [](AsyncWebServerRequest* req) {
    JsonDocument doc;
    doc["ap_ip"]     = WiFi.softAPIP().toString();
    doc["sta_ip"]    = WiFi.localIP().toString();
    doc["sta_ssid"]  = WiFi.SSID();
    doc["connected"] = (WiFi.status() == WL_CONNECTED);
    String j; serializeJson(doc, j);
    req->send(200, "application/json", j);
  });

  // ── Config (buttons + wifi SSIDs — no passwords to browser) ─────────────
  server.on("/api/config", HTTP_GET, [](AsyncWebServerRequest* req) {
    JsonDocument doc;
    JsonArray buttons = doc["buttons"].to<JsonArray>();
    for (int i = 0; i < NUM_BUTTONS; i++) {
      JsonObject b = buttons.add<JsonObject>();
      b["file"] = buttonFiles[i];
      b["gain"] = buttonGain[i];
      b["loop"] = buttonLoop[i];
    }
    JsonArray wifi = doc["wifi"].to<JsonArray>();
    for (auto& n : savedNetworks) {
      JsonObject o = wifi.add<JsonObject>(); o["ssid"] = n.ssid;
    }
    String j; serializeJson(doc, j);
    req->send(200, "application/json", j);
  });

  // ── Button-to-file assignments ───────────────────────────────────────────
  server.on("/api/config/buttons", HTTP_POST,
    [](AsyncWebServerRequest* req) { req->send(200, "application/json", "{\"ok\":true}"); },
    nullptr,
    [](AsyncWebServerRequest* req, uint8_t* data, size_t len, size_t index, size_t total) {
      if (index == 0 && len == total) {
        JsonDocument doc;
        if (deserializeJson(doc, data, len) == DeserializationError::Ok) {
          JsonArray arr = doc.as<JsonArray>();
          for (int i = 0; i < NUM_BUTTONS && i < (int)arr.size(); i++) {
            buttonFiles[i] = arr[i]["file"] | buttonFiles[i];
            buttonGain[i]  = arr[i]["gain"]  | 1.0f;
            buttonLoop[i]  = arr[i]["loop"]  | true;
          }
          saveFullConfig();
        }
      }
    }
  );

  // ── Settings GET ─────────────────────────────────────────────────────────
  server.on("/api/settings", HTTP_GET, [](AsyncWebServerRequest* req) {
    JsonDocument doc;
    doc["masterGain"]  = settings.masterGain;
    doc["startDelay"]  = settings.startDelayMs;
    doc["fadeInMs"]    = settings.fadeInMs;
    doc["fadeOutMs"]   = settings.fadeOutMs;
    String j; serializeJson(doc, j);
    req->send(200, "application/json", j);
  });

  // ── Settings POST ─────────────────────────────────────────────────────────
  server.on("/api/settings", HTTP_POST,
    [](AsyncWebServerRequest* req) { req->send(200, "application/json", "{\"ok\":true}"); },
    nullptr,
    [](AsyncWebServerRequest* req, uint8_t* data, size_t len, size_t index, size_t total) {
      if (index == 0 && len == total) {
        JsonDocument doc;
        if (deserializeJson(doc, data, len) == DeserializationError::Ok) {
          settings.masterGain   = doc["masterGain"]  | settings.masterGain;
          settings.startDelayMs = doc["startDelay"]  | settings.startDelayMs;
          settings.fadeInMs     = doc["fadeInMs"]    | settings.fadeInMs;
          settings.fadeOutMs    = doc["fadeOutMs"]   | settings.fadeOutMs;
          saveFullConfig();
        }
      }
    }
  );

  // ── Audio file list (from /audio/ folder on SD) ──────────────────────────
  server.on("/api/files", HTTP_GET, [](AsyncWebServerRequest* req) {
    JsonDocument doc;
    JsonArray arr = doc.to<JsonArray>();
    File dir = SD.open(AUDIO_PATH);
    if (dir) {
      for (File e = dir.openNextFile(); e; e = dir.openNextFile()) {
        if (!e.isDirectory()) {
          String n = String(e.name());
          if (n.endsWith(".wav") || n.endsWith(".WAV")) {
            JsonObject o = arr.add<JsonObject>();
            o["name"] = n; o["size"] = e.size();
          }
        }
      }
      dir.close();
    }
    String j; serializeJson(doc, j);
    req->send(200, "application/json", j);
  });

  // ── Delete audio file ────────────────────────────────────────────────────
  server.on("/api/files", HTTP_DELETE, [](AsyncWebServerRequest* req) {
    if (!req->hasParam("name")) { req->send(400); return; }
    String path = String(AUDIO_PATH) + "/" + req->getParam("name")->value();
    SD.remove(path.c_str());
    req->send(200, "application/json", "{\"ok\":true}");
  });

  // ── Upload audio file to /audio/ ─────────────────────────────────────────
  server.on("/api/files/upload", HTTP_POST,
    [](AsyncWebServerRequest* req) { req->send(200, "application/json", "{\"ok\":true}"); },
    [](AsyncWebServerRequest* req, String filename, size_t index, uint8_t* data, size_t len, bool final) {
      if (index == 0) {
        String path = String(AUDIO_PATH) + "/" + filename;
        if (SD.exists(path)) SD.remove(path);
        uploadFile = SD.open(path, FILE_WRITE);
      }
      if (uploadFile) uploadFile.write(data, len);
      if (final && uploadFile) {
        uploadFile.close();
        Serial.printf("Uploaded: %s\n", filename.c_str());
      }
    }
  );

  // ── WiFi network management ───────────────────────────────────────────────
  server.on("/api/wifi", HTTP_POST,
    [](AsyncWebServerRequest* req) { req->send(200, "application/json", "{\"ok\":true}"); },
    nullptr,
    [](AsyncWebServerRequest* req, uint8_t* data, size_t len, size_t index, size_t total) {
      if (index != 0 || len != total) return;
      JsonDocument doc;
      if (deserializeJson(doc, data, len) != DeserializationError::Ok) return;
      String action = doc["action"] | "add";
      String ssid   = doc["ssid"]   | "";
      String pass   = doc["password"] | "";
      if (action == "remove") {
        savedNetworks.erase(std::remove_if(savedNetworks.begin(), savedNetworks.end(),
          [&](const SavedNetwork& n){ return n.ssid == ssid; }), savedNetworks.end());
      } else if (ssid.length() > 0) {
        bool exists = false;
        for (auto& n : savedNetworks) if (n.ssid == ssid) exists = true;
        if (!exists) savedNetworks.push_back({ssid, pass});
        // Trigger reconnect attempt from wifi_mgr — startWifiConnect() is declared there;
        // signal via WiFi.begin() directly to avoid circular include
        WiFi.disconnect(false);
        WiFi.begin(ssid.c_str(), pass.c_str());
      }
      saveFullConfig();
    }
  );

  // ── Static files last so API routes take priority ────────────────────────
  server.serveStatic("/", SD, WEB_PATH "/").setDefaultFile("index.html");

  server.begin();
  Serial.println("HTTP on port 80  —  http://" HOSTNAME ".local");
}
