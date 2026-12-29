"""Profile definitions and TOML loading using stdlib tomllib."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any, cast

from .compatibility import normalize_container
from .models import OriginalAudioMode, Profile

DEFAULT_PROFILE_NAME = "resolve_win"

BUILTIN_PROFILES: dict[str, Profile] = {
    "resolve_win": Profile(
        name="resolve_win",
        description="Máxima calidad original compatible con DaVinci Resolve en Windows (evita AVI, DRC y Opus en MKV).",
        containers=("mp4", "mov", "mkv"),
        preferred_video_codecs=(),
        preferred_audio_codecs=("aac", "flac", "pcm", "alac", "mp3", "ac3", "eac3", "vorbis", "opus"),
        allow_opus=True,
        allow_opus_in_mkv=False,
        avoid_drc=True,
        original_audio="strict",
        audio_only=False,
    ),
    "resolve_h264": Profile(
        name="resolve_h264",
        description="Prioriza H.264/HEVC + AAC en MP4/MOV para máxima fluidez en DaVinci Resolve Free (Windows).",
        containers=("mp4", "mov"),
        preferred_video_codecs=("h264", "hevc", "prores", "vp9", "av1"),
        preferred_audio_codecs=("aac", "mp3", "ac3", "eac3", "pcm", "alac"),
        allow_opus=False,
        allow_opus_in_mkv=False,
        avoid_drc=True,
        original_audio="strict",
        audio_only=False,
    ),
    "original": Profile(
        name="original",
        description="Archivo fiel: mejor calidad original disponible sin restricciones de Resolve.",
        containers=("mkv", "mp4", "webm", "mov"),
        preferred_video_codecs=(),
        preferred_audio_codecs=(),
        allow_opus=True,
        allow_opus_in_mkv=True,
        avoid_drc=True,
        original_audio="prefer",
        audio_only=False,
    ),
    "audio": Profile(
        name="audio",
        description="Solo la mejor pista de audio original disponible.",
        containers=("m4a", "opus", "flac", "mkv"),
        preferred_video_codecs=(),
        preferred_audio_codecs=("aac", "flac", "alac", "opus", "vorbis", "mp3"),
        allow_opus=True,
        allow_opus_in_mkv=True,
        avoid_drc=True,
        original_audio="prefer",
        audio_only=True,
    ),
}

_VALID_ORIGINAL_AUDIO: frozenset[str] = frozenset({"strict", "prefer", "off"})


def _parse_profile(name: str, raw: dict[str, Any]) -> Profile:
    containers = tuple(
        ext for item in raw.get("containers", ()) if (ext := normalize_container(str(item)))
    )
    if not containers:
        raise ValueError(f"El perfil '{name}' no define contenedores válidos.")

    original_audio = str(raw.get("original_audio", "strict")).strip().lower()
    if original_audio not in _VALID_ORIGINAL_AUDIO:
        raise ValueError(
            f"Valor inválido para original_audio en '{name}': {original_audio!r} "
            f"(válidos: {sorted(_VALID_ORIGINAL_AUDIO)})"
        )

    return Profile(
        name=name,
        description=str(raw.get("description", "")),
        containers=containers,
        preferred_video_codecs=tuple(str(c).strip().lower() for c in raw.get("preferred_video_codecs", ())),
        preferred_audio_codecs=tuple(str(c).strip().lower() for c in raw.get("preferred_audio_codecs", ())),
        allow_opus=bool(raw.get("allow_opus", True)),
        allow_opus_in_mkv=bool(raw.get("allow_opus_in_mkv", False)),
        avoid_drc=bool(raw.get("avoid_drc", True)),
        original_audio=cast(OriginalAudioMode, original_audio),
        audio_only=bool(raw.get("audio_only", False)),
    )


def load_profiles(config_path: Path | str | None = None) -> tuple[str, dict[str, Profile]]:
    """Load profiles from TOML, falling back to built-in defaults if no path is given."""
    if config_path is None:
        return DEFAULT_PROFILE_NAME, dict(BUILTIN_PROFILES)

    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Archivo de configuración no encontrado: {path}")

    with path.open("rb") as fh:
        data = tomllib.load(fh)

    raw_profiles = data.get("profiles") or {}
    if not isinstance(raw_profiles, dict) or not raw_profiles:
        raise ValueError(f"'{path}' no contiene una tabla [profiles.*] válida.")

    profiles = dict(BUILTIN_PROFILES)
    for name, raw in raw_profiles.items():
        if not isinstance(raw, dict):
            raise ValueError(f"Definición inválida para el perfil '{name}' en {path}")
        profiles[str(name)] = _parse_profile(str(name), raw)

    default_name = str(data.get("default_profile", DEFAULT_PROFILE_NAME))
    if default_name not in profiles:
        default_name = next(iter(profiles))
    return default_name, profiles


def get_profile(
    name: str | None = None,
    *,
    config_path: Path | str | None = None,
    audio_only: bool = False,
) -> Profile:
    """Resolve a profile by name, optionally switching to audio-only mode."""
    default_name, profiles = load_profiles(config_path)
    key = name or ("audio" if audio_only and "audio" in profiles else default_name)
    if key not in profiles:
        available = ", ".join(sorted(profiles))
        raise KeyError(f"Perfil desconocido: '{key}'. Disponibles: {available}")
    profile = profiles[key]
    if audio_only and not profile.audio_only:
        return Profile(
            name=f"{profile.name}+audio",
            description=profile.description,
            containers=("m4a", "opus", "flac", "mkv"),
            preferred_video_codecs=(),
            preferred_audio_codecs=profile.preferred_audio_codecs,
            allow_opus=profile.allow_opus,
            allow_opus_in_mkv=profile.allow_opus_in_mkv,
            avoid_drc=profile.avoid_drc,
            original_audio=profile.original_audio,
            audio_only=True,
        )
    return profile
