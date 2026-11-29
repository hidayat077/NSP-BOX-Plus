[app]

title = NSP Box
package.name = nspbox
package.domain = org.nspbox.android

# Keep everything inside this folder. prepare_build.py copies the shared core
# into app_core/ before the build, so ../src does not need to ship.
source.dir = .
source.include_exts = py,png,jpg,jpeg,kv,atlas,json,txt,md
source.exclude_exts = spec,pyc
source.exclude_dirs = .git,__pycache__,.venv,build,dist,release,tests,licenses,native,graphify-out,test-work

version = 0.1.0

# Kivy UI + the portable packaging core. zstandard/cryptography/Pillow are
# C-extension wheels and are the most likely build blockers on Android;
# python-for-android recipes are used when a wheel is unavailable.
# Extraction-only app: no Pillow (artwork). cryptography uses the Rust recipe;
# zstandard uses our local C-backend recipe (android/p4a_recipes/zstandard).
requirements = python3,kivy,cryptography,zstandard,plyer

orientation = portrait
fullscreen = 0
# CI builds a signed release APK with a stable key (see android.yml).
android.release_artifact = apk

android.api = 36
android.minapi = 24
# CI preinstalls the SDK platform/build-tools; skip the sdkmanager network update.
android.skip_update = True
# 64-bit only: halves build time and cache size. All modern Android devices are arm64.
android.archs = arm64-v8a
# Filled by .github/workflows/android.yml on the runner; empty = buildozer-managed.
android.sdk_path =
android.permissions = READ_EXTERNAL_STORAGE,WRITE_EXTERNAL_STORAGE

# Pin p4a so the cached toolchain stays valid between CI runs.
p4a.branch = develop
p4a.commit = 9562d1b4
p4a.local_recipes = p4a_recipes
# cryptography has no prebuilt Android wheel; skip the pip dry-run check.
p4a.extra_args = --skip-prebuilt

[buildozer]

log_level = 2
warn_on_root = 1
