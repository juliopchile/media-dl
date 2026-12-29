"""Canonical codec normalization and lossless remux (-c copy) compatibility rules."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

# Canonical container extension -> allowed canonical video and audio codecs for `-c copy`.
# Focused on real remux behavior rather than encoder re-encoding.
_CONTAINER_VIDEO: dict[str, frozenset[str]] = {
    "mp4": frozenset({"h264", "hevc", "vp9", "av1", "mpeg4"}),
    "mov": frozenset({"h264", "hevc", "prores", "dnxhd", "mpeg4"}),
    "mkv": frozenset({"h264", "hevc", "vp9", "vp8", "av1", "prores", "dnxhd", "mpeg4", "theora"}),
    "webm": frozenset({"vp9", "vp8", "av1"}),
    "mxf": frozenset({"dnxhd", "prores", "h264", "mpeg2"}),
}

_CONTAINER_AUDIO: dict[str, frozenset[str]] = {
    "mp4": frozenset({"aac", "mp3", "ac3", "eac3", "flac", "opus", "alac"}),
    "mov": frozenset({"aac", "pcm", "alac", "mp3", "ac3", "eac3"}),
    "mkv": frozenset({"aac", "opus", "vorbis", "flac", "pcm", "alac", "mp3", "ac3", "eac3"}),
    "webm": frozenset({"opus", "vorbis"}),
    "mxf": frozenset({"pcm"}),
    "m4a": frozenset({"aac", "alac"}),
    "opus": frozenset({"opus"}),
    "flac": frozenset({"flac"}),
    "ogg": frozenset({"vorbis", "opus", "flac"}),
    "mp3": frozenset({"mp3"}),
}

_AUDIO_DEFAULT_EXT: dict[str, str] = {
    "aac": "m4a",
    "alac": "m4a",
    "opus": "opus",
    "flac": "flac",
    "vorbis": "ogg",
    "mp3": "mp3",
    "pcm": "wav",
}

_CONTAINER_ALIASES: dict[str, str] = {
    "matroska": "mkv",
    "mkv": "mkv",
    "mp4": "mp4",
    "mov": "mov",
    "quicktime": "mov",
    "webm": "webm",
    "mxf": "mxf",
    "m4a": "m4a",
    "opus": "opus",
    "flac": "flac",
    "ogg": "ogg",
    "mp3": "mp3",
}


def normalize_container(name: str | None) -> str | None:
    """Normalize a muxer or extension name (e.g. 'matroska' -> 'mkv')."""
    if not name:
        return None
    cleaned = name.strip().lower().lstrip(".")
    return _CONTAINER_ALIASES.get(cleaned, cleaned or None)


def normalize_vcodec(raw: str | None) -> str | None:
    """Map yt-dlp vcodec string to a canonical codec family."""
    c = (raw or "").strip().lower()
    if not c or c == "none":
        return None
    if "av01" in c or c.startswith("av1") or "av1" in c:
        return "av1"
    if "vp09" in c or "vp9" in c:
        return "vp9"
    if "vp08" in c or "vp8" in c:
        return "vp8"
    if "avc1" in c or "h264" in c or "x264" in c:
        return "h264"
    if "hev1" in c or "hvc1" in c or "hevc" in c or "h265" in c or "x265" in c:
        return "hevc"
    if "prores" in c:
        return "prores"
    if "dnxhd" in c or "dnxhr" in c:
        return "dnxhd"
    if "mpeg4" in c or "mp4v" in c:
        return "mpeg4"
    if "mpeg2" in c:
        return "mpeg2"
    if "theora" in c:
        return "theora"
    return c


def normalize_acodec(raw: str | None) -> str | None:
    """Map yt-dlp acodec string to a canonical codec family."""
    c = (raw or "").strip().lower()
    if not c or c == "none":
        return None
    if "opus" in c:
        return "opus"
    if "vorbis" in c:
        return "vorbis"
    if "mp4a" in c or "aac" in c:
        return "aac"
    if "alac" in c:
        return "alac"
    if "flac" in c:
        return "flac"
    if "eac3" in c or "ec-3" in c:
        return "eac3"
    if "ac3" in c or "ac-3" in c:
        return "ac3"
    if "mp3" in c or "mp4a.69" in c or "mp4a.6b" in c:
        return "mp3"
    if c.startswith("pcm"):
        return "pcm"
    return c


def is_remux_compatible(
    vcodec: str | None,
    acodec: str | None,
    container: str,
    *,
    allow_opus_in_mkv: bool = True,
) -> bool:
    """Return True if (vcodec, acodec) can be losslessly stored in container."""
    ext = normalize_container(container)
    if not ext:
        return False
    if vcodec is not None:
        v_allowed = _CONTAINER_VIDEO.get(ext)
        if v_allowed is None or vcodec not in v_allowed:
            return False
    if acodec is not None:
        if ext == "mkv" and acodec == "opus" and not allow_opus_in_mkv:
            return False
        a_allowed = _CONTAINER_AUDIO.get(ext)
        if a_allowed is None or acodec not in a_allowed:
            return False
    return True


def valid_containers(
    vcodec: str | None,
    acodec: str | None,
    preferred_order: tuple[str, ...] | list[str],
    *,
    allow_opus_in_mkv: bool = True,
    audio_only: bool = False,
) -> tuple[str, ...]:
    """Return valid containers in preference order without introducing unsupported formats."""
    seen: set[str] = set()
    ordered: list[str] = []

    if audio_only and acodec:
        natural = _AUDIO_DEFAULT_EXT.get(acodec)
        if natural and natural in preferred_order:
            ordered.append(natural)
            seen.add(natural)

    for raw in preferred_order:
        ext = normalize_container(raw)
        if not ext or ext in seen:
            continue
        if audio_only:
            if is_remux_compatible(None, acodec, ext, allow_opus_in_mkv=allow_opus_in_mkv):
                ordered.append(ext)
                seen.add(ext)
        elif is_remux_compatible(vcodec, acodec, ext, allow_opus_in_mkv=allow_opus_in_mkv):
            ordered.append(ext)
            seen.add(ext)

    if ordered:
        return tuple(ordered)

    # Last-resort safe fallback only if audio-only natural container exists.
    if audio_only and acodec and acodec in _AUDIO_DEFAULT_EXT:
        return (_AUDIO_DEFAULT_EXT[acodec],)

    # Do not invent AVI; fall back to MKV only if codecs fit or profile order itself.
    if vcodec is None and acodec is None:
        return tuple(dict.fromkeys(e for raw in preferred_order if (e := normalize_container(raw))))
    if is_remux_compatible(vcodec, acodec, "mkv", allow_opus_in_mkv=allow_opus_in_mkv):
        return ("mkv",)
    return ()


def remux_file(
    src: Path | str,
    dst: Path | str,
    *,
    extra_input: Path | str | None = None,
    overwrite: bool = False,
) -> Path:
    """Losslessly remux one or two media files into dst using `ffmpeg -c copy`."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg no encontrado en el PATH.")

    src_path = Path(src)
    dst_path = Path(dst)
    if not src_path.exists():
        raise FileNotFoundError(f"Archivo de entrada no encontrado: {src_path}")
    if dst_path.exists() and not overwrite:
        raise FileExistsError(f"El archivo de salida ya existe: {dst_path} (usa --overwrite)")

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y" if overwrite else "-n", "-i", str(src_path)]
    if extra_input is not None:
        extra_path = Path(extra_input)
        if not extra_path.exists():
            raise FileNotFoundError(f"Archivo auxiliar no encontrado: {extra_path}")
        cmd.extend(["-i", str(extra_path)])
    cmd.extend(["-c", "copy"])
    if dst_path.suffix.lower() in {".mp4", ".mov", ".m4a"}:
        cmd.extend(["-movflags", "+faststart"])
    cmd.append(str(dst_path))

    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"ffmpeg remux falló (rc={proc.returncode}): {err}")
    if not dst_path.exists() or dst_path.stat().st_size == 0:
        raise RuntimeError(f"ffmpeg no generó un archivo válido: {dst_path}")
    return dst_path
