import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import yt_shorts_remover as ysr


class TestAdbParsing(unittest.TestCase):
    def test_parse_adb_devices_multiple(self):
        sample = (
            "List of devices attached\n"
            "emulator-5554          device product:sdk model:Pixel_8 device:emu\n"
            "ABC12345               unauthorized usb:1-1\n"
            "\n"
        )
        devices = ysr.parse_adb_devices(sample)
        self.assertEqual(len(devices), 2)
        self.assertEqual(devices[0].serial, "emulator-5554")
        self.assertEqual(devices[0].state, "device")
        self.assertEqual(devices[0].model, "Pixel_8")
        self.assertEqual(devices[1].serial, "ABC12345")
        self.assertEqual(devices[1].state, "unauthorized")

    def test_parse_adb_devices_empty(self):
        self.assertEqual(ysr.parse_adb_devices("List of devices attached\n\n"), [])


class TestVersionParsing(unittest.TestCase):
    def test_parse_compatible_versions(self):
        sample = (
            "INFO: Package name: com.google.android.youtube\n"
            "Most common compatible versions:\n"
            "\t20.40.45 (61 patches)\n"
            "\t20.37.48 (61 patches)\n"
            "\t20.40.45 (duplicate)\n"
        )
        self.assertEqual(ysr.parse_compatible_versions(sample), ["20.40.45", "20.37.48"])

    def test_parse_compatible_versions_empty(self):
        self.assertEqual(ysr.parse_compatible_versions(""), [])


class TestAssetSelection(unittest.TestCase):
    def test_select_cli_asset(self):
        rel = {
            "assets": [
                {"name": "checksums.txt", "browser_download_url": "https://example.com/c.txt"},
                {"name": "revanced-cli-6.0.0-all.jar", "browser_download_url": "https://example.com/cli.jar"},
            ]
        }
        name, url = ysr.select_cli_asset(rel)
        self.assertEqual(name, "revanced-cli-6.0.0-all.jar")
        self.assertEqual(url, "https://example.com/cli.jar")

    def test_select_cli_asset_missing_raises(self):
        with self.assertRaises(RuntimeError):
            ysr.select_cli_asset({"assets": []})

    def test_select_gmscore_asset_standard_vs_huawei(self):
        rel = {
            "assets": [
                {"name": "app.revanced.android.gms-250932004-hw-signed.apk", "browser_download_url": "https://example.com/hw.apk"},
                {"name": "app.revanced.android.gms-250932004-signed.apk", "browser_download_url": "https://example.com/std.apk"},
            ]
        }
        std_name, std_url = ysr.select_gmscore_asset(rel, huawei=False)
        self.assertEqual(std_name, "app.revanced.android.gms-250932004-signed.apk")
        self.assertEqual(std_url, "https://example.com/std.apk")

        hw_name, hw_url = ysr.select_gmscore_asset(rel, huawei=True)
        self.assertEqual(hw_name, "app.revanced.android.gms-250932004-hw-signed.apk")
        self.assertEqual(hw_url, "https://example.com/hw.apk")


class TestApkValidation(unittest.TestCase):
    def test_missing_file(self):
        ok, msg = ysr.validate_apk_file(Path("/nonexistent/youtube.apk"))
        self.assertFalse(ok)
        self.assertIn("not found", msg.lower())

    def test_rejects_split_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "youtube.apkm"
            bundle.write_bytes(b"dummy")
            ok, msg = ysr.validate_apk_file(bundle)
            self.assertFalse(ok)
            self.assertIn("split apk bundle", msg.lower())

    def test_rejects_corrupt_apk(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.apk"
            bad.write_bytes(b"not-a-zip")
            ok, msg = ysr.validate_apk_file(bad)
            self.assertFalse(ok)
            self.assertIn("corrupted", msg.lower())

    def test_rejects_zip_without_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            no_manifest = Path(tmp) / "nomani.apk"
            with zipfile.ZipFile(no_manifest, "w") as zf:
                zf.writestr("classes.dex", b"123")
            ok, msg = ysr.validate_apk_file(no_manifest)
            self.assertFalse(ok)
            self.assertIn("AndroidManifest.xml", msg)

    def test_accepts_valid_apk(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "youtube.apk"
            with zipfile.ZipFile(good, "w") as zf:
                zf.writestr("AndroidManifest.xml", b"<manifest/>")
            ok, msg = ysr.validate_apk_file(good)
            self.assertTrue(ok)
            self.assertEqual(msg, "OK")

    def test_find_candidate_apks_filters_revanced(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "com.google.android.youtube_20.40.45.apk").write_bytes(b"1")
            (d / "youtube-revanced.apk").write_bytes(b"2")
            (d / "gmscore.apk").write_bytes(b"3")
            found = ysr.find_candidate_apks([d])
            self.assertEqual(len(found), 1)
            self.assertEqual(found[0].name, "com.google.android.youtube_20.40.45.apk")


class TestPatchCommandBuilder(unittest.TestCase):
    def test_shorts_only_exclusive(self):
        cmd = ysr.build_patch_command(
            cli_path=Path("cli.jar"),
            patches_path=Path("patches.rvp"),
            input_apk=Path("yt.apk"),
            output_apk=Path("out.apk"),
            keystore_path=Path("out.keystore"),
            preset_key="shorts-only",
        )
        self.assertIn("--exclusive", cmd)
        self.assertIn("Hide Shorts components", cmd)
        self.assertIn("GmsCore support", cmd)
        self.assertNotIn("Hide ads", cmd)
        self.assertEqual(cmd[-1], "yt.apk")

    def test_all_defaults_not_exclusive(self):
        cmd = ysr.build_patch_command(
            cli_path=Path("cli.jar"),
            patches_path=Path("patches.rvp"),
            input_apk=Path("yt.apk"),
            output_apk=Path("out.apk"),
            keystore_path=Path("out.keystore"),
            preset_key="all-defaults",
            force=True,
        )
        self.assertNotIn("--exclusive", cmd)
        self.assertIn("-f", cmd)
        self.assertIn("-b", cmd)

    def test_invalid_preset_raises(self):
        with self.assertRaises(ValueError):
            ysr.build_patch_command(
                cli_path=Path("cli.jar"),
                patches_path=Path("patches.rvp"),
                input_apk=Path("yt.apk"),
                output_apk=Path("out.apk"),
                keystore_path=Path("out.keystore"),
                preset_key="nonexistent",
            )


class TestCliEntrypoints(unittest.TestCase):
    def test_check_flag(self):
        with mock.patch("yt_shorts_remover.check_tool", return_value="/usr/bin/tool"), mock.patch(
            "yt_shorts_remover.get_adb_devices", return_value=[]
        ):
            rc = ysr.main(["--check", "--no-color"])
            self.assertEqual(rc, 0)

    def test_restore_stock_no_device(self):
        with mock.patch("yt_shorts_remover.check_tool", return_value="/usr/bin/adb"), mock.patch(
            "yt_shorts_remover.get_adb_devices", return_value=[]
        ):
            rc = ysr.main(["--restore-stock", "--no-color"])
            self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
