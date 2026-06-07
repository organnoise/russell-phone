"""WiFi management via nmcli (NetworkManager CLI).

Requires the phone user to have passwordless sudo for nmcli:
  sudo cp ~/millphone/sudoers-millphone /etc/sudoers.d/millphone
  sudo chmod 440 /etc/sudoers.d/millphone
"""
import re
import subprocess

AP_SSID     = "MillPhone-Setup"
AP_PASSWORD = "millphone12"    # WPA requires 8+ chars
AP_IP       = "10.42.0.1"      # default NM hotspot IP


def _nmcli(*args, sudo=False, timeout=15):
    cmd = (["sudo"] if sudo else []) + ["nmcli"] + list(args)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.stdout.strip(), r.returncode == 0
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return "", False


def is_connected():
    out, ok = _nmcli("-t", "-f", "CONNECTIVITY", "general")
    return ok and out.strip() in ("full", "limited")


def current_ssid():
    """Return SSID of the active WiFi connection, or None."""
    out, ok = _nmcli("--escape", "no", "-t", "-f", "ACTIVE,SSID", "dev", "wifi")
    if not ok:
        return None
    for line in out.splitlines():
        parts = line.split(":", 1)
        if len(parts) == 2 and parts[0] == "yes" and parts[1]:
            return parts[1]
    return None


def _strip_netplan(conn_name):
    """'netplan-wlan0-Thirdfloor' -> 'Thirdfloor' for display; other names unchanged."""
    return re.sub(r"^netplan-\w+-", "", conn_name)


def saved_networks():
    """Return list of {name, ssid} for saved wireless connections.
    name = real NM connection name (used for delete); ssid = display name."""
    out, ok = _nmcli("-t", "-f", "NAME,TYPE", "con", "show")
    if not ok:
        return []
    result = []
    for line in out.splitlines():
        parts = line.rsplit(":", 1)
        if len(parts) == 2 and parts[1] == "802-11-wireless":
            name = parts[0]
            result.append({"name": name, "ssid": _strip_netplan(name)})
    return result


def available_networks():
    """Scan and return visible networks, deduped by SSID.
    Connected network is flagged active:True and sorted to the top."""
    out, ok = _nmcli("--escape", "no", "-t", "-f", "ACTIVE,SSID,SIGNAL,SECURITY",
                     "dev", "wifi", "list")
    if not ok:
        return []
    seen, result = set(), []
    for line in out.splitlines():
        parts = line.split(":")
        if len(parts) < 4:
            continue
        active     = parts[0].lower() == "yes"
        security   = parts[-1]
        signal_str = parts[-2]
        ssid       = ":".join(parts[1:-2]).strip()
        if not ssid or not signal_str.isdigit() or ssid in seen:
            continue
        seen.add(ssid)
        result.append({"ssid": ssid, "signal": int(signal_str),
                       "security": security or "open", "active": active})
    # Connected network first, then by signal strength
    result.sort(key=lambda x: (-x["active"], -x["signal"]))
    return result


def save_network(ssid, password):
    """Save credentials without connecting — NM will auto-connect when in range.
    Replaces any existing profile with the same name."""
    _nmcli("con", "delete", ssid, sudo=True)   # remove duplicate if present; ok to fail
    args = ["con", "add", "type", "wifi", "ssid", ssid,
            "con-name", ssid, "connection.autoconnect", "yes"]
    if password:
        args += ["wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.psk", password]
    _, ok = _nmcli(*args, sudo=True)
    return ok


def activate(connection_name):
    """Bring up an already-saved connection by its NM profile name."""
    out, ok = _nmcli("con", "up", connection_name, sudo=True, timeout=30)
    msg = out.split("\n")[0] if out else ("connected" if ok else "failed")
    return ok, msg


def connect(ssid, password):
    """Connect to a network immediately (network must be in range). Returns (ok, message)."""
    args = ["dev", "wifi", "connect", ssid]
    if password:
        args += ["password", password]
    out, ok = _nmcli(*args, sudo=True, timeout=30)
    msg = out.split("\n")[0] if out else ("connected" if ok else "failed")
    return ok, msg


def remove(connection_name):
    """Delete a saved NM connection by name."""
    _, ok = _nmcli("con", "delete", connection_name, sudo=True)
    return ok


def hotspot_active():
    """True if a WiFi hotspot (AP mode) is currently active."""
    out, ok = _nmcli("-t", "-f", "TYPE,MODE", "dev", "status")
    if not ok:
        return False
    for line in out.splitlines():
        parts = line.split(":")
        if len(parts) >= 2 and parts[0] == "wifi" and parts[1] == "AP":
            return True
    return False


def start_ap():
    """Start the setup hotspot. Returns True on success."""
    _, ok = _nmcli("dev", "wifi", "hotspot", "ssid", AP_SSID,
                   "password", AP_PASSWORD, sudo=True, timeout=20)
    return ok


def stop_ap():
    """Delete the active hotspot connection if one is running."""
    out, ok = _nmcli("--escape", "no", "-t", "-f", "NAME,TYPE,MODE",
                     "con", "show", "--active")
    if not ok:
        return
    for line in out.splitlines():
        parts = line.split(":")
        if len(parts) >= 3 and parts[1] == "802-11-wireless" and parts[2].lower() == "ap":
            _nmcli("con", "delete", parts[0], sudo=True)
            return


def status():
    """Return a dict for the web UI /api/status endpoint."""
    return {
        "connected": is_connected(),
        "ssid":      current_ssid() or "",
        "ap_active": hotspot_active(),
        "ap_ssid":   AP_SSID,
        "ap_ip":     AP_IP,
    }
