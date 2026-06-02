import subprocess
import os
Import("env")  # type: ignore  # SCons global injected by PlatformIO

# ── Configure host here ────────────────────────────────────────────────────────
# Use 192.168.4.1 when connected to The Mill Phone AP
# Use themillphone.local when on the same home WiFi network
# themillphone.local  — use when on the same WiFi network as the device
# 192.168.4.1         — use when connected directly to The Mill Phone AP
WEBDAV_HOST = "themillphone.local"
WEBDAV_PORT = 8080

WEB_DIR = os.path.join(env["PROJECT_DIR"], "SD card", "web")  # type: ignore

WEB_FILES = [
    "index.html",
    "style.css",
    "app.js",
]

def upload_web_files(source, target, env):
    print("\n── Uploading web files to SD card ──────────────────────────────")
    all_ok = True
    for filename in WEB_FILES:
        local  = os.path.join(WEB_DIR, filename)
        remote = f"http://{WEBDAV_HOST}:{WEBDAV_PORT}/web/{filename}"
        if not os.path.exists(local):
            print(f"  ✗  {filename}  (file not found: {local})")
            all_ok = False
            continue
        result = subprocess.run(
            ["curl", "-s", "--connect-timeout", "15", "--max-time", "60", "-o", "/dev/null", "-w", "%{http_code}", "-T", local, remote],
            capture_output=True, text=True
        )
        code = result.stdout.strip()
        if code in ("200", "201", "204"):
            print(f"  ✓  {filename}")
        else:
            print(f"  ✗  {filename}  (HTTP {code or 'no response'} — is the device reachable at {WEBDAV_HOST}?)")
            all_ok = False
    if all_ok:
        print(f"\n  All files uploaded.  Open http://{WEBDAV_HOST} to verify.\n")
    else:
        print(f"\n  Some files failed.  Check device is on and reachable at {WEBDAV_HOST}:{WEBDAV_PORT}\n")

env.AddCustomTarget(  # type: ignore
    name        = "uploadweb",
    dependencies= None,
    actions     = [upload_web_files],
    title       = "Upload Web Files",
    description = "Upload web files to SD card via WebDAV"
)
