"""Core immutable data models (slots=True for low memory overhead)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

OriginalAudioMode = Literal["strict", "prefer", "off"]
ResultStatus = Literal["downloaded", "skipped", "planned", "failed"]


@dataclass(frozen=True, slots=True)
class Profile:
    """Download and container compatibility policy."""

    name: str
    description: str
    containers: tuple[str, ...]
    preferred_video_codecs: tuple[str, ...] = ()
    preferred_audio_codecs: tuple[str, ...] = ()
    allow_opus: bool = True
    allow_opus_in_mkv: bool = False
    avoid_drc: bool = True
    original_audio: OriginalAudioMode = "strict"
    audio_only: bool = False


@dataclass(frozen=True, slots=True)
class DownloadPlan:
    """Resolved format selection and ordered container candidates for one item."""

    url: str
    video_id: str | None
    title: str
    format_selector: str
    video_format: dict[str, Any] | None
    audio_format: dict[str, Any] | None
    combined: bool
    audio_only: bool
    containers: tuple[str, ...]
    primary_ext: str
    need_remux: bool
    vcodec: str | None = None
    acodec: str | None = None
    original_languages: tuple[str, ...] = ()
    note: str = ""


@dataclass(frozen=True, slots=True)
class DownloadResult:
    """Outcome of planning or downloading a single media item."""

    url: str
    video_id: str | None
    title: str
    status: ResultStatus
    output_path: str | None = None
    container: str | None = None
    message: str = ""
