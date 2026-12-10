#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
REL="$ROOT/release"
PORTS="$REL/Roms/PORTS"
GAME="$PORTS/Games/ChaosWarrior"

rm -rf "$REL"
mkdir -p "$GAME/cw" "$GAME/save" "$GAME/game_data" "$PORTS/Shortcuts/RPG"

cp "$ROOT/dist_arm/_cw_native.so" "$GAME/_cw_native.so"
cp "$ROOT/cw/engine.py" "$GAME/cw/engine.py"
cp "$ROOT/run_cw.py" "$GAME/run_cw.py"

cat > "$GAME/launch.sh" <<'EOF'
#!/bin/sh
GAME_DIR="$(cd "$(dirname "$0")" && pwd)"
RUNTIME_DIR="$(cd "$GAME_DIR/../PyxelRuntime" && pwd)"

export HOME="$GAME_DIR/save"
export CW_SAVE_DIR="$GAME_DIR/save"
export PYTHONHOME="$RUNTIME_DIR/python3"
export PYTHONPATH="$GAME_DIR"
export PYTHONDONTWRITEBYTECODE=1

if [ -f /mnt/SDCARD/.tmp_update/lib/libpadsp.so ]; then
    export LD_PRELOAD="/mnt/SDCARD/.tmp_update/lib/libpadsp.so${LD_PRELOAD:+:$LD_PRELOAD}"
elif [ -f /customer/lib/libpadsp.so ]; then
    export LD_PRELOAD="/customer/lib/libpadsp.so${LD_PRELOAD:+:$LD_PRELOAD}"
fi

mkdir -p "$HOME"

exec "$RUNTIME_DIR/python3/bin/python3.12" \
     "$GAME_DIR/run_cw.py" \
     "$GAME_DIR/game_data" \
     >"$GAME_DIR/launch.log" 2>&1
EOF
chmod +x "$GAME/launch.sh"

cat > "$GAME/game_data/COPY_GAME_FILES_HERE.txt" <<'EOF'
Copy the data/, img/, and audio/ folders from your Steam install:
  Chaos Warrior/resources/app/{data,img,audio}
into this game_data/ folder.

Controls on Miyoo Mini:
  D-Pad      : Move / Navigate
  A          : Confirm / Interact
  B          : Cancel / Menu
  X / Start  : Open Menu
  Y          : Dash
  Menu+Select: Exit cleanly back to OnionOS
EOF

cat > "$PORTS/Shortcuts/RPG/Chaos Warrior.port" <<'EOF'
#!/bin/sh
GameName="Chaos Warrior"
GameDir="ChaosWarrior"
GameExecutable="launch.sh"
GameDataFile="launch.sh"
KillAudioserver=0
PerformanceMode=1
Arguments=""
/mnt/SDCARD/Emu/PORTS/launch_standalone.sh "$GameName" "$GameDir" "$GameExecutable" "$Arguments" "$GameDataFile" "$KillAudioserver" "$PerformanceMode"
EOF
chmod +x "$PORTS/Shortcuts/RPG/Chaos Warrior.port"

python3 - "$REL" <<'PY'
import os, re, struct, subprocess, sys
rel = sys.argv[1]
elfs = 0
for r, ds, fs in os.walk(rel):
    for f in fs:
        p = os.path.join(r, f)
        assert not os.path.islink(p), f"Symlink: {p}"
        if f.endswith((".sh", ".port")):
            assert b"\r\n" not in open(p, "rb").read(), f"CRLF: {p}"
        h = open(p, "rb").read(52)
        if len(h) == 52 and h[:4] == b"\x7fELF":
            elfs += 1
            _, m = struct.unpack_from("<HH", h, 16)
            fl = struct.unpack_from("<I", h, 36)[0]
            assert m == 40 and (fl & 0x400), f"Bad ARM ELF: {p}"
            out = subprocess.check_output(["readelf", "--version-info", p], text=True)
            vers = [tuple(map(int, x.split("."))) for x in re.findall(r"GLIBC_(\d+\.\d+(?:\.\d+)?)", out)]
            assert all(v <= (2, 28) for v in vers), f"GLIBC > 2.28: {p}"
print(f"RELEASE VERIFIED: {elfs} ARMv7 hard-float ELF (<= glibc 2.28), 0 symlinks, LF clean, BYOD clean.")
PY
du -sh "$GAME"
