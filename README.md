# YouTube Shorts Remover (Non-Root Android / ReVanced)

> [!WARNING]
> The GmsCore installer may create a popup on your Android phone. If this happens, click **Install anyway** to continue.

An interactive, zero-dependency Python CLI tool that removes YouTube Shorts from your **non-rooted** Android phone using official **ReVanced** tools and **ADB**.

It automates the entire workflow:
1. Downloads the latest official **ReVanced CLI**, **ReVanced Patches**, and **ReVanced GmsCore** directly from ReVanced's official GitHub/API endpoints.
2. Checks which stock YouTube APK version is compatible with the latest patches.
3. Patches a clean stock YouTube `.apk` with your chosen preset (Shorts-only minimal, Shorts + Ad-Free Essentials, or All Defaults).
4. Installs **GmsCore** and the **patched YouTube APK** onto your phone over USB (ADB).
5. Optionally disables the stock YouTube app (`com.google.android.youtube`) so YouTube links open directly in the patched app—and lets you re-enable it anytime.

---

## Features

- **No root required** (uses ReVanced GmsCore for Google account sign-in).
- **Zero Python dependencies** (uses only the Python 3.9+ standard library).
- **Three patching presets**:
  - `shorts-only`: Removes Shorts shelves, Shorts navigation tab, and Shorts startup resume, keeping everything else stock.
  - `shorts-essentials` *(Recommended)*: Removes Shorts + adds ad-blocking, SponsorBlock, Return YouTube Dislike, background playback, and AMOLED dark theme.
  - `all-defaults`: Applies all default-enabled YouTube patches in `patches.rvp`.
- **Safe & reversible**: Stock YouTube is only disabled for user `0` (`pm disable-user`), never deleted, and can be restored with one command (`--restore-stock`).
- **Consistent signing key**: Saves a local keystore in `workspace/` so future updates can be installed right over the existing app without losing settings.

---

## Prerequisites

1. **Python 3.9+**
2. **Java 11+** (e.g., [Eclipse Adoptium Temurin JDK](https://adoptium.net/))
3. **ADB (Android Platform Tools)** in your `PATH` ([Download here](https://developer.android.com/tools/releases/platform-tools))
4. **Android Phone with USB Debugging enabled**:
   - Go to **Settings -> About phone** -> tap **Build number** 7 times.
   - Go to **Settings -> Developer options** -> enable **USB debugging**.
   - Connect your phone via USB and tap **Allow** on the USB debugging prompt.

Verify everything is ready:
```bash
python yt_shorts_remover.py --check
```

---

## Quick Start

### 1. Clone the repository
```bash
git clone https://github.com/SharmaDevanshu089/youtube-shorts-remover.git
cd youtube-shorts-remover
```

### 2. Run the interactive wizard
- **Windows:** Double-click `run.bat` or run:
  ```powershell
  python yt_shorts_remover.py
  ```
- **macOS / Linux:**
  ```bash
  chmod +x run.sh
  ./run.sh
  ```

### 3. Provide a clean stock YouTube `.apk`
When prompted, the script displays the exact YouTube versions supported by the latest ReVanced patches (for example, `20.40.45`).

- Download the matching **standalone `nodpi` `.apk`** from [APKMirror](https://www.apkmirror.com/apk/google-inc/youtube/).
- **Important:** Download the `.apk` file, **not** a `.apkm` / `.xapk` bundle. ReVanced CLI requires a standalone APK.
- If the `.apk` is in your `Downloads` folder, the script will detect it automatically—or you can drag and drop it into the terminal.

---

## Final In-App Settings (Important)

After the patched YouTube app is installed and opened:
1. Sign in with your Google account via **GmsCore**.
2. Go to **Profile -> Settings -> ReVanced -> Shorts**:
   - Enable **Hide Shorts** / **Hide Shorts in feed** / **Hide Shorts in search**
   - Enable **Disable resuming Shorts on startup**
   - *(Optional)* Enable **Open Shorts in regular player**
3. Go to **Settings -> ReVanced -> Navigation**:
   - Enable **Hide Shorts button** to remove the Shorts tab from the bottom navigation bar.

---

## CLI Usage (Non-Interactive / Automation)

You can also run everything with flags:

```bash
# Check Java, ADB, and connected devices
python yt_shorts_remover.py --check

# Patch using the Shorts-Only preset and install via ADB + disable stock YouTube
python yt_shorts_remover.py --apk ~/Downloads/youtube.apk --preset shorts-only --disable-stock

# Patch only (do not install via ADB)
python yt_shorts_remover.py --apk ~/Downloads/youtube.apk --preset shorts-essentials --skip-install

# Re-download latest ReVanced CLI, Patches, and GmsCore
python yt_shorts_remover.py --force-download

# Re-enable the stock YouTube app on your phone
python yt_shorts_remover.py --restore-stock
```

---

## Running Tests

```bash
python -m unittest discover -s tests -v
```

---

## Troubleshooting

- **"Split APK bundle (.apkm / .xapk)" error:** You downloaded an APK bundle instead of a standalone APK. On APKMirror, choose the **APK** variant (typically labeled `nodpi`), not **BUNDLE**.
- **"Phone detected, but USB debugging is NOT authorized":** Unlock your phone screen and tap **Allow USB debugging**.
- **Patching fails with version mismatch:** Check the recommended versions printed by the tool and download that exact stock YouTube version from APKMirror.
- **Want stock YouTube back?** Run `python yt_shorts_remover.py --restore-stock` or choose option `3` in the interactive menu.

---

## Credits & Disclaimer

- Powered by the official [ReVanced](https://revanced.app/) project (`ReVanced/revanced-cli`, `ReVanced/revanced-patches`, `ReVanced/GmsCore`).
- This tool is not affiliated with Google, YouTube, or ReVanced. It simply automates running the official ReVanced CLI locally on your own device.
