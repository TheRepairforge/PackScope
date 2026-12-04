#!/bin/sh
# Build the firmware's read+verdict path natively (protocol.cpp + unlock.cpp + decode.cpp, from the
# firmware tree, unmodified) against driver.cpp, which supplies the fake OneWire bus and the globals.
# FW_DIR = firmware source (default ../../../PocketOBI, i.e. the sibling of PackScope in the
# private root). CXX defaults to g++; e.g. CXX="python -m ziglang c++" also works.
# The board and CJK flags are pinned so a local board_local.h / cjk override cannot change the build.
HERE=$(cd "$(dirname "$0")" && pwd)
FW_DIR=${FW_DIR:-$HERE/../../../PocketOBI}
CXX=${CXX:-g++}
mkdir -p "$HERE/build"
$CXX -std=c++17 -O1 -w -DARDUINO=100 -DPOCKETOBI_BOARD=1 -DENABLE_CJK=0 \
  -I"$HERE/stubs" -I"$FW_DIR" \
  "$HERE/driver.cpp" "$FW_DIR/protocol.cpp" "$FW_DIR/unlock.cpp" "$FW_DIR/decode.cpp" \
  -o "$HERE/build/verdict_lxt_cpp" || exit 1
