"""Punto de entrada rápido para ejecutar desde terminal (`python main.py`) o VS Code."""

from __future__ import annotations

from pathlib import Path

from media_dl.cli import _print_results
from media_dl.config import get_profile
from media_dl.downloader import run_downloads

# ---------------------------
# CONFIGURACIÓN RÁPIDA
# ---------------------------
# Puedes pegar URLs aquí directamente o en `urls.txt` (una por línea).
URLS: list[str] = []
URLS_FILE = Path("urls.txt")

PROFILE = "resolve_win"           # resolve_win | resolve_h264 | original | audio
OUTDIR = Path("out")
ARCHIVE = OUTDIR / "archive.txt"  # None para desactivar el historial por ID
MAX_HEIGHT: int | None = None     # Ej: 1080, 2160 o None para la máxima disponible
DRY_RUN = False                   # True para previsualizar sin descargar
CONFIG_PATH = Path("config/profiles.toml")


def _load_urls(inline_urls: list[str], urls_file: Path | None) -> list[str]:
    collected: list[str] = [u.strip() for u in inline_urls if u.strip()]
    if urls_file and urls_file.exists():
        with urls_file.open("r", encoding="utf-8") as fh:
            for line in fh:
                cleaned = line.strip()
                if cleaned and not cleaned.startswith("#"):
                    collected.append(cleaned)
    return list(dict.fromkeys(collected))


def main() -> int:
    urls = _load_urls(URLS, URLS_FILE)
    if not urls:
        print(f"No hay URLs para descargar. Agrégalas en {URLS_FILE} o en URLS dentro de main.py.")
        return 1

    cfg = CONFIG_PATH if CONFIG_PATH.exists() else None
    profile = get_profile(PROFILE, config_path=cfg)
    results = run_downloads(
        urls,
        profile,
        outdir=OUTDIR,
        archive_path=ARCHIVE,
        max_height=MAX_HEIGHT,
        dry_run=DRY_RUN,
    )
    return _print_results(results)


if __name__ == "__main__":
    raise SystemExit(main())
