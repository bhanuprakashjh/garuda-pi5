#!/bin/bash
# Build the desktop GVIO1 reader. The installed library and header ABIs must match.
set -eu
: "${BASALT_SRC:?set BASALT_SRC to Basalt 0f3b2b5}"
: "${BASALT_RELEASE:?set BASALT_RELEASE to the desktop release prefix}"
: "${BASALT_HEADERS:?set BASALT_HEADERS to basalt-headers aa441ba3}"
: "${SOPHUS:?set SOPHUS to the directory containing sophus/}"
: "${CEREAL:?set CEREAL to the directory containing cereal/}"
: "${CLI11:?set CLI11 to the directory containing CLI/}"
test ! -e "$1" || { echo "Use a new output filename"; exit 1; }
clang++ -std=c++17 -O1 -march=x86-64-v3 -include Eigen/Dense -DSOPHUS_USE_BASIC_LOGGING \
  -I"$BASALT_HEADERS/include" -I"$BASALT_SRC/include" -I"$SOPHUS" -I"$CEREAL" \
  -I/usr/include/eigen3 -I"$CLI11" "$(dirname "$0")/basalt_live.cpp" \
  -L"$BASALT_RELEASE/lib" -Wl,-rpath,"$BASALT_RELEASE/lib" -lbasalt -ltbb -l:libfmt.so.9 -o "$1"
