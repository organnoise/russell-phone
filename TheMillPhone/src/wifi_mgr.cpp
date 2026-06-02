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

  // Lock the AP to a fixed IP
  IPAddress ip, gateway, subnet;
  ip.fromString(AP_IP);
  gateway.fromString(AP_IP);
  subnet.fromString("255.255.255.0");
  WiFi.softAPConfig(ip, gateway, subnet);
  WiFi.softAP(AP_SSID, AP_PASS);

  MDNS.begin(HOSTNAME);
  MDNS.addService("http", "tcp", 80);
  MDNS.addService("dav",  "tcp", WEBDAV_PORT);

  Serial.println("\n┌─────────────────────────────────────┐");
  Serial.println(  "│         The Mill Phone              │");
  Serial.println(  "├─────────────────────────────────────┤");
  Serial.printf(   "│  AP Network : %-22s│\n", AP_SSID);
  Serial.printf(   "│  Password   : %-22s│\n", AP_PASS);
  Serial.printf(   "│  IP Address : http://%-15s│\n", AP_IP);
  Serial.printf(   "│  Hostname   : http://%s.local  │\n", HOSTNAME);
  Serial.println(  "└─────────────────────────────────────┘");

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
