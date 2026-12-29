"""Pure, side-effect-free format ranking and download planning."""

from __future__ import annotations

from typing import Any

from .compatibility import normalize_acodec, normalize_container, normalize_vcodec, valid_containers
from .models import DownloadPlan, Profile

_AUDIO_ALT_KEYWORDS: tuple[str, ...] = (
    "dub",
    "dubbed",
    "dubbing",
    "translated",
    "translation",
    "voiceover",
    "voice-over",
    "descriptive",
    "description",
    "commentary",
)


def _norm_lang(lang: str | None) -> str | None:
    if not lang:
        return None
    s = str(lang).strip().lower().replace("_", "-")
    return s or None


def _lang_matches(lang: str | None, desired: str | None) -> bool:
    ln = _norm_lang(lang)
    dn = _norm_lang(desired)
    if not ln or not dn:
        return False
    if ln == dn:
        return True
    return len(dn) <= 3 and ln.startswith(dn + "-")


def _extract_original_languages(info: dict[str, Any]) -> tuple[str, ...]:
    candidates: list[str] = []
    for key in ("original_language", "language"):
        val = _norm_lang(info.get(key))
        if val:
            candidates.append(val)

    tracks = info.get("audio_tracks")
    if isinstance(tracks, list):
        for t in tracks:
            if not isinstance(t, dict):
                continue
            kind = str(t.get("kind") or "").lower()
            if kind in ("dubbed", "descriptive"):
                continue
            val = _norm_lang(t.get("language") or t.get("lang"))
            if val:
                candidates.append(val)

    return tuple(dict.fromkeys(candidates))


def _is_alternate_audio(fmt: dict[str, Any]) -> bool:
    chunks: list[str] = []
    for key in ("format_note", "format", "audio_track_id", "audio_track_name"):
        val = fmt.get(key)
        if val:
            chunks.append(str(val))
    at = fmt.get("audio_track")
    if isinstance(at, dict):
        for key in ("display_name", "name", "id", "kind"):
            val = at.get(key)
            if val:
                chunks.append(str(val))
    haystack = " ".join(chunks).lower()
    return any(kw in haystack for kw in _AUDIO_ALT_KEYWORDS)


def _is_drc_audio(fmt: dict[str, Any]) -> bool:
    fid = str(fmt.get("format_id") or "").lower()
    note = str(fmt.get("format_note") or "").lower()
    return fid.endswith("-drc") or "drc" in fid.split("-") or "dynamic range" in note


def _format_id(fmt: dict[str, Any]) -> str | None:
    fid = fmt.get("format_id") or fmt.get("id")
    return str(fid) if fid else None


def _has_video(fmt: dict[str, Any]) -> bool:
    vc = (fmt.get("vcodec") or "").lower()
    return bool(vc) and vc != "none"


def _has_audio(fmt: dict[str, Any]) -> bool:
    ac = (fmt.get("acodec") or "").lower()
    return bool(ac) and ac != "none"


def _quality_from_note(note: str | None) -> int:
    n = (note or "").lower()
    if "high" in n:
        return 3
    if "medium" in n:
        return 2
    if "low" in n:
        return 1
    return 0


def _codec_rank(codec: str | None, preferred: tuple[str, ...]) -> int:
    """Higher is better. Returns 0 if no preference list is defined."""
    if not preferred:
        return 0
    if codec and codec in preferred:
        return len(preferred) - preferred.index(codec)
    return -1


def _video_sort_key(
    fmt: dict[str, Any],
    profile: Profile,
) -> tuple[int, int, int, float, float]:
    vc = normalize_vcodec(fmt.get("vcodec"))
    codec_tier = _codec_rank(vc, profile.preferred_video_codecs)
    premium = 1 if "premium" in str(fmt.get("format_note") or "").lower() else 0
    height = int(fmt.get("height") or 0)
    fps = float(fmt.get("fps") or 0.0)
    bitrate = float(fmt.get("vbr") or fmt.get("tbr") or 0.0)
    return (codec_tier, premium, height, fps, bitrate)


def _audio_sort_key(
    fmt: dict[str, Any],
    profile: Profile,
    orig_langs: tuple[str, ...],
) -> tuple[int, int, int, int, float, float, int]:
    ac = normalize_acodec(fmt.get("acodec"))
    not_drc = 1 if (not profile.avoid_drc or not _is_drc_audio(fmt)) else 0

    lang_tier = 1
    if orig_langs and profile.original_audio != "off":
        flang = _norm_lang(fmt.get("language") or fmt.get("lang"))
        if flang and any(_lang_matches(flang, ol) for ol in orig_langs):
            lang_tier = 2
        elif flang:
            lang_tier = 0

    codec_tier = _codec_rank(ac, profile.preferred_audio_codecs)
    q_note = _quality_from_note(fmt.get("format_note"))
    abr = float(fmt.get("abr") or 0.0)
    tbr = float(fmt.get("tbr") or 0.0)
    asr = int(fmt.get("asr") or 0)
    return (not_drc, lang_tier, codec_tier, q_note, abr or tbr, tbr, asr)


def _filter_audio_formats(
    formats: list[dict[str, Any]],
    profile: Profile,
    orig_langs: tuple[str, ...],
) -> list[dict[str, Any]]:
    pool = [f for f in formats if not _is_alternate_audio(f)]
    if not profile.allow_opus:
        pool = [f for f in pool if normalize_acodec(f.get("acodec")) != "opus"]
    elif not profile.allow_opus_in_mkv and profile.containers == ("mkv",):
        pool = [f for f in pool if normalize_acodec(f.get("acodec")) != "opus"]

    if orig_langs and profile.original_audio == "strict":
        matched = [
            f for f in pool
            if (fl := _norm_lang(f.get("language") or f.get("lang")))
            and any(_lang_matches(fl, ol) for ol in orig_langs)
        ]
        unknown = [f for f in pool if not _norm_lang(f.get("language") or f.get("lang"))]
        if matched:
            pool = matched
        elif unknown and len(unknown) == len(pool):
            pool = unknown
        else:
            return []

    return pool


def _filter_by_max_height(formats: list[dict[str, Any]], max_height: int | None) -> list[dict[str, Any]]:
    if not max_height:
        return formats
    capped = [f for f in formats if int(f.get("height") or 0) <= max_height]
    return capped or formats


def _audio_compatible_with_profile(acodec: str | None, vcodec: str | None, profile: Profile) -> bool:
    return bool(
        valid_containers(
            vcodec,
            acodec,
            profile.containers,
            allow_opus_in_mkv=profile.allow_opus_in_mkv,
            audio_only=profile.audio_only,
        )
    )


def select_plan(
    info: dict[str, Any],
    profile: Profile,
    *,
    max_height: int | None = None,
) -> DownloadPlan | None:
    """Build a deterministic DownloadPlan from a yt-dlp info_dict."""
    formats: list[dict[str, Any]] = list(info.get("formats") or ())
    if not formats:
        return None

    url = str(info.get("webpage_url") or info.get("original_url") or info.get("url") or "")
    vid = str(info.get("id")) if info.get("id") else None
    title = str(info.get("title") or vid or "video")
    orig_langs = _extract_original_languages(info)

    # ---- Audio-only mode ----
    if profile.audio_only:
        audio_only = [f for f in formats if not _has_video(f) and _has_audio(f)]
        if not audio_only:
            audio_only = [f for f in formats if not _has_video(f)]
        audio_filtered = _filter_audio_formats(audio_only, profile, orig_langs)
        if not audio_filtered:
            return None
        audio_filtered.sort(key=lambda f: _audio_sort_key(f, profile, orig_langs), reverse=True)
        a_top = audio_filtered[0]
        a_codec = normalize_acodec(a_top.get("acodec"))
        containers = valid_containers(
            None,
            a_codec,
            profile.containers,
            allow_opus_in_mkv=profile.allow_opus_in_mkv,
            audio_only=True,
        )
        primary_ext = containers[0] if containers else (normalize_container(a_top.get("ext")) or "m4a")
        a_ids = [fid for f in audio_filtered[:6] if (fid := _format_id(f))]
        fmt_selector = "/".join(a_ids) if a_ids else "bestaudio/best"
        src_ext = normalize_container(a_top.get("ext")) or ""
        return DownloadPlan(
            url=url,
            video_id=vid,
            title=title,
            format_selector=fmt_selector,
            video_format=None,
            audio_format=a_top,
            combined=False,
            audio_only=True,
            containers=containers or (primary_ext,),
            primary_ext=primary_ext,
            need_remux=bool(src_ext and src_ext != primary_ext),
            vcodec=None,
            acodec=a_codec,
            original_languages=orig_langs,
        )

    # ---- Video + Audio separate streams ----
    video_only = _filter_by_max_height(
        [f for f in formats if _has_video(f) and not _has_audio(f)],
        max_height,
    )
    combined = _filter_by_max_height(
        [f for f in formats if _has_video(f) and _has_audio(f)],
        max_height,
    )

    if video_only:
        video_only.sort(key=lambda f: _video_sort_key(f, profile), reverse=True)
        audio_only = [f for f in formats if not _has_video(f) and _has_audio(f)]
        if not audio_only:
            audio_only = [f for f in formats if not _has_video(f)]
        audio_filtered = _filter_audio_formats(audio_only, profile, orig_langs)

        if audio_filtered:
            # Prefer a video format that has at least one compatible (audio, container) combo.
            chosen_pair: tuple[dict[str, Any], dict[str, Any], tuple[str, ...]] | None = None
            for v_cand in video_only:
                vc = normalize_vcodec(v_cand.get("vcodec"))
                compatible_audios = [
                    a for a in audio_filtered
                    if _audio_compatible_with_profile(normalize_acodec(a.get("acodec")), vc, profile)
                ]
                if not compatible_audios:
                    continue
                compatible_audios.sort(
                    key=lambda f: _audio_sort_key(f, profile, orig_langs),
                    reverse=True,
                )
                a_cand = compatible_audios[0]
                ac = normalize_acodec(a_cand.get("acodec"))
                cands = valid_containers(
                    vc,
                    ac,
                    profile.containers,
                    allow_opus_in_mkv=profile.allow_opus_in_mkv,
                )
                if cands:
                    chosen_pair = (v_cand, a_cand, cands)
                    break

            if chosen_pair is not None:
                v_top, a_top, containers = chosen_pair
                vc = normalize_vcodec(v_top.get("vcodec"))
                ac = normalize_acodec(a_top.get("acodec"))
                primary_ext = containers[0]

                # Build compact fallback pairs matching the chosen codecs/constraints first.
                same_v = [
                    v for v in video_only
                    if valid_containers(
                        normalize_vcodec(v.get("vcodec")),
                        ac,
                        profile.containers,
                        allow_opus_in_mkv=profile.allow_opus_in_mkv,
                    )
                ][:4]
                compat_a = sorted(
                    (
                        a for a in audio_filtered
                        if _audio_compatible_with_profile(normalize_acodec(a.get("acodec")), vc, profile)
                    ),
                    key=lambda f: _audio_sort_key(f, profile, orig_langs),
                    reverse=True,
                )[:4]
                pairs: list[str] = []
                for v in same_v:
                    vid_f = _format_id(v)
                    if not vid_f:
                        continue
                    for a in compat_a:
                        aid_f = _format_id(a)
                        if aid_f:
                            pairs.append(f"{vid_f}+{aid_f}")
                        if len(pairs) >= 12:
                            break
                    if len(pairs) >= 12:
                        break
                fmt_selector = "/".join(pairs) if pairs else f"{_format_id(v_top)}+{_format_id(a_top)}"
                note = "drc" if _is_drc_audio(a_top) else ""
                return DownloadPlan(
                    url=url,
                    video_id=vid,
                    title=title,
                    format_selector=fmt_selector,
                    video_format=v_top,
                    audio_format=a_top,
                    combined=False,
                    audio_only=False,
                    containers=containers,
                    primary_ext=primary_ext,
                    need_remux=False,
                    vcodec=vc,
                    acodec=ac,
                    original_languages=orig_langs,
                    note=note,
                )

    # ---- Combined stream fallback (single muxed stream, e.g. TikTok/Instagram/legacy YT) ----
    if combined:
        combined_filtered = _filter_audio_formats(combined, profile, orig_langs) or (
            [] if profile.original_audio == "strict" and orig_langs else combined
        )
        if not combined_filtered:
            return None
        combined_filtered.sort(
            key=lambda f: (_video_sort_key(f, profile), _audio_sort_key(f, profile, orig_langs)),
            reverse=True,
        )
        c_top = combined_filtered[0]
        vc = normalize_vcodec(c_top.get("vcodec"))
        ac = normalize_acodec(c_top.get("acodec"))
        containers = valid_containers(
            vc,
            ac,
            profile.containers,
            allow_opus_in_mkv=profile.allow_opus_in_mkv,
        )
        src_ext = normalize_container(c_top.get("ext")) or ""
        primary_ext = containers[0] if containers else (src_ext or "mp4")
        c_ids = [fid for f in combined_filtered[:6] if (fid := _format_id(f))]
        fmt_selector = "/".join(c_ids) if c_ids else "best"
        return DownloadPlan(
            url=url,
            video_id=vid,
            title=title,
            format_selector=fmt_selector,
            video_format=c_top,
            audio_format=None,
            combined=True,
            audio_only=False,
            containers=containers or (primary_ext,),
            primary_ext=primary_ext,
            need_remux=bool(src_ext and src_ext != primary_ext),
            vcodec=vc,
            acodec=ac,
            original_languages=orig_langs,
        )

    return None
