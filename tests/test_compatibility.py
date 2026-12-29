from __future__ import annotations

import unittest
from pathlib import Path

from media_dl.compatibility import (
    is_remux_compatible,
    normalize_acodec,
    normalize_container,
    normalize_vcodec,
    valid_containers,
)
from media_dl.config import get_profile, load_profiles


class CompatibilityTests(unittest.TestCase):
    def test_codec_normalization(self) -> None:
        self.assertEqual(normalize_vcodec("vp09.00.51.08"), "vp9")
        self.assertEqual(normalize_vcodec("av01.0.12M.08"), "av1")
        self.assertEqual(normalize_vcodec("avc1.64002a"), "h264")
        self.assertEqual(normalize_vcodec("hvc1.1.6.L150"), "hevc")
        self.assertIsNone(normalize_vcodec("none"))

        self.assertEqual(normalize_acodec("mp4a.40.2"), "aac")
        self.assertEqual(normalize_acodec("opus"), "opus")
        self.assertEqual(normalize_acodec("flac"), "flac")
        self.assertIsNone(normalize_acodec("none"))

    def test_container_alias(self) -> None:
        self.assertEqual(normalize_container("matroska"), "mkv")
        self.assertEqual(normalize_container(".MP4"), "mp4")

    def test_avi_never_selected(self) -> None:
        cands = valid_containers("vp9", "aac", ("mp4", "mov", "mkv"), allow_opus_in_mkv=False)
        self.assertEqual(cands, ("mp4", "mkv"))
        self.assertNotIn("avi", cands)

    def test_opus_in_mkv_respects_flag(self) -> None:
        self.assertFalse(is_remux_compatible("vp9", "opus", "mkv", allow_opus_in_mkv=False))
        self.assertTrue(is_remux_compatible("vp9", "opus", "mkv", allow_opus_in_mkv=True))
        self.assertTrue(is_remux_compatible("vp9", "opus", "mp4", allow_opus_in_mkv=False))

    def test_hevc_and_av1_valid(self) -> None:
        # Previously broken in ffmpeg_compatibility.json due to x265 stderr banner check.
        self.assertTrue(is_remux_compatible("hevc", "aac", "mp4"))
        self.assertTrue(is_remux_compatible("hevc", "aac", "mkv"))
        self.assertTrue(is_remux_compatible("av1", "aac", "mp4"))
        self.assertTrue(is_remux_compatible("av1", "opus", "mkv", allow_opus_in_mkv=True))

    def test_load_repo_profiles_toml(self) -> None:
        toml_path = Path(__file__).resolve().parents[1] / "config" / "profiles.toml"
        default_name, profiles = load_profiles(toml_path)
        self.assertEqual(default_name, "resolve_win")
        self.assertIn("resolve_win", profiles)
        self.assertIn("resolve_h264", profiles)
        self.assertIn("original", profiles)
        self.assertIn("audio", profiles)
        self.assertNotIn("avi", get_profile("resolve_win", config_path=toml_path).containers)


if __name__ == "__main__":
    unittest.main()
