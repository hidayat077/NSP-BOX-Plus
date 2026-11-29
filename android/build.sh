#!/usr/bin/env bash
# Build an installable debug APK. Needs Linux, JDK 17, Android SDK + NDK and
# buildozer/python-for-android. See README.md for setup.
set -euo pipefail
cd "$(dirname "$0")"
python3 prepare_build.py
buildozer -v android debug
