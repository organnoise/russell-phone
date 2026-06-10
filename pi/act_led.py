"""Control the Pi's onboard green ACT LED as a system state indicator.

States:
  idle    — heartbeat pattern   (system running, no audio)
  playing — fast blink 150ms    (audio active)

The LED sysfs files need to be world-writable at service start.
millphone.service handles this via an ExecStartPre chmod step.
"""
import os

_PATHS = ["/sys/class/leds/ACT", "/sys/class/leds/led0"]
_path  = None
_state = None


def _find():
    global _path
    for p in _PATHS:
        if os.path.isdir(p):
            _path = p
            return True
    return False


def _write(name, value):
    if not _path:
        return
    try:
        with open(os.path.join(_path, name), "w") as f:
            f.write(str(value))
    except OSError:
        pass


def setup():
    if not _find():
        return False
    _write("trigger", "none")
    _write("brightness", "0")
    idle()
    return True


def booting():
    global _state
    if _state == "booting":
        return
    _write("trigger", "none")
    _write("brightness", "1")
    _state = "booting"


def idle():
    global _state
    if _state == "idle":
        return
    _write("trigger", "heartbeat")
    _state = "idle"


def playing():
    global _state
    if _state == "playing":
        return
    _write("trigger", "timer")
    _write("delay_on",  "150")
    _write("delay_off", "150")
    _state = "playing"


def error():
    global _state
    if _state == "error":
        return
    _write("trigger", "timer")
    _write("delay_on",  "100")
    _write("delay_off", "100")
    _state = "error"


def restore():
    """Return ACT LED to default SD card activity on shutdown."""
    global _state
    _write("trigger", "mmc0")
    _state = None
