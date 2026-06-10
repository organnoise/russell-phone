#!/usr/bin/env python3
"""The Mill Phone — Raspberry Pi build entry point.

Loads config, starts the audio engine, wires up the dial buttons + hook switch,
launches the web UI, and runs an interactive command console on stdin (handy
over SSH). Mirrors the structure of the ESP32 main.cpp setup()/loop().
"""
import signal
import sys
import threading
import time

import act_led
import analytics
import hwconfig
import logbus
from config_store import Config
from player import AudioPlayer
from buttons import HandsetController
from leds import LedController
from console import run_command
from webapp import start_web


def _wifi_fallback():
    """Wait 8 s for NetworkManager to connect; start AP hotspot if it doesn't."""
    time.sleep(8)
    try:
        import wifi_manager
        if not wifi_manager.is_connected():
            logbus.log("No WiFi after 8s — starting access point '%s'" % wifi_manager.AP_SSID)
            if wifi_manager.start_ap():
                logbus.log("AP active — connect to '%s' (password: %s) then open http://%s" % (
                    wifi_manager.AP_SSID, wifi_manager.AP_PASSWORD, wifi_manager.AP_IP))
            else:
                logbus.log("AP start failed — run: sudo cp ~/millphone/sudoers-millphone "
                           "/etc/sudoers.d/millphone && sudo chmod 440 /etc/sudoers.d/millphone")
    except Exception as e:
        logbus.log("wifi_fallback error: %s" % e)


def main():
    act_led.setup()
    act_led.booting()

    print("\nThe Mill Phone — Pi build")
    print("Audio out: onboard 3.5mm jack -> handset speaker (no I2S amp)")

    leds = None
    try:
        cfg = Config().load()
        analytics.setup()
        player = AudioPlayer(cfg)

        leds = LedController()
        leds.setup()

        controller = HandsetController(player)
        try:
            controller.setup()
        except Exception as e:
            print("GPIO unavailable (%s) — buttons disabled, web/console still work" % e)

        leds.set_sources(player, controller)
        controller.set_leds(leds)

        start_web(player, cfg, controller, leds)
        threading.Thread(target=_wifi_fallback, daemon=True, name="wifi-fallback").start()

        print(run_command("help", player, cfg, controller))
        print("\nType commands below (or Ctrl-C to quit):")

        if sys.stdin and sys.stdin.isatty():
            try:
                for line in sys.stdin:
                    line = line.strip()
                    if line:
                        print(run_command(line, player, cfg, controller))
            except KeyboardInterrupt:
                pass
        else:
            signal.pause()

    except Exception:
        act_led.error()
        if leds and leds.status_available:
            try:
                leds._status_px[0] = (180, 0, 0)
                leds._status_px.show()
            except Exception:
                pass
        import traceback
        traceback.print_exc()
        raise

    act_led.restore()
    print("\nShutting down.")


if __name__ == "__main__":
    main()
