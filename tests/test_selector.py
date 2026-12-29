from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from media_dl.config import get_profile
from media_dl.downloader import _load_archive_ids, run_downloads
from media_dl.selector import select_plan


def _sample_4k_youtube_info() -> dict:
    return {
        "id": "QQPUbpiKQAQ",
        "title": "EL MENOR vs GADIEL",
        "webpage_url": "https://www.youtube.com/watch?v=QQPUbpiKQAQ",
        "language": "es",
        "formats": [
            {
                "format_id": "625",
                "ext": "mp4",
                "vcodec": "vp09.00.50.08",
                "acodec": "none",
                "height": 2160,
                "fps": 24,
                "vbr": 16000,
            },
            {
                "format_id": "137",
                "ext": "mp4",
                "vcodec": "avc1.640028",
                "acodec": "none",
                "height": 1080,
                "fps": 24,
                "vbr": 4500,
            },
            {
                "format_id": "140-drc",
                "ext": "m4a",
                "vcodec": "none",
                "acodec": "mp4a.40.2",
                "abr": 129,
                "asr": 44100,
                "language": "es",
                "format_note": "medium, DRC",
            },
            {
                "format_id": "140",
                "ext": "m4a",
                "vcodec": "none",
                "acodec": "mp4a.40.2",
                "abr": 129,
                "asr": 44100,
                "language": "es",
                "format_note": "medium",
            },
            {
                "format_id": "251",
                "ext": "webm",
                "vcodec": "none",
                "acodec": "opus",
                "abr": 160,
                "asr": 48000,
                "language": "es",
                "format_note": "medium",
            },
            {
                "format_id": "140-dub",
                "ext": "m4a",
                "vcodec": "none",
                "acodec": "mp4a.40.2",
                "abr": 129,
                "asr": 44100,
                "language": "en",
                "format_note": "English dubbed",
            },
        ],
    }


class SelectorTests(unittest.TestCase):
    def test_prefers_non_drc_aac_and_mp4_for_resolve_win(self) -> None:
        info = _sample_4k_youtube_info()
        plan = select_plan(info, get_profile("resolve_win"))
        self.assertIsNotNone(plan)
        assert plan is not None
        self.assertEqual(plan.video_format["format_id"], "625")
        self.assertEqual(plan.audio_format["format_id"], "140")
        self.assertEqual(plan.primary_ext, "mp4")
        self.assertNotIn("avi", plan.containers)
        self.assertTrue(plan.format_selector.startswith("625+140/"))

    def test_resolve_h264_prefers_avc_over_vp9(self) -> None:
        info = _sample_4k_youtube_info()
        plan = select_plan(info, get_profile("resolve_h264"))
        self.assertIsNotNone(plan)
        assert plan is not None
        self.assertEqual(plan.video_format["format_id"], "137")
        self.assertEqual(plan.audio_format["format_id"], "140")
        self.assertEqual(plan.containers, ("mp4", "mov"))

    def test_original_profile_picks_opus_and_mkv(self) -> None:
        info = _sample_4k_youtube_info()
        plan = select_plan(info, get_profile("original"))
        self.assertIsNotNone(plan)
        assert plan is not None
        self.assertEqual(plan.video_format["format_id"], "625")
        self.assertEqual(plan.audio_format["format_id"], "251")
        self.assertEqual(plan.primary_ext, "mkv")

    def test_audio_only_mode(self) -> None:
        info = _sample_4k_youtube_info()
        plan = select_plan(info, get_profile("audio"))
        self.assertIsNotNone(plan)
        assert plan is not None
        self.assertTrue(plan.audio_only)
        self.assertIsNone(plan.video_format)
        self.assertEqual(plan.audio_format["format_id"], "140")
        self.assertEqual(plan.primary_ext, "m4a")

    def test_max_height_cap(self) -> None:
        info = _sample_4k_youtube_info()
        plan = select_plan(info, get_profile("resolve_win"), max_height=1080)
        self.assertIsNotNone(plan)
        assert plan is not None
        self.assertEqual(plan.video_format["format_id"], "137")

    def test_strict_original_audio_rejects_wrong_language(self) -> None:
        info = {
            "id": "abc",
            "title": "Test",
            "language": "es",
            "formats": [
                {"format_id": "137", "ext": "mp4", "vcodec": "avc1", "acodec": "none", "height": 1080},
                {"format_id": "140", "ext": "m4a", "vcodec": "none", "acodec": "mp4a.40.2", "language": "en"},
            ],
        }
        self.assertIsNone(select_plan(info, get_profile("resolve_win")))
        self.assertIsNotNone(select_plan(info, get_profile("original")))


class ArchiveAndErrorTests(unittest.TestCase):
    def test_load_archive_ids(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            arch = Path(tmp) / "archive.txt"
            arch.write_text("youtube QQPUbpiKQAQ\nyoutube xyz123\n\n", encoding="utf-8")
            self.assertEqual(_load_archive_ids(arch), {"QQPUbpiKQAQ", "xyz123"})

    def test_network_403_fails_cleanly_without_container_fallback(self) -> None:
        from yt_dlp.utils import DownloadError

        info = _sample_4k_youtube_info()
        fake_ydl = MagicMock()
        fake_ydl.__enter__.return_value = fake_ydl
        fake_ydl.__exit__.return_value = False
        fake_ydl.extract_info.return_value = info
        fake_ydl.process_ie_result.side_effect = DownloadError("HTTP Error 403: Forbidden")

        with patch("yt_dlp.YoutubeDL", return_value=fake_ydl):
            results = run_downloads(
                [info["webpage_url"]],
                get_profile("resolve_win"),
                outdir=tempfile.gettempdir(),
            )

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, "failed")
        self.assertIn("403", results[0].message)
        # Single extraction + single process_ie_result attempt (no retry loop over containers!).
        self.assertEqual(fake_ydl.process_ie_result.call_count, 1)


if __name__ == "__main__":
    unittest.main()
