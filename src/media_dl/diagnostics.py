"""Environment checks and JavaScript runtime auto-detection."""

from __future__ import annotations

import importlib.metadata
import importlib.util
import shutil
import subprocess
import sys
from dataclasses import dataclass
from typing import Any

_JS_RUNTIMES: tuple[str, ...] = ("deno", "node", "bun")


@dataclass(frozen=True, slots=True)
class ToolStatus:
    name: str
    found: bool
    path: str | None = None
    version: str | None = None
    hint: str | None = None


def _run_version(cmd: list[str]) -> str | None:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
        out = (proc.stdout or proc.stderr or "").strip()
        return out.splitlines()[0] if out else None
    except Exception:
        return None


def detect_js_runtimes(explicit: str | None = None) -> dict[str, dict[str, str | None]]:
    """Return a yt-dlp compatible `js_runtimes` mapping for installed runtimes."""
    if explicit:
        name, _, custom_path = explicit.partition(":")
        name = name.strip().lower()
        return {name: {"path": custom_path.strip() or None}}

    found: dict[str, dict[str, str | None]] = {}
    for runtime in _JS_RUNTIMES:
        path = shutil.which(runtime)
        if path:
            found[runtime] = {"path": path}
    return found


def check_environment() -> list[ToolStatus]:
    """Inspect Python, yt-dlp, yt-dlp-ejs, ffmpeg, ffprobe, and JS runtimes."""
    statuses: list[ToolStatus] = [
        ToolStatus(
            name="python",
            found=True,
            path=sys.executable,
            version=sys.version.split()[0],
        )
    ]

    try:
        yt_ver = importlib.metadata.version("yt-dlp")
        statuses.append(ToolStatus(name="yt-dlp", found=True, version=yt_ver))
    except importlib.metadata.PackageNotFoundError:
        statuses.append(
            ToolStatus(
                name="yt-dlp",
                found=False,
                hint='Instala con: pip install -U "yt-dlp[default]"',
            )
        )

    has_ejs = importlib.util.find_spec("yt_dlp_ejs") is not None
    statuses.append(
        ToolStatus(
            name="yt-dlp-ejs",
            found=has_ejs,
            version="instalado" if has_ejs else None,
            hint=None if has_ejs else 'Recomendado para YouTube: pip install -U "yt-dlp[default]"',
        )
    )

    for tool in ("ffmpeg", "ffprobe"):
        path = shutil.which(tool)
        ver = _run_version([path, "-version"]) if path else None
        statuses.append(
            ToolStatus(
                name=tool,
                found=bool(path),
                path=path,
                version=ver,
                hint=None if path else f"Instala {tool} y agrégalo al PATH.",
            )
        )

    js_found = False
    for runtime in _JS_RUNTIMES:
        path = shutil.which(runtime)
        if path:
            js_found = True
            ver = _run_version([path, "--version"])
            statuses.append(ToolStatus(name=f"js:{runtime}", found=True, path=path, version=ver))
    if not js_found:
        statuses.append(
            ToolStatus(
                name="js-runtime",
                found=False,
                hint="Sin runtime JS para YouTube EJS. Instala Deno: irm https://deno.land/install.ps1 | iex",
            )
        )

    return statuses


def format_tool_statuses(statuses: list[ToolStatus]) -> str:
    lines: list[str] = []
    for s in statuses:
        badge = "OK  " if s.found else "MISS"
        detail = s.version or s.path or ""
        extra = f" — {s.path}" if (s.path and s.version and s.path not in s.version) else ""
        lines.append(f"[{badge}] {s.name:<12} {detail}{extra}")
        if not s.found and s.hint:
            lines.append(f"       -> {s.hint}")
    return "\n".join(lines)
