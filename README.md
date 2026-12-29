# media-dl

Descargador de videos y playlists sobre `yt-dlp`, diseñado para ser liviano, rápido y fiel a la calidad original (sin recodificar), con perfiles de compatibilidad para DaVinci Resolve en Windows.

## Características

- **Dependencias mínimas:** solo `yt-dlp[default]`. Todo lo demás usa la biblioteca estándar de Python 3.11+ (`tomllib`, `argparse`, `dataclasses`, `subprocess`, `unittest`).
- **Una sola extracción de metadatos por video:** reutiliza el `info_dict` con `process_ie_result` en lugar de consultar YouTube varias veces por intento.
- **Errores de red separados del contenedor:** los errores HTTP (ej. `403 Forbidden`) se reintentan con backoff nativo de `yt-dlp` y **nunca** provocan caer a `.avi`.
- **Remux puro (`-c copy`):** el fallback de contenedor solo ocurre ante un error real de merge/mux y usa `ffmpeg -c copy` sobre los streams locales.
- **Selección inteligente:** evita pistas `-drc` (compresión de rango dinámico) cuando existe la pista normal, detecta pistas dobladas/descriptivas y respeta el idioma original según el perfil.
- **Historial por ID (`download_archive`):** omite videos ya descargados antes de pedir su metadata completa.
- **Autodetección de runtime JS:** detecta `deno`, `node` o `bun` en el `PATH` automáticamente.

## Instalación

```powershell
cd C:\Users\Julio\media-dl
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
```

Para YouTube se recomienda tener instalado `deno` (runtime JS por defecto de `yt-dlp`):

```powershell
irm https://deno.land/install.ps1 | iex
```

## Uso

```powershell
# Verificar entorno (ffmpeg, ffprobe, yt-dlp, yt-dlp-ejs, runtime JS)
media-dl doctor

# Ver perfiles disponibles
media-dl profiles

# Previsualizar qué formato y contenedor se elegirían (sin descargar)
media-dl plan "https://www.youtube.com/watch?v=QQPUbpiKQAQ"

# Descargar usando el perfil por defecto (resolve_win)
media-dl download "https://www.youtube.com/watch?v=QQPUbpiKQAQ"

# Descargar playlist con archivo de historial y fragmentos concurrentes
media-dl download "https://www.youtube.com/playlist?list=..." --archive out/archive.txt -N 4

# Cambiar de perfil o solo audio
media-dl download "<URL>" --profile original
media-dl download "<URL>" --profile resolve_h264
media-dl download "<URL>" --profile audio

# Rescatar un archivo existente (p. ej. .avi) cambiando solo el contenedor sin recodificar
media-dl remux "video.avi" "video.mkv"
```

## Estructura

```text
config/profiles.toml        Perfiles editables de compatibilidad y selección
src/media_dl/
  models.py                 Estructuras de datos (frozen dataclasses con slots)
  compatibility.py          Normalización de códecs y reglas de remux (-c copy)
  config.py                 Perfiles por defecto y carga vía tomllib
  selector.py               Ranking puro de formatos de video/audio y planificación
  diagnostics.py            Verificación del entorno y detección de runtime JS
  downloader.py             Descarga single-pass, archivo por ID y remux local
  cli.py                    Interfaz CLI con argparse
tests/                      Tests unitarios (stdlib unittest)
reference/ffmpeg_test/      Artefactos históricos de pruebas de encoders FFmpeg
```

## Tests

```powershell
python -m unittest discover -s tests -v
```
