#!/bin/sh
# Build the firmware verdict engine natively. FW_DIR = firmware source (default ../../../PocketOBI-BSL
# relative to this folder, i.e. the sibling of PackScope in the private root).
# CXX defaults to g++; e.g. CXX="python -m ziglang c++" also works.
HERE=$(cd "$(dirname "$0")" && pwd)
FW_DIR=${FW_DIR:-$HERE/../../../PocketOBI-BSL}
CXX=${CXX:-g++}
mkdir -p "$HERE/build"
$CXX -std=c++17 -O1 -Wno-unused -DMV_RESET_ENABLED=0 -I"$HERE/stubs" -I"$FW_DIR" \
  "$HERE/driver.cpp" "$FW_DIR/verdict.cpp" "$FW_DIR/errclass.cpp" "$FW_DIR/reset.cpp" -o "$HERE/build/verdict_cpp" || exit 1
