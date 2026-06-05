"""Flask web server — reuses the ESP32 frontend (web/index.html, app.js, style.css)
and reimplements the same /api/* endpoints it expects.

Runs in a background daemon thread so the GPIO buttons stay responsive.
Console output is pushed to the browser via Server-Sent Events on /events,
exactly like the firmware's SSE log.
"""
import json
import os
import queue
import socket
import threading

from flask import Flask, Response, request, send_from_directory, jsonify

import hwconfig
import logbus
from player import wav_info
from console import run_command

app = Flask(__name__, static_folder=None)

# Wired up by start_web()
_player = None
_cfg = None
_controller = None

# ── SSE log broadcast ────────────────────────────────────────────────────────
_subscribers = []
_sub_lock = threading.Lock()


def _sse_send(msg):
    """Push a (possibly multi-line) message to every connected browser.
    SSE data fields can't carry raw newlines, so split per line like the firmware.
    Registered as a logbus sink, so anything logged anywhere shows in the console."""
    for line in str(msg).split("\n"):
        with _sub_lock:
            for q in list(_subscribers):
                try:
                    q.put_nowait(line)
                except queue.Full:
                    pass


# Backwards-compatible alias — webapp routes its own messages through the bus
def log(msg):
    logbus.log(msg)


@app.route("/events")
def events():
    def stream():
        q = queue.Queue(maxsize=1000)
        with _sub_lock:
            _subscribers.append(q)
        try:
            while True:
                line = q.get()
                yield "event: log\ndata: %s\n\n" % line
        finally:
            with _sub_lock:
                if q in _subscribers:
                    _subscribers.remove(q)
    return Response(stream(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ── State / status ───────────────────────────────────────────────────────────
def _local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


@app.route("/api/state")
def api_state():
    return jsonify({
        "activeButton":   _player.active_button,
        "selectedButton": _player.selected_button,
        "handsetUp":      _controller.is_handset_up() if _controller else False,
    })


@app.route("/api/status")
def api_status():
    ip = _local_ip()
    return jsonify({"ap_ip": ip, "sta_ip": ip,
                    "sta_ssid": hwconfig.HOSTNAME, "connected": True})


# ── Config (buttons) ─────────────────────────────────────────────────────────
@app.route("/api/config")
def api_config():
    buttons = [{"file": _cfg.button_files[i], "gain": _cfg.button_gain[i],
                "loop": _cfg.button_loop[i]} for i in range(hwconfig.NUM_BUTTONS)]
    return jsonify({"buttons": buttons, "wifi": []})


@app.route("/api/config/buttons", methods=["POST"])
def api_config_buttons():
    arr = request.get_json(force=True, silent=True) or []
    for i in range(min(hwconfig.NUM_BUTTONS, len(arr))):
        b = arr[i]
        _cfg.button_files[i] = b.get("file", _cfg.button_files[i])
        _cfg.button_gain[i]  = float(b.get("gain", 1.0))
        _cfg.button_loop[i]  = bool(b.get("loop", True))
    _cfg.save()
    return jsonify({"ok": True})


# ── Settings ─────────────────────────────────────────────────────────────────
@app.route("/api/settings")
def api_settings_get():
    return jsonify({"masterGain": _cfg.master_gain, "testGain": _cfg.test_gain,
                    "startDelay": _cfg.start_delay,
                    "fadeInMs": _cfg.fade_in_ms, "fadeOutMs": _cfg.fade_out_ms})


@app.route("/api/settings", methods=["POST"])
def api_settings_post():
    d = request.get_json(force=True, silent=True) or {}
    _cfg.start_delay = int(d.get("startDelay", _cfg.start_delay))
    _cfg.fade_in_ms  = float(d.get("fadeInMs", _cfg.fade_in_ms))
    _cfg.fade_out_ms = float(d.get("fadeOutMs", _cfg.fade_out_ms))
    if "masterGain" in d:
        _player.set_master_gain(float(d["masterGain"]))
    if "testGain" in d:
        _player.set_test_gain(float(d["testGain"]))
    _cfg.save()
    return jsonify({"ok": True})


@app.route("/api/settings/gain", methods=["POST"])
def api_settings_gain():
    v = request.args.get("v")
    if v is not None:
        _player.set_master_gain(float(v))
        _cfg.save()
    return jsonify({"ok": True})


# ── Test signals / playback ──────────────────────────────────────────────────
@app.route("/api/test", methods=["POST"])
def api_test():
    d = request.get_json(force=True, silent=True) or {}
    t = d.get("type", "stop")
    if t == "tone":
        _player.play_tone(int(d.get("freq", 1000)))
    elif t == "noise":
        _player.play_noise()
    else:
        _player.stop_fade()
    return jsonify({"ok": True})


@app.route("/api/test/file")
def api_test_file():
    name = request.args.get("name")
    if name:
        log("/api/test/file  name='%s'" % name)
        _player.play_file(name)
    return jsonify({"ok": True})


@app.route("/api/test/seek")
def api_test_seek():
    pos = request.args.get("pos")
    if pos is not None:
        st = _player.status()
        path = st.get("path")
        info = wav_info(path) if path else None
        if info:
            sr, ch, bits, dur, size = info
            byte_rate = sr * ch * (bits // 8) or 1
            sec = max(0, (int(pos) - 44)) / byte_rate
            _player.seek_seconds(sec)
    return jsonify({"ok": True})


@app.route("/api/test/status")
def api_test_status():
    st = _player.status()
    path = st.get("path")
    info = wav_info(path) if path else None
    byte_rate = (info[0] * info[1] * (info[2] // 8)) if info else 0
    size = info[4] if info else 0
    pos_bytes = int(st["pos_s"] * byte_rate) + 44 if byte_rate else 0
    return jsonify({"playing": st["playing"], "pos": pos_bytes,
                    "size": size, "byteRate": byte_rate})


@app.route("/api/cmd", methods=["POST"])
def api_cmd():
    d = request.get_json(force=True, silent=True) or {}
    cmd = d.get("cmd", "")
    if cmd:
        out = run_command(cmd, _player, _cfg, _controller)
        log(out)
    return jsonify({"ok": True})


# ── Files ────────────────────────────────────────────────────────────────────
@app.route("/api/files")
def api_files():
    out = []
    try:
        names = [f for f in os.listdir(hwconfig.AUDIO_DIR) if f.lower().endswith(".wav")]
    except FileNotFoundError:
        names = []
    for n in sorted(names):
        info = wav_info(os.path.join(hwconfig.AUDIO_DIR, n))
        o = {"name": n, "size": info[4] if info else 0}
        if info:
            sr, ch, bits, dur, size = info
            o.update({"ch": ch, "sr": sr, "bits": bits, "dur": int(dur)})
        out.append(o)
    return jsonify(out)


@app.route("/api/files", methods=["DELETE"])
def api_files_delete():
    name = request.args.get("name")
    if not name:
        return ("", 400)
    try:
        os.remove(os.path.join(hwconfig.AUDIO_DIR, name))
    except FileNotFoundError:
        pass
    return jsonify({"ok": True})


@app.route("/api/files/upload", methods=["POST"])
def api_files_upload():
    for f in request.files.values():
        dest = os.path.join(hwconfig.AUDIO_DIR, os.path.basename(f.filename))
        f.save(dest)
        log("Uploaded: %s" % f.filename)
    return jsonify({"ok": True})


# ── WiFi (managed by the OS on the Pi — stub so the UI loads) ────────────────
@app.route("/api/wifi", methods=["POST"])
def api_wifi():
    log("WiFi is managed by Raspberry Pi OS — use raspi-config / nmcli on the Pi")
    return jsonify({"ok": True})


# ── Static frontend ──────────────────────────────────────────────────────────
@app.route("/")
def index():
    return send_from_directory(hwconfig.WEB_DIR, "index.html")


@app.route("/<path:path>")
def static_files(path):
    return send_from_directory(hwconfig.WEB_DIR, path)


# ── Entry point ──────────────────────────────────────────────────────────────
def start_web(player, cfg, controller, port=None):
    global _player, _cfg, _controller
    _player, _cfg, _controller = player, cfg, controller
    port = port or hwconfig.WEB_PORT
    logbus.add_sink(_sse_send)          # fan logged events out to the browser console

    def _run():
        app.run(host="0.0.0.0", port=port, threaded=True,
                debug=False, use_reloader=False)

    t = threading.Thread(target=_run, daemon=True, name="web")
    t.start()
    print("Web UI on http://%s:%d  (and http://%s.local:%d)" %
          (_local_ip(), port, hwconfig.HOSTNAME, port))
    return t
