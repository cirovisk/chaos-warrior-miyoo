# Chaos Warrior — Miyoo Mini / Mini Plus (OnionOS) Native Port

A lightweight native C + Python 3.12 runtime for **Chaos Warrior** (RPG Maker MZ) targeting the **Miyoo Mini / Miyoo Mini Plus** (OnionOS) — **Bring Your Own Data (BYOD)**.

> **Legal Notice:** This repository contains **no copyrighted game files, images, maps, or audio**. You must supply your own legally purchased `data/`, `img/`, and `audio/` directories from Steam (`Chaos Warrior/resources/app/`).

## Features
- Native ARMv7 (`glibc <= 2.28`) C renderer and audio mixer (`_cw_native.so`):
  - RGBA32 software renderer with RPG Maker MZ 4-layer tilemap + A1–A4 autotiles
  - 9-slice RPG Maker window rendering (`window.png`) and pixel bitmap font (`lolfont`)
  - Direct `/dev/fb0` 640×480 BGRA 180°-rotated presenter (scales `816×624 → 640×480`)
  - Streaming OGG Vorbis BGM + polyphonic OGG/WAV SE via OnionOS FIFO (`KillAudioserver=0`)
  - Direct `/dev/input/event0` Miyoo Mini controls
- Python 3.12 RPG Maker MZ runtime (`cw/engine.py`) with event interpreter, map collision, pictures, shops, save/load, menus, and front-view turn-based combat.

## Installation (BYOD)
1. Enable **Ports Collection** in OnionOS (`Apps → Package Manager`).
2. Ensure `Roms/PORTS/Games/PyxelRuntime/` (the shared ARMv7 Python 3.12 runtime from `dungeon-antiqua-miyoo`) is installed on your SD card.
3. Download `chaos-warrior-miyoo-byod.zip` from **Releases** and extract `Roms/` to the root of your Miyoo Mini SD card.
4. Copy `data/`, `img/`, and `audio/` from your Steam installation (`Chaos Warrior/resources/app/`) into:
   - `Roms/PORTS/Games/ChaosWarrior/game_data/`
5. Launch from **Games → Ports → RPG → Chaos Warrior**.

## Controls (Miyoo Mini)
| Button | Action |
| :--- | :--- |
| **D-Pad** | Move / Navigate |
| **A** | Confirm / Interact |
| **B** | Cancel / Dash (hold while moving) |
| **X / Start** | Open Menu |
| **Y** | Dash |
| **Menu + Select** | Exit cleanly back to OnionOS |

## Building from Source
- **Desktop Linux (SDL2):**
  ```bash
  gcc -O2 -shared -fPIC src/cw_native.c -o build/_cw_native.so $(pkg-config --cflags --libs python3 sdl2) -lm -lpthread
  python3 run_cw.py "/path/to/Chaos Warrior/resources/app"
  ```
- **Miyoo Mini ARMv7 (glibc 2.28):**
  ```bash
  arm-linux-gnueabihf-gcc -O2 -march=armv7-a -mfpu=neon-vfpv4 -mfloat-abi=hard \
    -DMIYOO_DEVICE -shared -fPIC -I/path/to/arm-python3.12/include/python3.12 \
    src/cw_native.c -o dist_arm/_cw_native.so -lm -lpthread
  ```

## License
MIT License. See [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
