"""Single-pass yt-dlp downloader with ID archive and lossless container fallback."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from .compatibility import remux_file
from .diagnostics import detect_js_runtimes
from .models import DownloadPlan, DownloadResult, Profile
from .selector import select_plan


def _load_archive_ids(archive_path: Path | None) -> set[str]:
    """Read yt-dlp download_archive IDs into a set for O(1) pre-filtering."""
    if not archive_path or not archive_path.exists():
        return set()
    ids: set[str] = set()
    with archive_path.open("r", encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            parts = line.strip().split()
            if len(parts) >= 2:
                ids.add(parts[1])
            elif parts:
                ids.add(parts[0])
    return ids


def _canonical_watch_url(url: str, fallback: str | None = None) -> str:
    parsed = urlparse(url)
    if "youtube.com" in parsed.netloc.lower() and parsed.path == "/watch":
        vid = parse_qs(parsed.query).get("v", [None])[0]
        if vid and "list" not in parse_qs(parsed.query):
            return f"https://www.youtube.com/watch?v={vid}"
    return fallback or url


def _base_ydl_opts(
    *,
    js_runtime: str | None = None,
    cookies_from_browser: str | None = None,
    retries: int = 5,
    concurrent_fragments: int = 4,
    verbose: bool = False,
) -> dict[str, Any]:
    opts: dict[str, Any] = {
        "quiet": not verbose,
        "no_warnings": not verbose,
        "noprogress": False,
        "retries": retries,
        "fragment_retries": retries,
        "extractor_retries": max(2, retries // 2),
        "file_access_retries": 3,
        "concurrent_fragment_downloads": max(1, concurrent_fragments),
    }
    runtimes = detect_js_runtimes(js_runtime)
    if runtimes:
        opts["js_runtimes"] = runtimes
    if cookies_from_browser:
        opts["cookiesfrombrowser"] = (cookies_from_browser,)
    return opts


def _extract_items(
    urls: list[str],
    *,
    archive_ids: set[str],
    ydl_opts: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[DownloadResult]]:
    """Fetch full info_dict once per non-archived video (flat scan for playlists)."""
    import yt_dlp

    meta_opts = {
        **ydl_opts,
        "skip_download": True,
        "extract_flat": "in_playlist",
        "quiet": True,
    }
    full_opts = {
        **ydl_opts,
        "skip_download": True,
        "extract_flat": False,
        "noplaylist": True,
        "quiet": True,
    }

    items: list[dict[str, Any]] = []
    skipped: list[DownloadResult] = []

    with yt_dlp.YoutubeDL(meta_opts) as flat_ydl, yt_dlp.YoutubeDL(full_opts) as full_ydl:
        for raw_url in urls:
            info = flat_ydl.extract_info(raw_url, download=False)
            if not info:
                skipped.append(
                    DownloadResult(
                        url=raw_url,
                        video_id=None,
                        title=raw_url,
                        status="failed",
                        message="No se pudo extraer metadata.",
                    )
                )
                continue

            if info.get("_type") == "playlist":
                for entry in info.get("entries") or ():
                    if not entry:
                        continue
                    eid = str(entry.get("id")) if entry.get("id") else None
                    etitle = str(entry.get("title") or eid or "video")
                    eurl = str(entry.get("webpage_url") or entry.get("url") or "")
                    if eid and eid in archive_ids:
                        skipped.append(
                            DownloadResult(
                                url=eurl,
                                video_id=eid,
                                title=etitle,
                                status="skipped",
                                message="Ya presente en archive.",
                            )
                        )
                        continue
                    if not eurl:
                        continue
                    if entry.get("formats"):
                        items.append(entry)
                    else:
                        full_info = full_ydl.extract_info(eurl, download=False)
                        if full_info:
                            items.append(full_info)
            else:
                vid = str(info.get("id")) if info.get("id") else None
                title = str(info.get("title") or vid or raw_url)
                if vid and vid in archive_ids:
                    skipped.append(
                        DownloadResult(
                            url=str(info.get("webpage_url") or raw_url),
                            video_id=vid,
                            title=title,
                            status="skipped",
                            message="Ya presente en archive.",
                        )
                    )
                    continue
                if info.get("_type") == "url" or not info.get("formats"):
                    target = _canonical_watch_url(raw_url, info.get("webpage_url") or info.get("url"))
                    full_info = full_ydl.extract_info(target, download=False)
                    if full_info:
                        info = full_info
                items.append(info)

    return items, skipped


def _resolve_output_path(info: dict[str, Any], ydl: Any) -> str | None:
    requested = info.get("requested_downloads")
    if isinstance(requested, list) and requested:
        fp = requested[0].get("filepath") or requested[0].get("_filename")
        if fp:
            return str(fp)
    fp = info.get("_filename") or info.get("filepath")
    if fp:
        return str(fp)
    try:
        return str(ydl.prepare_filename(info))
    except Exception:
        return None


def _try_local_remux_fallback(
    outdir: Path,
    plan: DownloadPlan,
    info: dict[str, Any],
    ydl: Any,
) -> tuple[str | None, str | None]:
    """If yt-dlp downloaded raw streams but failed merging, remux locally without re-downloading."""
    req = info.get("requested_formats")
    if isinstance(req, list) and len(req) >= 2:
        v_fmt, a_fmt = req[0], req[1]
    else:
        v_fmt, a_fmt = plan.video_format, plan.audio_format
    if not v_fmt or not a_fmt or len(plan.containers) < 2:
        return None, None

    stem = Path(ydl.prepare_filename(info)).stem
    v_ext = v_fmt.get("ext") or "mp4"
    a_ext = a_fmt.get("ext") or "m4a"
    v_path = outdir / f"{stem}.f{v_fmt.get('format_id')}.{v_ext}"
    a_path = outdir / f"{stem}.f{a_fmt.get('format_id')}.{a_ext}"
    if not (v_path.exists() and a_path.exists()):
        return None, None

    for ext in plan.containers[1:]:
        dst = outdir / f"{stem}.{ext}"
        try:
            remux_file(v_path, dst, extra_input=a_path, overwrite=True)
        except Exception:
            continue
        v_path.unlink(missing_ok=True)
        a_path.unlink(missing_ok=True)
        return str(dst), ext
    return None, None


def run_downloads(
    urls: list[str],
    profile: Profile,
    *,
    outdir: Path | str = "out",
    archive_path: Path | str | None = None,
    max_height: int | None = None,
    js_runtime: str | None = None,
    cookies_from_browser: str | None = None,
    retries: int = 5,
    concurrent_fragments: int = 4,
    dry_run: bool = False,
    verbose: bool = False,
) -> list[DownloadResult]:
    """Plan and optionally download URLs using single-pass metadata extraction."""
    import yt_dlp
    from yt_dlp.utils import DownloadError, PostProcessingError

    out_path = Path(outdir)
    arch_path = Path(archive_path) if archive_path else None
    if not dry_run:
        out_path.mkdir(parents=True, exist_ok=True)
        if arch_path:
            arch_path.parent.mkdir(parents=True, exist_ok=True)

    base_opts = _base_ydl_opts(
        js_runtime=js_runtime,
        cookies_from_browser=cookies_from_browser,
        retries=retries,
        concurrent_fragments=concurrent_fragments,
        verbose=verbose,
    )
    archive_ids = _load_archive_ids(arch_path)
    items, results = _extract_items(urls, archive_ids=archive_ids, ydl_opts=base_opts)

    for info in items:
        plan = select_plan(info, profile, max_height=max_height)
        if plan is None:
            results.append(
                DownloadResult(
                    url=str(info.get("webpage_url") or info.get("url") or ""),
                    video_id=str(info.get("id")) if info.get("id") else None,
                    title=str(info.get("title") or info.get("id") or "video"),
                    status="failed",
                    message=(
                        f"Sin combinación compatible para el perfil '{profile.name}' "
                        f"(original_audio={profile.original_audio})."
                    ),
                )
            )
            continue

        if dry_run:
            v_desc = (
                f"{plan.video_format.get('height')}p@{plan.video_format.get('fps') or '?'} ({plan.vcodec})"
                if plan.video_format and not plan.audio_only
                else "audio-only"
            )
            a_desc = f"{plan.acodec}" if plan.acodec else "sin audio"
            if plan.note == "drc":
                a_desc += " [DRC]"
            results.append(
                DownloadResult(
                    url=plan.url,
                    video_id=plan.video_id,
                    title=plan.title,
                    status="planned",
                    container=plan.primary_ext,
                    message=(
                        f"format={plan.format_selector} | {v_desc} + {a_desc} | "
                        f"contenedores={list(plan.containers)}"
                    ),
                )
            )
            continue

        dl_opts: dict[str, Any] = {
            **base_opts,
            "format": plan.format_selector,
            "outtmpl": str(out_path / "%(title)s [%(id)s].%(ext)s"),
            "noplaylist": True,
            "quiet": not verbose,
        }
        if arch_path:
            dl_opts["download_archive"] = str(arch_path)
        if not plan.combined and not plan.audio_only:
            dl_opts["merge_output_format"] = plan.primary_ext
        elif plan.need_remux:
            dl_opts["postprocessors"] = [
                {
                    "key": "FFmpegVideoRemuxer" if not plan.audio_only else "FFmpegExtractAudio",
                    "preferedformat": plan.primary_ext,
                }
            ]

        # Clone info dict fields so process_ie_result does not mutate the caller's object.
        work_info = dict(info)
        try:
            with yt_dlp.YoutubeDL(dl_opts) as ydl:
                res_info = ydl.process_ie_result(work_info, download=True)
                out_file = _resolve_output_path(res_info or work_info, ydl)
            results.append(
                DownloadResult(
                    url=plan.url,
                    video_id=plan.video_id,
                    title=plan.title,
                    status="downloaded",
                    output_path=out_file,
                    container=plan.primary_ext,
                )
            )
        except PostProcessingError as exc:
            # Genuine mux/remux failure: attempt local `-c copy` fallback with remaining containers.
            with yt_dlp.YoutubeDL(dl_opts) as ydl:
                remuxed_path, remuxed_ext = _try_local_remux_fallback(out_path, plan, work_info, ydl)
            if remuxed_path:
                results.append(
                    DownloadResult(
                        url=plan.url,
                        video_id=plan.video_id,
                        title=plan.title,
                        status="downloaded",
                        output_path=remuxed_path,
                        container=remuxed_ext,
                        message=f"Remux fallback tras error de merge: {exc}",
                    )
                )
            else:
                results.append(
                    DownloadResult(
                        url=plan.url,
                        video_id=plan.video_id,
                        title=plan.title,
                        status="failed",
                        message=f"Error de merge/remux (no se cambió a AVI): {exc}",
                    )
                )
        except DownloadError as exc:
            # Network/403/extractor errors are NOT container incompatibilities.
            results.append(
                DownloadResult(
                    url=plan.url,
                    video_id=plan.video_id,
                    title=plan.title,
                    status="failed",
                    message=f"Error de descarga: {exc}",
                )
            )
        except Exception as exc:
            results.append(
                DownloadResult(
                    url=plan.url,
                    video_id=plan.video_id,
                    title=plan.title,
                    status="failed",
                    message=str(exc),
                )
            )

    return results
