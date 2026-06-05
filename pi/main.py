#!/usr/bin/env python3
"""The Mill Phone — Raspberry Pi build entry point.

Loads config, starts the audio engine, wires up the dial buttons + hook switch,
launches the web UI, and runs an interactive command console on stdin (handy
over SSH). Mirrors the structure of the ESP32 main.cpp setup()/loop().
"""
import signal
import sys

import hwconfig
from config_store import Config
from player import AudioPlayer
from buttons import HandsetController
from console import run_command
from webapp import start_web


def main():
    print("\nThe Mill Phone — Pi build")
    print("Audio out: onboard 3.5mm jack -> handset speaker (no I2S amp)")

    cfg = Config().load()
    player = AudioPlayer(cfg)

    controller = HandsetController(player)
    try:
        controller.setup()
    except Exception as e:                       # not on a Pi, or GPIO unavailable
        print("GPIO unavailable (%s) — buttons disabled, web/console still work" % e)

    start_web(player, cfg, controller)

    print(run_command("help", player, cfg, controller))
    print("\nType commands below (or Ctrl-C to quit):")

    # Interactive console if we have a terminal; otherwise idle for systemd.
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

    print("\nShutting down.")


if __name__ == "__main__":
    main()
