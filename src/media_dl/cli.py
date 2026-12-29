"""Zero-dependency CLI built on stdlib argparse."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Sequence

from . import __version__
from .compatibility import remux_file
from .config import get_profile, load_profiles
from .diagnostics import check_environment, format_tool_statuses
from .downloader import run_downloads
from .models import DownloadResult


def _add_download_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("urls", nargs="+", help="URL(s) de video o playlist.")
    parser.add_argument("-p", "--profile", default=None, help="Perfil de compatibilidad (por defecto: resolve_win).")
    parser.add_argument("-o", "--outdir", default="out", help="Carpeta de salida (por defecto: out).")
    parser.add_argument("-a", "--archive", default=None, help="Archivo download_archive de IDs para omitir ya descargados.")
    parser.add_argument("-c", "--config", default=None, help="Ruta a profiles.toml personalizado.")
    parser.add_argument("--max-height", type=int, default=None, help="Altura máxima de video (ej. 1080, 2160).")
    parser.add_argument("--audio-only", action="store_true", help="Descargar solo la mejor pista de audio.")
    parser.add_argument("--cookies-from-browser", default=None, help="Navegador para cookies (ej. chrome, edge, firefox).")
    parser.add_argument("--js-runtime", default=None, help="Runtime JS explícito para yt-dlp (ej. deno, node).")
    parser.add_argument("-N", "--concurrent-fragments", type=int, default=4, help="Fragmentos concurrentes (por defecto: 4).")
    parser.add_argument("--retries", type=int, default=5, help="Reintentos ante errores HTTP/red (por defecto: 5).")
    parser.add_argument("-v", "--verbose", action="store_true", help="Mostrar warnings y salida detallada de yt-dlp.")


def _print_results(results: list[DownloadResult]) -> int:
    counts = {"downloaded": 0, "skipped": 0, "planned": 0, "failed": 0}
    for r in results:
        counts[r.status] = counts.get(r.status, 0) + 1
        tag = {
            "downloaded": "[OK]  ",
            "skipped": "[SKIP]",
            "planned": "[PLAN]",
            "failed": "[ERR] ",
        }[r.status]
        extra = ""
        if r.output_path:
            extra = f" -> {r.output_path}"
        elif r.container and r.status == "planned":
            extra = f" -> .{r.container}"
        print(f"{tag} {r.title}{extra}")
        if r.message:
            print(f"       {r.message}")

    print(
        f"Resumen: descargados={counts['downloaded']}, planificados={counts['planned']}, "
        f"omitidos={counts['skipped']}, fallidos={counts['failed']}"
    )
    return 1 if counts["failed"] > 0 else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="media-dl",
        description="Descargador rápido sin recodificación con perfiles para DaVinci Resolve.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_dl = sub.add_parser("download", help="Descargar videos o playlists.")
    _add_download_flags(p_dl)
    p_dl.add_argument("--dry-run", action="store_true", help="Solo planificar sin descargar.")

    p_plan = sub.add_parser("plan", help="Inspeccionar qué formatos y contenedores se elegirían.")
    _add_download_flags(p_plan)

    p_remux = sub.add_parser("remux", help="Cambiar el contenedor de un archivo sin recodificar (-c copy).")
    p_remux.add_argument("input", help="Archivo multimedia de entrada (ej. video.avi).")
    p_remux.add_argument("output", help="Archivo de salida con la nueva extensión (ej. video.mkv o video.mp4).")
    p_remux.add_argument("--overwrite", action="store_true", help="Sobrescribir el archivo de salida si existe.")

    sub.add_parser("doctor", help="Verificar ffmpeg, ffprobe, yt-dlp, yt-dlp-ejs y runtimes JS.")

    p_prof = sub.add_parser("profiles", help="Listar perfiles disponibles.")
    p_prof.add_argument("-c", "--config", default=None, help="Ruta a profiles.toml personalizado.")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "doctor":
        statuses = check_environment()
        print(format_tool_statuses(statuses))
        required_missing = any(not s.found for s in statuses if s.name in {"yt-dlp", "ffmpeg"})
        return 1 if required_missing else 0

    if args.command == "profiles":
        default_name, profiles = load_profiles(args.config)
        for name, p in profiles.items():
            mark = " (default)" if name == default_name else ""
            print(f"- {name}{mark}: {p.description}")
            print(
                f"    contenedores={list(p.containers)} | opus={p.allow_opus} "
                f"(en mkv={p.allow_opus_in_mkv}) | idioma={p.original_audio} | evitar_drc={p.avoid_drc}"
            )
        return 0

    if args.command == "remux":
        dst = remux_file(Path(args.input), Path(args.output), overwrite=args.overwrite)
        print(f"[OK] Remux completado sin recodificar: {dst}")
        return 0

    profile = get_profile(args.profile, config_path=args.config, audio_only=args.audio_only)
    dry_run = args.command == "plan" or bool(getattr(args, "dry_run", False))
    results = run_downloads(
        args.urls,
        profile,
        outdir=args.outdir,
        archive_path=args.archive,
        max_height=args.max_height,
        js_runtime=args.js_runtime,
        cookies_from_browser=args.cookies_from_browser,
        retries=args.retries,
        concurrent_fragments=args.concurrent_fragments,
        dry_run=dry_run,
        verbose=args.verbose,
    )
    return _print_results(results)


if __name__ == "__main__":
    raise SystemExit(main())
