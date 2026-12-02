#!/usr/bin/env python3
"""
YouTube Shorts Remover (ReVanced Automated Patcher & ADB Installer)

Interactive & scriptable CLI that downloads official ReVanced CLI, Patches,
and GmsCore, patches a clean stock YouTube APK to remove Shorts (with optional
ad-blocking/SponsorBlock presets), installs everything on a non-rooted Android
device via ADB, and optionally disables the stock YouTube app.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

APP_NAME = "YouTube Shorts Remover"
APP_VERSION = "1.0.0"

YOUTUBE_PACKAGE = "com.google.android.youtube"
REVANCED_YOUTUBE_PACKAGE = "app.revanced.android.youtube"
GMSCORE_PACKAGE = "app.revanced.android.gms"

REVANCED_CLI_API = "https://api.github.com/repos/ReVanced/revanced-cli/releases/latest"
REVANCED_GMSCORE_API = "https://api.github.com/repos/ReVanced/GmsCore/releases/latest"
REVANCED_PATCHES_API = "https://api.revanced.app/v5/patches"
REVANCED_PATCHES_FALLBACK_URL = "https://api.revanced.app/v5/patches.rvp"

USER_AGENT = "youtube-shorts-remover/1.0"

SHORTS_CORE_PATCHES = [
    "GmsCore support",
    "Hide Shorts components",
    "Navigation bar",
    "Disable resuming Shorts on startup",
    "Open Shorts in regular player",
    "Spoof video streams",
]

ESSENTIALS_EXTRA_PATCHES = [
    "Hide ads",
    "Video ads",
    "SponsorBlock",
    "Return YouTube Dislike",
    "Remove background playback restrictions",
    "Theme",
]

PRESETS: Dict[str, Dict[str, object]] = {
    "shorts-only": {
        "label": "Shorts-Only (Minimal)",
        "description": "Removes Shorts shelf, Shorts tab, and Shorts startup resume. Keeps everything else stock.",
        "exclusive": True,
        "patches": list(SHORTS_CORE_PATCHES),
    },
    "shorts-essentials": {
        "label": "Shorts + Ad-Free & Essentials (Recommended)",
        "description": "Removes Shorts + blocks ads, adds SponsorBlock, Return YouTube Dislike, background play, and AMOLED dark theme.",
        "exclusive": True,
        "patches": list(SHORTS_CORE_PATCHES) + list(ESSENTIALS_EXTRA_PATCHES),
    },
    "all-defaults": {
        "label": "All Default ReVanced Patches",
        "description": "Applies every default-enabled YouTube patch in patches.rvp (includes Shorts removal, ads, SponsorBlock, UI tweaks).",
        "exclusive": False,
        "patches": [],
    },
}


def enable_windows_ansi() -> None:
    if os.name == "nt":
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
            mode = ctypes.c_uint32()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                kernel32.SetConsoleMode(handle, mode.value | 0x0004)
        except Exception:
            pass


class Colors:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    RED = "\033[91m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    CYAN = "\033[96m"

    @classmethod
    def disable(cls) -> None:
        for attr in ("RESET", "BOLD", "DIM", "RED", "GREEN", "YELLOW", "BLUE", "CYAN"):
            setattr(cls, attr, "")


def cprint(msg: str = "", color: str = "", bold: bool = False) -> None:
    prefix = (Colors.BOLD if bold else "") + color
    suffix = Colors.RESET if prefix else ""
    print(f"{prefix}{msg}{suffix}")


def info(msg: str) -> None:
    cprint(f"[*] {msg}", Colors.CYAN)


def success(msg: str) -> None:
    cprint(f"[+] {msg}", Colors.GREEN)


def warn(msg: str) -> None:
    cprint(f"[!] {msg}", Colors.YELLOW)


def error(msg: str) -> None:
    cprint(f"[-] {msg}", Colors.RED)


@dataclass
class AdbDevice:
    serial: str
    state: str
    model: str = ""
    abi: str = ""
    manufacturer: str = ""


def run_cmd(
    cmd: Sequence[str],
    capture: bool = True,
    check: bool = False,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        list(cmd),
        capture_output=capture,
        text=True,
        check=check,
    )


def check_tool(name: str) -> Optional[str]:
    return shutil.which(name)


def parse_adb_devices(output: str) -> List[AdbDevice]:
    devices: List[AdbDevice] = []
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("List of devices"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        model = ""
        for token in parts[2:]:
            if token.startswith("model:"):
                model = token.split(":", 1)[1]
                break
        devices.append(AdbDevice(serial=serial, state=state, model=model))
    return devices


def get_adb_devices() -> List[AdbDevice]:
    res = run_cmd(["adb", "devices", "-l"])
    if res.returncode != 0:
        return []
    devices = parse_adb_devices(res.stdout)
    for dev in devices:
        if dev.state == "device":
            abi_res = run_cmd(["adb", "-s", dev.serial, "shell", "getprop", "ro.product.cpu.abi"])
            if abi_res.returncode == 0:
                dev.abi = abi_res.stdout.strip()
            mfg_res = run_cmd(["adb", "-s", dev.serial, "shell", "getprop", "ro.product.manufacturer"])
            if mfg_res.returncode == 0:
                dev.manufacturer = mfg_res.stdout.strip()
    return devices


def is_package_installed(serial: str, package_name: str) -> bool:
    res = run_cmd(["adb", "-s", serial, "shell", "pm", "list", "packages", package_name])
    if res.returncode != 0:
        return False
    return f"package:{package_name}" in res.stdout.splitlines()


def http_get_json(url: str, timeout: int = 20) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def select_cli_asset(release_json: dict) -> Tuple[str, str]:
    for asset in release_json.get("assets", []):
        name = asset.get("name", "")
        if name.endswith(".jar"):
            return name, asset["browser_download_url"]
    raise RuntimeError("Could not find a .jar asset in ReVanced/revanced-cli latest release.")


def select_gmscore_asset(release_json: dict, huawei: bool = False) -> Tuple[str, str]:
    assets = release_json.get("assets", [])
    for asset in assets:
        name = asset.get("name", "")
        if not name.endswith(".apk"):
            continue
        is_hw = "-hw-" in name.lower()
        if huawei and is_hw:
            return name, asset["browser_download_url"]
        if not huawei and not is_hw:
            return name, asset["browser_download_url"]
    for asset in assets:
        if asset.get("name", "").endswith(".apk"):
            return asset["name"], asset["browser_download_url"]
    raise RuntimeError("Could not find an .apk asset in ReVanced/GmsCore latest release.")


def download_file(url: str, dest: Path, label: str) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_dest = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    info(f"Downloading {label}...")
    with urllib.request.urlopen(req, timeout=60) as resp, open(tmp_dest, "wb") as out:
        total = resp.headers.get("Content-Length")
        total_bytes = int(total) if total and total.isdigit() else 0
        downloaded = 0
        chunk_size = 1024 * 128
        while True:
            chunk = resp.read(chunk_size)
            if not chunk:
                break
            out.write(chunk)
            downloaded += len(chunk)
            if total_bytes > 0:
                pct = min(100, int(downloaded * 100 / total_bytes))
                mb_done = downloaded / (1024 * 1024)
                mb_total = total_bytes / (1024 * 1024)
                print(
                    f"\r    {pct:3d}% ({mb_done:.1f} / {mb_total:.1f} MB)",
                    end="",
                    flush=True,
                )
        if total_bytes > 0:
            print()
    tmp_dest.replace(dest)
    success(f"Saved {dest.name}")


def ensure_revanced_artifacts(
    workspace: Path,
    force_download: bool = False,
    huawei_gmscore: bool = False,
) -> Tuple[Path, Path, Path]:
    cli_path = workspace / "revanced-cli.jar"
    patches_path = workspace / "patches.rvp"
    gmscore_path = workspace / "gmscore.apk"

    if force_download or not cli_path.exists():
        cli_release = http_get_json(REVANCED_CLI_API)
        cli_name, cli_url = select_cli_asset(cli_release)
        download_file(cli_url, cli_path, f"ReVanced CLI ({cli_name})")
    else:
        info(f"Using cached {cli_path.name}")

    if force_download or not patches_path.exists():
        try:
            patches_meta = http_get_json(REVANCED_PATCHES_API)
            patches_url = patches_meta.get("download_url", REVANCED_PATCHES_FALLBACK_URL)
            patches_ver = patches_meta.get("version", "latest")
        except Exception:
            patches_url = REVANCED_PATCHES_FALLBACK_URL
            patches_ver = "latest"
        download_file(patches_url, patches_path, f"ReVanced Patches ({patches_ver})")
    else:
        info(f"Using cached {patches_path.name}")

    if force_download or not gmscore_path.exists():
        gms_release = http_get_json(REVANCED_GMSCORE_API)
        gms_name, gms_url = select_gmscore_asset(gms_release, huawei=huawei_gmscore)
        download_file(gms_url, gmscore_path, f"ReVanced GmsCore ({gms_name})")
    else:
        info(f"Using cached {gmscore_path.name}")

    return cli_path, patches_path, gmscore_path


def parse_compatible_versions(output: str) -> List[str]:
    versions: List[str] = []
    for line in output.splitlines():
        m = re.match(r"^\s*(\d+\.\d+\.\d+)\b", line)
        if m:
            ver = m.group(1)
            if ver not in versions:
                versions.append(ver)
    return versions


def get_compatible_youtube_versions(cli_path: Path, patches_path: Path) -> List[str]:
    res = run_cmd(
        [
            "java",
            "-jar",
            str(cli_path),
            "list-versions",
            "-p",
            str(patches_path),
            "-b",
            "-f",
            YOUTUBE_PACKAGE,
        ]
    )
    if res.returncode != 0:
        return []
    return parse_compatible_versions(res.stdout + "\n" + res.stderr)


def validate_apk_file(apk_path: Path) -> Tuple[bool, str]:
    if not apk_path.exists():
        return False, f"File not found: {apk_path}"
    if not apk_path.is_file():
        return False, f"Not a file: {apk_path}"
    suffix = apk_path.suffix.lower()
    if suffix in {".apkm", ".xapk", ".apks", ".zip"}:
        return (
            False,
            f"'{apk_path.name}' is a split APK bundle ({suffix}). "
            "ReVanced CLI requires a standalone universal/nodpi '.apk' file (not a bundle).",
        )
    if suffix != ".apk":
        return False, f"Expected an .apk file, got '{apk_path.suffix or '(no extension)'}'."
    try:
        with zipfile.ZipFile(apk_path, "r") as zf:
            names = set(zf.namelist())
            if "AndroidManifest.xml" not in names:
                return False, f"'{apk_path.name}' is missing AndroidManifest.xml (not a valid APK)."
    except zipfile.BadZipFile:
        return False, f"'{apk_path.name}' is corrupted or not a valid APK archive."
    return True, "OK"


def find_candidate_apks(search_dirs: Sequence[Path]) -> List[Path]:
    found: List[Path] = []
    seen = set()
    for d in search_dirs:
        if not d.exists() or not d.is_dir():
            continue
        for p in sorted(d.glob("*.apk"), key=lambda x: x.stat().st_mtime, reverse=True):
            name_low = p.name.lower()
            if "youtube" in name_low and "revanced" not in name_low and "gmscore" not in name_low:
                resolved = p.resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    found.append(resolved)
    return found


def build_patch_command(
    cli_path: Path,
    patches_path: Path,
    input_apk: Path,
    output_apk: Path,
    keystore_path: Path,
    preset_key: str,
    extra_enable: Sequence[str] = (),
    extra_disable: Sequence[str] = (),
    force: bool = False,
) -> List[str]:
    if preset_key not in PRESETS:
        raise ValueError(f"Unknown preset: {preset_key}")
    preset = PRESETS[preset_key]
    cmd = [
        "java",
        "-jar",
        str(cli_path),
        "patch",
        "-p",
        str(patches_path),
        "-b",
        "--keystore",
        str(keystore_path),
        "-o",
        str(output_apk),
        "--purge",
    ]
    if force:
        cmd.append("-f")
    if preset["exclusive"]:
        cmd.append("--exclusive")
        for patch_name in preset["patches"]:  # type: ignore[union-attr]
            cmd.extend(["-e", str(patch_name)])
    for patch_name in extra_enable:
        cmd.extend(["-e", patch_name])
    for patch_name in extra_disable:
        cmd.extend(["-d", patch_name])
    cmd.append(str(input_apk))
    return cmd


def install_apk_adb(serial: str, apk_path: Path, label: str) -> bool:
    info(f"Installing {label} onto device {serial}...")
    res = run_cmd(["adb", "-s", serial, "install", "-r", str(apk_path)], capture=False)
    if res.returncode == 0:
        success(f"Installed {label}")
        return True
    error(f"Failed to install {label} (exit code {res.returncode}).")
    return False


def disable_stock_youtube(serial: str) -> bool:
    info(f"Disabling stock YouTube ({YOUTUBE_PACKAGE}) for user 0...")
    res = run_cmd(["adb", "-s", serial, "shell", "pm", "disable-user", "--user", "0", YOUTUBE_PACKAGE])
    if res.returncode == 0:
        success("Stock YouTube disabled! YouTube links will now open in your patched app.")
        return True
    error(f"Could not disable stock YouTube: {res.stderr.strip() or res.stdout.strip()}")
    return False


def restore_stock_youtube(serial: str) -> bool:
    info(f"Re-enabling stock YouTube ({YOUTUBE_PACKAGE})...")
    res = run_cmd(["adb", "-s", serial, "shell", "pm", "enable", YOUTUBE_PACKAGE])
    if res.returncode == 0:
        success("Stock YouTube re-enabled!")
        return True
    error(f"Could not re-enable stock YouTube: {res.stderr.strip() or res.stdout.strip()}")
    return False


def launch_patched_youtube(serial: str) -> None:
    run_cmd(
        [
            "adb",
            "-s",
            serial,
            "shell",
            "monkey",
            "-p",
            REVANCED_YOUTUBE_PACKAGE,
            "-c",
            "android.intent.category.LAUNCHER",
            "1",
        ]
    )


def print_banner() -> None:
    cprint("=" * 64, Colors.CYAN, bold=True)
    cprint(f"  {APP_NAME} v{APP_VERSION}", Colors.CYAN, bold=True)
    cprint("  Non-Root ReVanced Patcher & ADB Installer", Colors.DIM)
    cprint("=" * 64, Colors.CYAN, bold=True)


def print_inapp_checklist() -> None:
    print()
    cprint("Final In-App Setup (in the patched YouTube app):", Colors.YELLOW, bold=True)
    print("  1. Open the patched YouTube app and sign in via GmsCore.")
    print("  2. Tap Profile -> Settings -> ReVanced -> Shorts:")
    print("     - Enable 'Hide Shorts' / 'Hide Shorts in feed' / 'Hide Shorts in search'")
    print("     - Enable 'Disable resuming Shorts on startup'")
    print("     - Optionally enable 'Open Shorts in regular player'")
    print("  3. Tap Settings -> ReVanced -> Navigation:")
    print("     - Enable 'Hide Shorts button' to remove the Shorts tab from the bottom bar.")
    print()


def prompt_yes_no(question: str, default: bool = True) -> bool:
    suffix = "[Y/n]" if default else "[y/N]"
    while True:
        ans = input(f"{question} {suffix}: ").strip().lower()
        if not ans:
            return default
        if ans in {"y", "yes"}:
            return True
        if ans in {"n", "no"}:
            return False
        print("Please enter 'y' or 'n'.")


def choose_device_interactive(devices: List[AdbDevice]) -> Optional[AdbDevice]:
    ready = [d for d in devices if d.state == "device"]
    unauthorized = [d for d in devices if d.state == "unauthorized"]
    if unauthorized and not ready:
        warn("Phone detected, but USB debugging is NOT authorized yet.")
        warn("Check your phone screen and tap 'Allow USB debugging'.")
        return None
    if not ready:
        return None
    if len(ready) == 1:
        dev = ready[0]
        info(f"Connected device: {dev.model or dev.serial} ({dev.serial}) [{dev.abi or 'unknown ABI'}]")
        return dev
    print("\nMultiple ADB devices found:")
    for idx, dev in enumerate(ready, start=1):
        print(f"  {idx}. {dev.model or dev.serial} ({dev.serial}) [{dev.abi}]")
    while True:
        choice = input("Select device number: ").strip()
        if choice.isdigit() and 1 <= int(choice) <= len(ready):
            return ready[int(choice) - 1]
        print("Invalid selection.")


def choose_apk_interactive(workspace: Path, recommended_versions: List[str]) -> Path:
    print()
    if recommended_versions:
        cprint("Recommended YouTube APK versions for current patches:", Colors.GREEN, bold=True)
        for v in recommended_versions[:6]:
            print(f"  - {v}")
        print(
            f"\nDownload the standalone 'nodpi' .apk (NOT .apkm bundle) for e.g. "
            f"{recommended_versions[0]} from APKMirror."
        )
    else:
        warn("Could not auto-detect compatible YouTube versions; use a recent APKMirror nodpi .apk.")

    candidates = find_candidate_apks([workspace, Path.home() / "Downloads", Path.cwd()])
    if candidates:
        print("\nFound stock YouTube APK(s):")
        for idx, p in enumerate(candidates, start=1):
            size_mb = p.stat().st_size / (1024 * 1024)
            print(f"  {idx}. {p} ({size_mb:.1f} MB)")
        print("  0. Enter a different path")
        while True:
            sel = input("Choose APK [1]: ").strip() or "1"
            if sel == "0":
                break
            if sel.isdigit() and 1 <= int(sel) <= len(candidates):
                ok, msg = validate_apk_file(candidates[int(sel) - 1])
                if ok:
                    return candidates[int(sel) - 1]
                error(msg)

    while True:
        raw = input("\nDrag & drop or paste path to stock YouTube .apk: ").strip().strip("\"'")
        if not raw:
            continue
        p = Path(raw).expanduser()
        ok, msg = validate_apk_file(p)
        if ok:
            return p.resolve()
        error(msg)


def choose_preset_interactive() -> str:
    keys = list(PRESETS.keys())
    print("\nChoose patching preset:")
    for idx, k in enumerate(keys, start=1):
        p = PRESETS[k]
        cprint(f"  {idx}. {p['label']}", Colors.BOLD)
        print(f"     {p['description']}")
    while True:
        choice = input("Select preset [2]: ").strip() or "2"
        if choice.isdigit() and 1 <= int(choice) <= len(keys):
            return keys[int(choice) - 1]
        print("Invalid selection.")


def run_preflight() -> bool:
    ok = True
    java_path = check_tool("java")
    adb_path = check_tool("adb")
    if java_path:
        success(f"Java found: {java_path}")
    else:
        error("Java not found in PATH. Install JDK 11+ (e.g. Eclipse Adoptium Temurin).")
        ok = False
    if adb_path:
        success(f"ADB found: {adb_path}")
    else:
        error("ADB not found in PATH. Install Android Platform Tools.")
        ok = False
    return ok


def interactive_wizard(workspace: Path, force_download: bool = False) -> int:
    print_banner()
    if not run_preflight():
        return 1

    print("\nWhat would you like to do?")
    print("  1. Patch YouTube (remove Shorts) & install to Android phone via ADB")
    print("  2. Check connected ADB device & YouTube/GmsCore status")
    print("  3. Re-enable stock YouTube on connected phone")
    print("  4. Clean cached ReVanced downloads in workspace/")
    print("  5. Exit")

    action = input("\nSelect option [1]: ").strip() or "1"

    if action == "5":
        return 0

    if action == "4":
        if workspace.exists():
            shutil.rmtree(workspace)
            success(f"Removed {workspace}")
        else:
            info("Workspace is already clean.")
        return 0

    devices = get_adb_devices()
    dev = choose_device_interactive(devices)

    if action == "2":
        if not dev:
            warn("No authorized ADB device connected.")
            return 1
        gms_ok = is_package_installed(dev.serial, GMSCORE_PACKAGE)
        rv_ok = is_package_installed(dev.serial, REVANCED_YOUTUBE_PACKAGE)
        stock_ok = is_package_installed(dev.serial, YOUTUBE_PACKAGE)
        print(f"\nDevice: {dev.model or dev.serial} ({dev.serial}), ABI: {dev.abi}")
        print(f"  GmsCore ({GMSCORE_PACKAGE}): {'Installed' if gms_ok else 'Not installed'}")
        print(f"  ReVanced YouTube ({REVANCED_YOUTUBE_PACKAGE}): {'Installed' if rv_ok else 'Not installed'}")
        print(f"  Stock YouTube ({YOUTUBE_PACKAGE}): {'Present' if stock_ok else 'Not found'}")
        return 0

    if action == "3":
        if not dev:
            error("Connect an authorized Android phone via USB debugging first.")
            return 1
        return 0 if restore_stock_youtube(dev.serial) else 1

    if action != "1":
        error("Invalid option.")
        return 1

    is_huawei = bool(dev and "huawei" in dev.manufacturer.lower())
    cli_path, patches_path, gmscore_path = ensure_revanced_artifacts(
        workspace=workspace,
        force_download=force_download,
        huawei_gmscore=is_huawei,
    )

    versions = get_compatible_youtube_versions(cli_path, patches_path)
    input_apk = choose_apk_interactive(workspace, versions)
    preset_key = choose_preset_interactive()

    output_apk = workspace / "youtube-revanced.apk"
    keystore_path = workspace / "youtube-revanced.keystore"

    cmd = build_patch_command(
        cli_path=cli_path,
        patches_path=patches_path,
        input_apk=input_apk,
        output_apk=output_apk,
        keystore_path=keystore_path,
        preset_key=preset_key,
    )

    info("Running ReVanced CLI patcher (this takes ~1-2 minutes)...")
    patch_res = run_cmd(cmd, capture=False)
    if patch_res.returncode != 0 or not output_apk.exists():
        error("Patching failed. Check the output above (verify APK version matches recommended versions).")
        return 1
    success(f"Patched APK created: {output_apk}")

    if not dev:
        devices = get_adb_devices()
        dev = choose_device_interactive(devices)

    if not dev:
        warn("No authorized ADB device connected. Skipping installation.")
        info(f"You can manually copy/install: {gmscore_path} and {output_apk}")
        return 0

    if prompt_yes_no("Install ReVanced GmsCore & patched YouTube onto your phone now?", default=True):
        if not install_apk_adb(dev.serial, gmscore_path, "ReVanced GmsCore"):
            return 1
        if not install_apk_adb(dev.serial, output_apk, "Patched YouTube"):
            return 1

        if prompt_yes_no("Disable stock YouTube app so links open in the patched app?", default=True):
            disable_stock_youtube(dev.serial)

        if prompt_yes_no("Launch patched YouTube on your phone now?", default=True):
            launch_patched_youtube(dev.serial)

        print_inapp_checklist()

    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Automated ReVanced YouTube Shorts Remover & ADB Installer (non-root)."
    )
    parser.add_argument(
        "--workspace",
        type=Path,
        default=Path(__file__).resolve().parent / "workspace",
        help="Directory for downloaded ReVanced tools and patched APK (default: ./workspace)",
    )
    parser.add_argument("--apk", type=Path, help="Path to stock YouTube .apk (runs non-interactively)")
    parser.add_argument(
        "--preset",
        choices=list(PRESETS.keys()),
        default="shorts-essentials",
        help="Patch preset to apply (default: shorts-essentials)",
    )
    parser.add_argument("--device", help="ADB device serial to target")
    parser.add_argument("--skip-install", action="store_true", help="Patch only, do not install via ADB")
    parser.add_argument("--disable-stock", action="store_true", help="Disable stock YouTube via ADB after install")
    parser.add_argument("--restore-stock", action="store_true", help="Re-enable stock YouTube via ADB and exit")
    parser.add_argument("--force-download", action="store_true", help="Re-download ReVanced CLI, Patches, and GmsCore")
    parser.add_argument("--force-patch", action="store_true", help="Pass -f to revanced-cli to ignore version checks")
    parser.add_argument("--check", action="store_true", help="Check prerequisites and ADB devices, then exit")
    parser.add_argument("--no-color", action="store_true", help="Disable ANSI colors")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    enable_windows_ansi()
    args = build_arg_parser().parse_args(argv)
    if args.no_color or not sys.stdout.isatty():
        Colors.disable()

    if args.check:
        ok = run_preflight()
        devices = get_adb_devices()
        if devices:
            for d in devices:
                info(f"ADB device: {d.serial} state={d.state} model={d.model} abi={d.abi}")
        else:
            warn("No ADB devices detected.")
        return 0 if ok else 1

    if args.restore_stock:
        if not check_tool("adb"):
            error("ADB not found in PATH.")
            return 1
        serial = args.device
        if not serial:
            ready = [d for d in get_adb_devices() if d.state == "device"]
            if not ready:
                error("No authorized ADB device connected.")
                return 1
            serial = ready[0].serial
        return 0 if restore_stock_youtube(serial) else 1

    if args.apk:
        if not run_preflight():
            return 1
        apk_path = args.apk.expanduser().resolve()
        ok, msg = validate_apk_file(apk_path)
        if not ok:
            error(msg)
            return 1
        cli_path, patches_path, gmscore_path = ensure_revanced_artifacts(
            workspace=args.workspace,
            force_download=args.force_download,
        )
        output_apk = args.workspace / "youtube-revanced.apk"
        keystore_path = args.workspace / "youtube-revanced.keystore"
        cmd = build_patch_command(
            cli_path=cli_path,
            patches_path=patches_path,
            input_apk=apk_path,
            output_apk=output_apk,
            keystore_path=keystore_path,
            preset_key=args.preset,
            force=args.force_patch,
        )
        info("Patching APK...")
        res = run_cmd(cmd, capture=False)
        if res.returncode != 0 or not output_apk.exists():
            error("Patching failed.")
            return 1
        success(f"Patched APK saved to {output_apk}")

        if not args.skip_install:
            serial = args.device
            if not serial:
                ready = [d for d in get_adb_devices() if d.state == "device"]
                if not ready:
                    error("No authorized ADB device connected. Use --skip-install to patch only.")
                    return 1
                serial = ready[0].serial
            if not install_apk_adb(serial, gmscore_path, "ReVanced GmsCore"):
                return 1
            if not install_apk_adb(serial, output_apk, "Patched YouTube"):
                return 1
            if args.disable_stock:
                disable_stock_youtube(serial)
            print_inapp_checklist()
        return 0

    return interactive_wizard(workspace=args.workspace, force_download=args.force_download)


if __name__ == "__main__":
    raise SystemExit(main())
