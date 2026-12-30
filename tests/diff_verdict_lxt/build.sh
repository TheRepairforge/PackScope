#!/bin/sh
# Build the firmware's read+verdict path natively (protocol.cpp + unlock.cpp + decode.cpp, from the
# firmware tree, unmodified) against driver.cpp, which supplies the fake OneWire bus and the globals.
# Headers come from the firmware's OWN host shim (tools/hostsim/shim, the one its CI host tests
# use), so they cannot drift from the firmware the way a private stub copy did (it broke when the
# firmware theme started including GFX fonts and esp_timer).
# FW_DIR = firmware source (default ../../../PocketOBI, i.e. the sibling of PackScope in the
# private root). GFX_DIR = Adafruit GFX Library (default: searched like hostsim.py searches it).
# CXX defaults to g++; e.g. CXX="python -m ziglang c++" also works.
# The board and language flags are pinned so a local board_local.h cannot change the build.
HERE=$(cd "$(dirname "$0")" && pwd)
FW_DIR=${FW_DIR:-$HERE/../../../PocketOBI}
CXX=${CXX:-g++}
if [ -z "$GFX_DIR" ]; then
  for c in "$FW_DIR"/.pio/libdeps/*/"Adafruit GFX Library" "$HOME"/Documents/Arduino/libraries/Adafruit*GFX* "$HOME"/OneDrive/Documents/Arduino/libraries/Adafruit*GFX*; do
    if [ -f "$c/Adafruit_GFX.h" ]; then GFX_DIR=$c; break; fi
  done
fi
[ -f "$GFX_DIR/Adafruit_GFX.h" ] || { echo "Adafruit GFX Library not found: set GFX_DIR" >&2; exit 1; }
SHIM=$FW_DIR/tools/hostsim/shim
mkdir -p "$HERE/build"
# POCKETOBI_HOSTTEST: shim_core.cpp then leaves the OneWire class to us (driver.cpp is the pack).
$CXX -std=gnu++17 -O1 -w -DPOCKETOBI_HOSTSIM -DPOCKETOBI_HOSTTEST -DARDUINO=10813 \
  -DARDUINO_ARCH_ESP32=1 -DPOCKETOBI_BOARD=BOARD_LXT_C3 -DENABLE_CJK=0 -DENABLE_EU=1 -DENABLE_VI=0 \
  -I"$SHIM" -I"$GFX_DIR" -I"$FW_DIR" \
  "$HERE/driver.cpp" "$FW_DIR/protocol.cpp" "$FW_DIR/unlock.cpp" "$FW_DIR/decode.cpp" \
  "$SHIM/shim_core.cpp" \
  -o "$HERE/build/verdict_lxt_cpp" || exit 1
