#pragma once

// ── I2S (MAX98357A) ───────────────────────────────────────────────────────────
#define PIN_I2S_BCLK    26
#define PIN_I2S_WS      25
#define PIN_I2S_DOUT    27

// ── SPI / SD card ─────────────────────────────────────────────────────────────
#define PIN_SD_CS       21
#define PIN_SD_SCK      19
#define PIN_SD_MOSI     18
#define PIN_SD_MISO      5

// ── Buttons (5 dial buttons — INPUT_PULLUP, other leg to GND) ─────────────────
#define NUM_BUTTONS      5
static const int BUTTON_PINS[NUM_BUTTONS] = {12, 13, 14, 32, 33};

// ── Hook switch (cradle) ──────────────────────────────────────────────────────
// Wire: one leg to this pin, other leg to GND. INPUT_PULLUP.
// HIGH = handset lifted (off-hook), LOW = handset in cradle (on-hook).
#define PIN_HOOK         4
#define HOOK_DEBOUNCE_MS 200

// ── Network ───────────────────────────────────────────────────────────────────
#define HOSTNAME        "themillphone"
#define AP_SSID         "The Mill Phone"
#define AP_PASS         "telephone"     // set "" for open network
#define AP_IP           "192.168.4.1"   // static IP for the ESP32's own AP network
#define WIFI_TIMEOUT_MS  10000UL
#define WEBDAV_PORT      8080

// ── SD card paths ─────────────────────────────────────────────────────────────
#define CONFIG_PATH     "/config.json"
#define AUDIO_PATH      "/audio"        // WAV files live here
#define WEB_PATH        "/web"          // index.html lives here

// ── Audio timing ─────────────────────────────────────────────────────────────
#define FADE_STEP_MS     8              // gain update interval
