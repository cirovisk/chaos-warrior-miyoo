#!/usr/bin/env python3
import os
import sys

here = os.path.dirname(os.path.abspath(__file__))
if here not in sys.path:
    sys.path.insert(0, here)
build_dir = os.path.join(here, "build")
if os.path.isdir(build_dir) and build_dir not in sys.path:
    sys.path.insert(0, build_dir)

from cw.engine import ChaosWarriorGame


def main():
    if len(sys.argv) < 2:
        print("Usage: run_cw.py <path/to/Chaos Warrior/resources/app>")
        sys.exit(1)
    app_dir = os.path.abspath(sys.argv[1])
    save_dir = os.environ.get("CW_SAVE_DIR", os.path.join(os.path.expanduser("~"), ".chaos_warrior_saves"))
    game = ChaosWarriorGame(app_dir, save_dir)
    game.run()


if __name__ == "__main__":
    main()
