# NSP Box for Android (Kivy)

Aplikasi Android **khusus ekstrak NSP** memakai modul `nsp_extract.py` yang sama
dengan repo desktop, dengan UI Kivy. Tidak mengubah build Windows/Linux yang ada.

## Status

Yang ada di APK ini:

- Tab **Extract**: ekstrak NSP terenkripsi dengan prod/title keys (eksperimental).
  Ada input **Update NSP (optional)** untuk menggabungkan update ke base game.
  Pilih **Output type: Folder** (jadi folder `exefs/romfs/control`) atau
  **NUP** (langsung jadi file `.nup`, tanpa folder antara).
- File picker SAF (`content://`) dibuka lewat file descriptor JNI dan dipakai
  sebagai path (tanpa menyalin file, jadi tidak menambah pemakaian storage).
- Tab **Log**: progres + hasil JSON.

Yang **sengaja tidak dikirim** ke APK: modul packaging (`engine`, `dlc`,
`nup_*`, `container_format`, `verify_format`, `artwork`), jadi tab Game, DLC dan
NUP tidak muncul. `prepare_build.py` hanya menyalin `nsp_extract.py`.

`cryptography` (AES-ECB/CTR/XTS) dibangun dari source dengan toolchain Rust di CI.
`zstandard` juga ikut untuk NCA/NCZ terkompresi, memakai resep lokal
`android/p4a_recipes/zstandard/` (backend C bundled, bukan wheel PyPI).

GUI Tkinter, drag-and-drop shell Windows, dialog native, dan emulator patch
(khusus `.exe` PE x64) juga tidak ikut — sesuai `EMULATOR_PATCH.md`.

## Cara kerja

```
android/
├── main.py            # UI Kivy
├── bridge.py          # pembungkus core ke worker thread
├── storage.py         # path Android / content:// URI / file picker
├── prepare_build.py   # menyalin modul core bebas-UI ke app_core/
├── app_core/          # HASIL GENERATE (jangan diedit manual)
├── buildozer.spec
└── build.sh
```

`prepare_build.py` menyalin hanya modul yang tidak mengimpor `tkinter`:
`engine`, `container_format`, `verify_format`, `artwork`, `compatibility`,
`nup_format`, `nup_tools`, `dlc`, `nsp_extract`. Script ini **gagal** kalau ada
impor UI yang menyusup.

Jalankan dari source (desktop, untuk pengembangan/uji cepat):

```bash
cd android
python3 -m pip install kivy plyer
python3 main.py
# desktop memakai ../src otomatis; tombol Browse tidak aktif di desktop,
# jadi ketik path secara manual.
```

Build APK lewat GitHub Actions (**disarankan**, tidak perlu toolchain lokal):

1. Push perubahan ini ke GitHub.
2. Buka tab **Actions → Build Android APK → Run workflow**.
   Workflow juga jalan otomatis saat tag `v*` di-push.
3. Setelah selesai, unduh artifact **nspbox-android-debug** dari halaman run.
4. Install ke HP (USB debugging aktif):

```bash
adb install -r nspbox-0.1.0-arm64-v8a-debug.apk
```

Workflow di `.github/workflows/android.yml` menyiapkan Python 3.11, JDK 17,
Android SDK 36 + build-tools 36, lalu menjalankan `prepare_build.py` dan
`buildozer android debug`. NDK diunduh buildozer sendiri.

Aplikasi berorientasi **portrait (vertikal)** — diatur lewat `orientation = portrait`
di `buildozer.spec`.

Tanda tangan APK memakai keystore tetap (format **JKS**) yang disimpan sebagai
GitHub Secret `ANDROID_DEBUG_KEYSTORE_B64` (alias `androiddebugkey`, password
`android`). Workflow menuliskannya ke `$HOME/.android/debug.keystore`, lalu build
**release signed** lewat env `P4A_RELEASE_*` supaya p4a benar-benar memakai key itu
(debug build diabaikan AGP). Hasilnya `adb install -r` bisa mengupgrade tanpa
uninstall mulai dari install berikutnya. Upgrade dari APK lama yang memakai key
acak tetap perlu uninstall sekali.

Workflow meng-cache `~/.cache/pip`, download buildozer, checkout p4a,
`other_builds/`, **`python-installs/`** dan `dists/` (hasil kompilasi + paket
terpasang) serta cache Gradle. `python-installs/` penting: tanpanya p4a mengira
setiap modul belum terpasang dan mengompilasi ulang semuanya tiap run. Build
pertama tetap lama; build berikutnya biasanya jauh lebih cepat. Cache dihapus
otomatis oleh GitHub setelah 7 hari tidak dipakai, atau bisa dihapus manual:

```bash
gh cache delete --repo hidayat077/NSP-BOX-Plus --all
```

`p4a.commit` di-`pin` agar cache tidak berubah saat branch `develop` p4a bergerak.
Kalau mengubah `buildozer.spec` atau `prepare_build.py`, kunci cache berubah dan
toolchain akan dibangun ulang otomatis.

Build lokal masih dimungkinkan (Linux + JDK 17 + SDK/NDK) lewat `./build.sh`,
tapi bukan jalur yang dipakai CI.

Uji bridge tanpa Kivy/perangkat (dari root repo):

```bash
.venv/bin/python -m unittest discover -s android/tests -v
```

## Keterbatasan yang perlu diterima

1. **Penyimpanan**: file picker Android sering mengembalikan `content://`.
   `storage.py` hanya bisa memetakan URI `externalstorage` yang umum; kalau
   gagal, ketik path shared storage langsung, mis.
   `/storage/emulated/0/Download/MyGame`. Output default =
   `/storage/emulated/0/Documents/NSP-Box` (atau folder privat aplikasi).
2. **Ukuran & performa**: build NSP menyalin dan memverifikasi puluhan GB.
   di HP bisa sangat lama dan boros baterai. Pakai NUP/DLC untuk uji awal.
3. **Dependensi native**: `zstandard`, `cryptography`, `Pillow` butuh wheel/recipe
   ARM64. Jika build gagal, cek log python-for-android dan tambahkan recipe yang
   sesuai di `requirements` pada `buildozer.spec`.
4. **Distribusi**: aplikasi ini tidak ditujukan untuk Play Store (konten dan
   kunci Nintendo); install lewat sideload APK.
5. Belum ada crop artwork interaktif, drag-and-drop, atau pengaturan lanjutan.

## Status hukum

Sama seperti repo induk: untuk backup/ Penggunaan pribadi atas data yang Anda
miliki. Bukan alat untuk memuat konten bajakan. Lihat `DISCLAIMER.md`.
