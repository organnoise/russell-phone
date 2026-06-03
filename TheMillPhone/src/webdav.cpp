#include "webdav.h"
#include "webserver.h"
#include "config.h"
#include <WiFi.h>
#include <SD.h>
#include <Arduino.h>

static WiFiServer davServer(WEBDAV_PORT);

// ── Helpers ───────────────────────────────────────────────────────────────────

// Returns true for macOS metadata files that should be silently swallowed
static bool isMacJunk(const String& path) {
  String name = path;
  int sl = name.lastIndexOf('/');
  if (sl >= 0) name = name.substring(sl + 1);
  return name.startsWith("._") ||
         name == ".DS_Store"   ||
         name == ".Trashes"    ||
         name == ".Spotlight-V100" ||
         name == ".fseventsd";
}

static String urlDecode(const String& s) {
  String out;
  for (int i = 0; i < (int)s.length(); i++) {
    if (s[i] == '%' && i + 2 < (int)s.length()) {
      char h[3] = {s[i+1], s[i+2], 0};
      out += (char)strtol(h, nullptr, 16);
      i += 2;
    } else if (s[i] == '+') {
      out += ' ';
    } else {
      out += s[i];
    }
  }
  return out;
}

static String mimeFor(const String& path) {
  if (path.endsWith(".wav")  || path.endsWith(".WAV"))  return "audio/wav";
  if (path.endsWith(".html") || path.endsWith(".htm"))  return "text/html";
  if (path.endsWith(".js"))                             return "application/javascript";
  if (path.endsWith(".css"))                            return "text/css";
  if (path.endsWith(".json"))                           return "application/json";
  return "application/octet-stream";
}

static String davPropXml(const String& href, bool isDir, size_t size = 0) {
  String x = "<D:response><D:href>" + href + "</D:href>"
             "<D:propstat><D:prop>";
  if (isDir) {
    x += "<D:resourcetype><D:collection/></D:resourcetype>";
  } else {
    x += "<D:resourcetype/>";
    x += "<D:getcontentlength>" + String(size) + "</D:getcontentlength>";
    x += "<D:getcontenttype>" + mimeFor(href) + "</D:getcontenttype>";
  }
  String name = href;
  int sl = name.lastIndexOf('/');
  if (sl >= 0) name = name.substring(sl + 1);
  x += "<D:displayname>" + name + "</D:displayname>";
  x += "</D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>";
  return x;
}

// ── Request handler ───────────────────────────────────────────────────────────

static void handleDavClient(WiFiClient& client) {
  String reqLine = client.readStringUntil('\n'); reqLine.trim();
  int s1 = reqLine.indexOf(' '), s2 = reqLine.lastIndexOf(' ');
  if (s1 < 0 || s2 <= s1) return;

  String method = reqLine.substring(0, s1);
  String path   = urlDecode(reqLine.substring(s1 + 1, s2));
  if (path.isEmpty()) path = "/";
  // Strip trailing slashes — SD.open() rejects them (root "/" is the exception)
  while (path.length() > 1 && path.endsWith("/"))
    path = path.substring(0, path.length() - 1);

  String depth = "0", destination = "";
  size_t contentLen = 0;

  while (client.connected()) {
    String line = client.readStringUntil('\n'); line.trim();
    if (line.isEmpty()) break;
    String ll = line; ll.toLowerCase();
    if      (ll.startsWith("depth:"))          { depth = line.substring(6); depth.trim(); }
    else if (ll.startsWith("destination:"))    {
      destination = line.substring(12); destination.trim();
      int ps = destination.indexOf('/', 7);
      if (ps >= 0) destination = urlDecode(destination.substring(ps));
    }
    else if (ll.startsWith("content-length:")) { contentLen = line.substring(15).toInt(); }
  }

  // Log every request to serial for debugging
  Serial.printf("DAV  %-10s %s\n", method.c_str(), path.c_str());

  // Drain request body for methods whose body we don't use.
  // Skipping this corrupts the TCP stream for the next request.
  auto drainBody = [&]() {
    uint8_t buf[128]; size_t rem = contentLen;
    while (rem > 0 && client.connected()) {
      int n = client.readBytes(buf, min(rem, (size_t)128));
      if (n <= 0) break;
      rem -= n;
    }
  };

  // OPTIONS
  if (method == "OPTIONS") {
    client.print("HTTP/1.1 200 OK\r\n"
                 "DAV: 1, 2\r\n"
                 "Allow: OPTIONS, GET, HEAD, PUT, DELETE, MOVE, MKCOL, PROPFIND, LOCK, UNLOCK\r\n"
                 "Connection: close\r\n"
                 "Content-Length: 0\r\n\r\n");
    return;
  }

  // PROPFIND
  if (method == "PROPFIND") {
    drainBody();  // PROPFIND sends an XML body specifying requested properties
    bool isDir = false, exists = false;
    if (path == "/") { isDir = exists = true; }
    else { File f = SD.open(path); if (f) { isDir = f.isDirectory(); exists = true; f.close(); } }
    if (!exists) { client.print("HTTP/1.1 404 Not Found\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"); return; }

    String href = path;
    if (isDir && !href.endsWith("/")) href += "/";
    String body = "<?xml version=\"1.0\" encoding=\"utf-8\"?>"
                  "<D:multistatus xmlns:D=\"DAV:\">";
    body += davPropXml(href, isDir);

    if (depth == "1" && isDir) {
      File dir = SD.open(path == "/" ? "/" : path);
      if (dir) {
        for (File e = dir.openNextFile(); e; e = dir.openNextFile()) {
          String eName = String(e.name());
          if (isMacJunk(eName)) continue;  // hide macOS metadata from listings
          String eHref = (path.endsWith("/") ? path : path + "/") + eName;
          body += davPropXml(e.isDirectory() ? eHref + "/" : eHref, e.isDirectory(), e.size());
        }
        dir.close();
      }
    }
    body += "</D:multistatus>";
    client.print("HTTP/1.1 207 Multi-Status\r\n"
                 "Content-Type: application/xml; charset=utf-8\r\n"
                 "Connection: close\r\n"
                 "Content-Length: " + String(body.length()) + "\r\n\r\n");
    client.print(body);
    return;
  }

  // GET / HEAD
  if (method == "GET" || method == "HEAD") {
    File f = SD.open(path);
    if (!f || f.isDirectory()) { if (f) f.close(); client.print("HTTP/1.1 404 Not Found\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"); return; }
    client.print("HTTP/1.1 200 OK\r\nContent-Type: " + mimeFor(path) +
                 "\r\nConnection: close\r\nContent-Length: " + String(f.size()) + "\r\n\r\n");
    if (method == "GET") {
      uint8_t buf[512];
      while (f.available()) { int n = f.read(buf, sizeof(buf)); client.write(buf, n); }
    }
    f.close();
    return;
  }

  // PUT
  if (method == "PUT") {
    if (isMacJunk(path)) {
      // Swallow macOS metadata files — drain body, report success, don't write to SD
      uint8_t buf[512];
      size_t rem = contentLen;
      while (rem > 0 && client.connected()) {
        int n = client.readBytes(buf, min(rem, (size_t)512));
        rem -= n;
      }
      client.print("HTTP/1.1 201 Created\r\nContent-Length: 0\r\n\r\n");
      return;
    }
    if (SD.exists(path)) SD.remove(path);
    File f = SD.open(path, FILE_WRITE);
    if (!f) { client.print("HTTP/1.1 500 Internal Server Error\r\nContent-Length: 0\r\n\r\n"); return; }

    size_t rem = contentLen;
    uint8_t buf[512];
    bool converting = false;
    uint8_t carry[3];
    int carryLen = 0;

    // Detect 24-bit PCM WAV and convert to 16-bit on the fly.
    // Assumes standard 44-byte PCM header; non-standard layouts pass through unchanged.
    bool isWav = path.endsWith(".wav") || path.endsWith(".WAV");
    if (isWav && rem >= 44) {
      uint8_t hdr[44];
      int n = client.readBytes(hdr, 44);
      rem -= n;
      if (n == 44 &&
          memcmp(hdr,     "RIFF", 4) == 0 &&
          memcmp(hdr + 8, "WAVE", 4) == 0 &&
          hdr[20] == 1 && hdr[21] == 0 &&    // PCM
          hdr[34] == 24 && hdr[35] == 0) {   // 24-bit
        converting = true;
        uint16_t ch   = hdr[22] | (hdr[23] << 8);
        uint32_t sr   = hdr[24] | (hdr[25] << 8) | (hdr[26] << 16) | (hdr[27] << 24);
        uint32_t dSz  = hdr[40] | (hdr[41] << 8) | (hdr[42] << 16) | (hdr[43] << 24);
        uint32_t nDSz = dSz * 2 / 3;
        uint32_t nBR  = sr * ch * 2;
        uint32_t nFS  = nDSz + 36;
        hdr[4]  = nFS & 0xFF;          hdr[5]  = (nFS >> 8) & 0xFF;
        hdr[6]  = (nFS >> 16) & 0xFF;  hdr[7]  = (nFS >> 24) & 0xFF;
        hdr[28] = nBR & 0xFF;          hdr[29] = (nBR >> 8) & 0xFF;
        hdr[30] = (nBR >> 16) & 0xFF;  hdr[31] = (nBR >> 24) & 0xFF;
        hdr[32] = (ch * 2) & 0xFF;     hdr[33] = ((ch * 2) >> 8) & 0xFF;
        hdr[34] = 16;                  hdr[35] = 0;
        hdr[40] = nDSz & 0xFF;         hdr[41] = (nDSz >> 8) & 0xFF;
        hdr[42] = (nDSz >> 16) & 0xFF; hdr[43] = (nDSz >> 24) & 0xFF;
        Serial.printf("DAV PUT: converting 24-bit -> 16-bit: %s\n", path.c_str());
      }
      f.write(hdr, n);
    }

    while (rem > 0 && client.connected()) {
      int n = client.readBytes(buf, min(rem, (size_t)512));
      if (n <= 0) break;
      rem -= n;
      if (!converting) {
        f.write(buf, n);
      } else {
        int i = 0;
        // Complete any partial sample carried from the previous chunk
        while (carryLen > 0 && i < n) {
          carry[carryLen++] = buf[i++];
          if (carryLen == 3) { f.write(carry[1]); f.write(carry[2]); carryLen = 0; }
        }
        // Write full 3-byte samples, keeping only the upper 16 bits
        while (i + 3 <= n) { f.write(buf[i+1]); f.write(buf[i+2]); i += 3; }
        // Stash remaining bytes for next chunk
        while (i < n) carry[carryLen++] = buf[i++];
      }
    }

    f.close();
    Serial.printf("DAV PUT: %s\n", path.c_str());
    client.print("HTTP/1.1 201 Created\r\nContent-Length: 0\r\n\r\n");
    return;
  }

  // DELETE
  if (method == "DELETE") {
    if (isMacJunk(path)) { client.print("HTTP/1.1 204 No Content\r\n\r\n"); return; }
    bool ok = SD.remove(path.c_str());
    wsLog(ok ? ("DAV DELETE OK: " + path + "\n").c_str()
             : ("DAV DELETE FAILED (file not found or path mismatch): " + path + "\n").c_str());
    // Always return 204 — 404 causes some clients to treat the delete as already-done
    // and cache a false "success", hiding the real failure
    client.print("HTTP/1.1 204 No Content\r\n\r\n");
    return;
  }

  // MOVE (copy + delete — SD has no rename)
  if (method == "MOVE") {
    if (destination.isEmpty()) { client.print("HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\n\r\n"); return; }
    File fsrc = SD.open(path);
    if (!fsrc) { client.print("HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n"); return; }
    if (SD.exists(destination)) SD.remove(destination);
    File fdst = SD.open(destination, FILE_WRITE);
    uint8_t buf[512];
    while (fsrc.available()) { int n = fsrc.read(buf, sizeof(buf)); fdst.write(buf, n); }
    fsrc.close(); fdst.close(); SD.remove(path);
    client.print("HTTP/1.1 201 Created\r\nContent-Length: 0\r\n\r\n");
    return;
  }

  // MKCOL
  if (method == "MKCOL") {
    client.print(SD.mkdir(path) ? "HTTP/1.1 201 Created\r\nContent-Length: 0\r\n\r\n"
                                : "HTTP/1.1 409 Conflict\r\nContent-Length: 0\r\n\r\n");
    return;
  }

  // LOCK — stub so macOS Finder can write
  if (method == "LOCK") {
    drainBody();  // LOCK sends lockinfo XML — must consume before responding
    String body = "<?xml version=\"1.0\" encoding=\"utf-8\"?>"
      "<D:prop xmlns:D=\"DAV:\"><D:lockdiscovery><D:activelock>"
      "<D:locktype><D:write/></D:locktype><D:lockscope><D:exclusive/></D:lockscope>"
      "<D:depth>0</D:depth><D:timeout>Second-3600</D:timeout>"
      "<D:locktoken><D:href>urn:uuid:themillphone-lock</D:href></D:locktoken>"
      "</D:activelock></D:lockdiscovery></D:prop>";
    client.print("HTTP/1.1 200 OK\r\nContent-Type: application/xml\r\n"
                 "Lock-Token: <urn:uuid:themillphone-lock>\r\n"
                 "Connection: close\r\n"
                 "Content-Length: " + String(body.length()) + "\r\n\r\n");
    client.print(body);
    return;
  }

  // UNLOCK
  if (method == "UNLOCK") { drainBody(); client.print("HTTP/1.1 204 No Content\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"); return; }

  client.print("HTTP/1.1 501 Not Implemented\r\nContent-Length: 0\r\n\r\n");
}

// ── FreeRTOS task ─────────────────────────────────────────────────────────────

static void davTask(void*) {
  davServer.begin();
  Serial.printf("WebDAV on port %d  —  http://" HOSTNAME ".local:%d\n", WEBDAV_PORT, WEBDAV_PORT);
  while (true) {
    WiFiClient client = davServer.accept();
    if (client) {
      client.setTimeout(5000);
      handleDavClient(client);
      client.flush();
      client.stop();
    }
    vTaskDelay(5 / portTICK_PERIOD_MS);
  }
}

void startDavTask() {
  xTaskCreate(davTask, "webdav", 8192, nullptr, 1, nullptr);
}
