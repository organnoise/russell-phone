#include "wifi_mgr.h"
#include "config.h"
#include "storage.h"
#include <WiFi.h>
#include <ESPmDNS.h>

static int           wifiAttemptIndex = 0;
static unsigned long wifiAttemptStart = 0;
static bool          wifiAttempting   = false;

void startWifiConnect() {
  if (savedNetworks.empty()) return;
  WiFi.disconnect(false);
  wifiAttemptIndex = 0;
  WiFi.begin(savedNetworks[0].ssid.c_str(), savedNetworks[0].pass.c_str());
  wifiAttemptStart = millis();
  wifiAttempting   = true;
  Serial.printf("Connecting to %s...\n", savedNetworks[0].ssid.c_str());
}

void wifiSetup() {
  WiFi.mode(WIFI_AP_STA);
  WiFi.setHostname(HOSTNAME);
  WiFi.softAP(AP_SSID, AP_PASS);
  MDNS.begin(HOSTNAME);
  MDNS.addService("http", "tcp", 80);
  MDNS.addService("dav",  "tcp", WEBDAV_PORT);
  Serial.printf("AP: %s  —  http://%s.local\n", AP_SSID, HOSTNAME);
  if (!savedNetworks.empty()) startWifiConnect();
}

void checkWifi() {
  if (!wifiAttempting) return;
  if (WiFi.status() == WL_CONNECTED) {
    wifiAttempting = false;
    Serial.printf("WiFi: %s — http://%s\n",
      WiFi.SSID().c_str(), WiFi.localIP().toString().c_str());
    return;
  }
  if (millis() - wifiAttemptStart < WIFI_TIMEOUT_MS) return;
  WiFi.disconnect(false);
  wifiAttemptIndex++;
  if (wifiAttemptIndex < (int)savedNetworks.size()) {
    WiFi.begin(savedNetworks[wifiAttemptIndex].ssid.c_str(),
               savedNetworks[wifiAttemptIndex].pass.c_str());
    wifiAttemptStart = millis();
    Serial.printf("Trying %s...\n", savedNetworks[wifiAttemptIndex].ssid.c_str());
  } else {
    wifiAttempting = false;
    Serial.println("No saved networks reachable");
  }
}
