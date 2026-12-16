# Media Platform — Studio Master v1.4.0 (Dragon Forge)

[![Version: v1.4.0](https://img.shields.io/badge/Version-v1.4.0-brightgreen.svg)](https://github.com/Zonbiusland/media-platform/releases)
[![License: GPL v3+](https://img.shields.io/badge/License-GPLv3%2B-red.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![PySide6](https://img.shields.io/badge/UI-PySide6%20(LGPLv3)-green.svg)](https://wiki.qt.io/Qt_for_Python)

> **[English](#english-documentation-v140)** • **[Español](#documentaci%C3%B3n-en-espa%C3%B1ol-v140)** • **[GitHub Repository](https://github.com/Zonbiusland/media-platform)**

---

## English Documentation (v1.4.0)

**Media Platform v1.4.0 ("Dragon Forge")** is a free, open-source (`GPL-3.0-or-later`), self-contained portable desktop media workstation for Windows and GNU/Linux focused on privacy, security, reliability on modern YouTube streams, resilient batch downloading, and lossless post-processing.

### 1. Key Features

* **All-in-One Portable Builds (Zero External Installs):** Release packages bundle `FFmpeg`/`FFprobe`, the official **Deno** JS runtime (`MIT`, SHA-256 verified, auto-prepended to `PATH` from `_internal/` and `portable_data/bin/`), and `yt-dlp[default]` + `yt-dlp-ejs` so YouTube EJS signature solving works out of the box without installing Python, FFmpeg, Deno, or Node.js.
* **Bilingual UI (`English` / `Español`):** Auto-detects your OS locale (`QLocale.system().name()`) on first run and switches languages live via external JSON catalogs (`locales/`).
* **Simple & Advanced Modes:** Starts in clean **Simple Mode** (URL/search bar, preview, quality/format picker, output folder, Download) and toggles instantaneously to **Advanced Mode** (fragment threads, subtitles, SponsorBlock + local SmartSponsor transcript cutter, time trim, chapters, `-14 LUFS`, live DVR).
* **Unified `yt-dlp` Engine & Strict Cookie Priority:** Shared [`build_ydl_opts`](mpp/core.py) builder across Media Inspector, Transfer Queue, Transcript Extractor, and SmartSponsorDetector:
  * Strict mutual exclusion between external `cookies.txt` and browser cookies (when a valid `cookies.txt` is configured, the browser selector is visually disabled and `cookiesfrombrowser` is never passed; selecting `Ninguno` persists `""`).
  * Automatic UTF-8 BOM sanitization for `cookies.txt` and privacy-safe YouTube session validation (`LOGIN_INFO`/`SAPISID`) logged in the queue console.
  * YouTube 2026+ support with `remote_components=["ejs:github"]`, `js_runtimes={"deno": {}, "node": {}}`, and compatible `player_client=["tv", "web_safari", "web"]`.
* **Batch `.txt` Import (Interactive Preview), Smart Drag & Drop & Queue Recovery (`portable_data/queue.json` & `settings.json`):**
  * **Import list (.txt)** button available in both the top capture bar and the Transfer Queue, plus **Smart Drag & Drop**: dropping a `.txt` launches the batch import preview off the UI thread (`BatchImportWorker`), dropping a local video/audio file opens **FFmpeg Lab** with automatic FFprobe inspection, and dropping web links analyzes them immediately.
  * Reads UTF-8 (`errors="replace"`), strips BOM/whitespace, ignores blank lines and `#` comments, deduplicates preserving original order, and validates every URL through `SecurityGuard` anti-SSRF filtering (with a per-operation ephemeral DNS cache).
  * Shows an interactive **preview & confirmation dialog** (`BatchImportPreviewDialog`) summarizing valid URLs, skipped duplicates, ignored comments/blank lines, and invalid/blocked entries — complete with checkboxes, live search filter, and *Select all / Deselect all* controls before anything is enqueued or downloaded.
  * Enqueues each link independently, displaying batch progress in the queue UI (`[02/09]`) while keeping clean output filenames on disk (`windowsfilenames=True`, no numeric prefix). Includes one-click **Retry failed** and **Export failed (.txt)** (with `#` diagnostic comments, ready to re-import) in both the queue toolbar and right-click context menu.
  * Atomically persists pending items in `portable_data/queue.json` and immediately saves the selected **"When all queue downloads finish"** action (`queue_post_action`) in `portable_data/settings.json` so both survive restarts.
* **Resilient Fragmented Downloads & Windows Path Safety:**
  * Built-in resilience for long YouTube VODs and livestreams: `skip_unavailable_fragments=True`, `retries=15`, `fragment_retries=15`, `file_access_retries=5`, and automatic `concurrent_fragment_downloads=1` when using YouTube cookies to prevent mid-stream `403` / fragment failures.
  * Cross-platform filename safety (`windowsfilenames=True`, `restrictfilenames=False` to preserve accents/spaces while sanitizing forbidden Windows chars), bounded `%(title).80s` default template, dynamic Windows `MAX_PATH` guard, and automatic cleanup of orphan `.part` / `.part-Frag*` files on failure or **Force re-download**.
* **Smart Queue, Local Library & FFmpeg Lab:** Non-destructive defaults (`SponsorBlock`, `SmartSponsor`, `LUFS`, and full-playlist auto-downloads off by default), explicit `Already downloaded (skipped)` status, **Force re-download** (`--force-overwrites`), one-click **Show file**, indexed SQLite (`WAL` mode) history with `SHA-256` verification, lossless `.mp4`/`.mkv` remuxing, and Discord/WhatsApp size-target compression (`< 10/25/50 MB`).
* **Diagnostics, Security & Clean Lifecycle:** Smart error diagnostics (YouTube anti-bot vs. browser cookie locks, `No video formats found!`, Netscape `cookies.txt` format errors, DRM, unsupported URLs, Windows `[Errno 2]`, and live `Deno`/`Node.js` detection in **System & Security**), SSRF / DNS-rebinding guard (`SecurityGuard`), Zip-Slip defense, `SHA-256`-verified PyPI `yt-dlp` hot-swap updates with rollback, and clean child-process shutdown (`ProcessAndThreadRegistry`).

### 2. Quick Start

#### Option A — Portable Releases (Recommended)
Download ready-to-use self-contained packages from **[GitHub Releases](https://github.com/Zonbiusland/media-platform/releases)** (no external software required; bundles `FFmpeg`/`FFprobe`, `Deno`, `yt-dlp-ejs`, `locales/`, and `mpp/assets/`):
* **Windows (64-bit):** Extract `MediaPlatform-Windows-x64.zip` (preferably to a short path like `C:\MediaPlatform`) and double-click **`MediaPlatform.exe`**.
* **GNU/Linux (64-bit):**
  ```bash
  tar -xzf MediaPlatform-Linux-x64.tar.gz
  cd MediaPlatform
  ./MediaPlatform
  ```

<details>
<summary><strong>Integrity Verification (SHA-256 / GitHub Attestations) & Windows SmartScreen</strong></summary>

* **Windows (PowerShell):**
  ```powershell
  Get-FileHash .\MediaPlatform-Windows-x64.zip -Algorithm SHA256
  Get-FileHash .\MediaPlatform.exe -Algorithm SHA256
  ```
  Compare against `SHA256SUMS.txt` (or verify GitHub Build Attestations on public releases via `gh attestation verify MediaPlatform-Windows-x64.zip --owner Zonbiusland`).
* **GNU/Linux:**
  ```bash
  sha256sum -c SHA256SUMS.txt --ignore-missing
  ```
* **SmartScreen Notice:** Because this is free `GPLv3` software without a paid Authenticode certificate, Windows SmartScreen may warn on first launch. After checking the `SHA-256` hash, click **"More info" → "Run anyway"**.

</details>

#### Option B — Run from Source
```bash
git clone https://github.com/Zonbiusland/media-platform.git
cd media-platform

python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python descargador_definitivo.pyw
```
> **Note when running from source:** Install `FFmpeg`/`FFprobe` and `Deno` (≥ 2.3.0) or `Node.js` (≥ 22) in your system `PATH`, or drop their binaries into `portable_data/bin/`.

### 3. Quick Help / FAQ

* **Where is `portable_data/` stored?**
  Directly alongside the executable (`MediaPlatform.exe` / `MediaPlatform`) or inside the project root when running from source. It holds `settings.json`, `queue.json` (pending transfer queue persistence), `media_library.db`, hot-swapped `plugins/`, `bin/` (`ffmpeg`/`ffprobe`/`deno`), `cache/` (portable EJS cache, disabled in strict privacy mode), and `temp/`. Deleting or moving the folder keeps everything self-contained.
* **How do I update `yt-dlp`, `FFmpeg`, and `Deno`?**
  * **`yt-dlp`:** Open **System & Security → Update yt-dlp Engine Now** (or keep auto-update enabled). It downloads the official PyPI wheel, verifies its `SHA-256` digest, installs it into `portable_data/plugins/`, and supports one-click rollback.
  * **`FFmpeg` / `FFprobe` / `Deno`:** Portable builds already bundle them in `_internal/` and `portable_data/bin/`. Check **System & Security** to confirm all three are detected.
* **What should I do if YouTube shows an anti-bot check (`Sign in to confirm you're not a bot`)?**
  1. Open a **private / incognito window**, sign in to YouTube, navigate to `https://www.youtube.com/robots.txt`, export a Netscape `cookies.txt` file (e.g. with *Get cookies.txt LOCALLY*), and **close that private window without signing out** (this prevents YouTube from rotating/invalidating your `LOGIN_INFO` cookie).
  2. Load that file in **Settings & Network → External cookies.txt file** (the browser dropdown is automatically disabled to prevent browser-database lock errors).
  3. Check the `[Cookies]` and `[yt-dlp]` messages in the **Transfer Queue** log for instant diagnostics.
* **What if a download stops or already exists?**
  Use **Force re-download** in the queue — it automatically wipes orphaned `.part` / `.part-Frag*` files for that video from `portable_data/temp/` and starts cleanly with `--force-overwrites`.

### 4. Project Structure, Tests (`pytest`) & Adding a Language

```text
media-platform/
├── descargador_definitivo.pyw               # Entry point & SSL/PATH/plugin bootstrap
├── locales/                                 # External JSON catalogs (en.json, es.json)
├── mpp/
│   ├── __init__.py                          # Package exports & version (1.4.0)
│   ├── core.py                              # Settings, build_ydl_opts, batch parser, queue store, SecurityGuard, SQLite, FFmpeg
│   ├── workers.py                           # Async QThread workers (yt-dlp, BatchImportWorker, SmartSponsor, FFmpeg)
│   ├── themes.py                            # Dragon Forge / ergonomic QSS & asset loader
│   ├── i18n.py                              # Locale detection & translation loader
│   ├── ui.py                                # MainWindow, preview dialog & controller logic
│   ├── assets/                              # Dragon Forge visual assets
│   └── views/                               # Modular UI tabs (capturer, queue, library, ffmpeg_lab, settings)
└── tests/                                   # Automated pytest suite (94 tests)
    ├── test_batch_import_and_queue.py       # Batch .txt preview/import, anti-SSRF, post-action & queue.json persistence
    ├── test_cookies_and_youtube_opts.py     # Cookie priority, EJS/YouTube clients, BOM, Windows filenames & resilience
    ├── test_database.py                     # SQLite WAL & strict privacy mode
    ├── test_engine_update.py                # Hot-swap SHA-256, rollback, retry & overwrite flags
    ├── test_i18n.py                         # JSON parity, placeholders, locale detection & safe defaults
    ├── test_security.py                     # SSRF, redirect, Zip-Slip & path/template sanitization
    └── test_sponsor_detector.py             # Offline VTT/SRT SmartSponsor transcript detection
```

* **Run the test suite:**
  ```bash
  .venv/bin/pip install -r requirements-dev.txt
  QT_QPA_PLATFORM=offscreen .venv/bin/pytest -v
  ```
* **Add a new language (`locales/<code>.json`):**
  1. Copy `locales/en.json` to `locales/<code>.json` (e.g., `fr.json`) and translate every value while keeping all JSON keys and `{placeholders}` intact.
  2. Register `<code>` in `I18nManager.SUPPORTED_LANGUAGES`, `LANGUAGE_LABELS`, `detect_system_language()`, and `normalize_lang()` inside `mpp/i18n.py`.
  3. Add the language option to `combo_header_lang` (`mpp/ui.py`) and `combo_language` (`mpp/views/settings.py`), then run `pytest -v`.

---

## Documentación en Español (v1.4.0)

**Media Platform v1.4.0 ("Dragon Forge")** es una estación multimedia libre (`GPL-3.0-or-later`), portable y autocontenida para Windows y GNU/Linux, diseñada con foco en privacidad, seguridad, fiabilidad en descargas modernas de YouTube, descarga por lotes resiliente y posprocesado sin pérdida.

### 1. Características principales

* **Paquetes portables 100% autocontenidos (sin instalar nada extra):** Las Releases ya integran `FFmpeg`/`FFprobe`, el runtime JS oficial **Deno** (`MIT`, verificado por SHA-256 y añadido automáticamente al `PATH` desde `_internal/` y `portable_data/bin/`) y `yt-dlp[default]` + `yt-dlp-ejs` para descifrar firmas EJS de YouTube sin tener que instalar Python, FFmpeg, Deno ni Node.js.
* **Interfaz bilingüe (`Español` / `English`):** Detecta el idioma del sistema al iniciar (`QLocale.system().name()`) y permite cambiarlo en caliente desde la cabecera o ajustes mediante catálogos JSON (`locales/`).
* **Modo Simple y Modo Avanzado:** Arranca en **Modo Simple** (barra de enlace/búsqueda, vista previa, selector de calidad/formato, carpeta y Descargar) y cambia al instante a **Modo Avanzado** (hilos por fragmento, subtítulos, SponsorBlock + SmartSponsor local, recorte temporal, capítulos, `-14 LUFS` y DVR).
* **Constructor unificado de `yt-dlp` y prioridad estricta de `cookies.txt`:** Función compartida [`build_ydl_opts`](mpp/core.py) para el Inspector Multimedia, la Cola de Transferencias, el Extractor de Guiones y SmartSponsorDetector:
  * Exclusión mutua estricta entre `cookies.txt` y navegador: al cargar un `cookies.txt` válido se deshabilita visualmente el desplegable de navegador y nunca se envía `cookiesfrombrowser`; al seleccionar `Ninguno` se guarda `""`.
  * Limpieza automática de BOM UTF-8 en `cookies.txt` y comprobación segura de sesión YouTube (`LOGIN_INFO`/`SAPISID`) visible en el registro de la cola.
  * Compatibilidad YouTube 2026+ con `remote_components=["ejs:github"]`, `js_runtimes={"deno": {}, "node": {}}` y `player_client=["tv", "web_safari", "web"]`.
* **Importación por lotes `.txt` (vista previa interactiva), Drag & Drop inteligente y recuperación de cola (`portable_data/queue.json` y `settings.json`):**
  * Botón **Importar lista (.txt)** en la barra superior de captura y en la **Cola de Transferencias**, más **Drag & Drop inteligente**: soltar un `.txt` lanza la vista previa por lotes en segundo plano (`BatchImportWorker`), soltar un vídeo/audio local abre **Laboratorio FFmpeg** con inspección FFprobe automática y soltar enlaces web los analiza al instante.
  * Lee UTF-8 (`errors="replace"`), limpia BOM/espacios, ignora líneas vacías y comentarios `#`, elimina duplicados conservando el orden original y valida cada URL mediante `SecurityGuard` (anti-SSRF con caché DNS efímera por operación).
  * Abre un **diálogo interactivo de vista previa y confirmación** (`BatchImportPreviewDialog`) con recuento de URLs válidas, duplicados omitidos, comentarios/líneas vacías e inválidas/bloqueadas, junto con casillas por enlace, filtro en vivo y botones *Marcar todos / Desmarcar todos* antes de encolar o descargar.
  * Encola cada enlace de forma independiente mostrando el progreso del lote en la cola (`[02/09]`), manteniendo nombres de archivo limpios en disco sin prefijos numéricos (`windowsfilenames=True`). Incluye botones y acciones de menú contextual para **Reintentar fallidos** y **Exportar fallidos (.txt)** (con comentarios `#` de diagnóstico listos para reimportar).
  * Guarda atómicamente los ítems pendientes en `portable_data/queue.json` y persiste al instante en `portable_data/settings.json` la acción seleccionada en **"Al finalizar todas las descargas de la cola"** (`queue_post_action`), restaurándola tras cada reinicio.
* **Resiliencia en directos/VODs largos y nombres seguros en Windows:**
  * Opciones de resiliencia integradas: `skip_unavailable_fragments=True`, `retries=15`, `fragment_retries=15`, `file_access_retries=5` y limitación automática a `concurrent_fragment_downloads=1` cuando se usan cookies de YouTube para evitar bloqueos `403` o caídas a mitad de descarga.
  * Saneamiento compatible con Windows (`windowsfilenames=True`, `restrictfilenames=False` para conservar tildes y espacios saneando `:`, `?`, `*`, `"`, `<`, `>`, `|`, `/`, `\`), plantilla por defecto acotada `%(title).80s`, protección dinámica frente a `MAX_PATH` en Windows y limpieza automática de fragmentos huérfanos `.part` / `.part-Frag*` al fallar o al pulsar **Forzar redescarga**.
* **Cola inteligente, Videoteca SQLite y Laboratorio FFmpeg:** Valores no destructivos por defecto (`SponsorBlock`, `SmartSponsor`, `LUFS` y listas completas desactivados), estado explícito `Ya descargado (omitido)`, **Forzar redescarga** (`--force-overwrites`), botón directo **Mostrar archivo**, historial SQLite (`WAL`) con `SHA-256`, remultiplexado `.mp4`/`.mkv` sin pérdida y compresión por tamaño objetivo (`< 10/25/50 MB` para Discord/WhatsApp).
* **Diagnóstico, seguridad y ciclo de vida limpio:** Diagnóstico específico para bloqueo anti-bot de YouTube (sin falsos avisos de cookies del navegador ni auto-update falso), `No video formats found!`, `cookies.txt` no Netscape, DRM, URLs no soportadas, `[Errno 2]` de Windows y detección de `Runtime JS (Deno / Node)` en **Sistema y Seguridad**; protección anti-SSRF / DNS-rebinding (`SecurityGuard`), defensa Zip-Slip, actualización en caliente de `yt-dlp` con `SHA-256` y rollback, y cierre ordenado de subprocesos (`ProcessAndThreadRegistry`).

### 2. Guía rápida de uso

#### Opción A — Paquetes portables (Recomendado)
Descarga el paquete listo para usar desde **[GitHub Releases](https://github.com/Zonbiusland/media-platform/releases)** (sin instalar nada adicional; incluye `FFmpeg`/`FFprobe`, `Deno`, `yt-dlp-ejs`, `locales/` y `mpp/assets/`):
* **Windows (64 bits):** Descomprime `MediaPlatform-Windows-x64.zip` (recomendado en una ruta corta como `C:\MediaPlatform`) y ejecuta **`MediaPlatform.exe`**.
* **GNU/Linux (64 bits):**
  ```bash
  tar -xzf MediaPlatform-Linux-x64.tar.gz
  cd MediaPlatform
  ./MediaPlatform
  ```

<details>
<summary><strong>Verificación de integridad (SHA-256 / Attestations) y Windows SmartScreen</strong></summary>

* **Windows (PowerShell):**
  ```powershell
  Get-FileHash .\MediaPlatform-Windows-x64.zip -Algorithm SHA256
  Get-FileHash .\MediaPlatform.exe -Algorithm SHA256
  ```
  Compara los hashes con `SHA256SUMS.txt` (o verifica la procedencia en lanzamientos públicos con `gh attestation verify MediaPlatform-Windows-x64.zip --owner Zonbiusland`).
* **GNU/Linux:**
  ```bash
  sha256sum -c SHA256SUMS.txt --ignore-missing
  ```
* **Aviso de SmartScreen:** Al ser software libre `GPLv3` sin certificado comercial de pago, Windows SmartScreen puede mostrar un aviso preventivo la primera vez. Tras validar el `SHA-256`, pulsa **"Más información" → "Ejecutar de todas formas"**.

</details>

#### Opción B — Ejecución desde código fuente
```bash
git clone https://github.com/Zonbiusland/media-platform.git
cd media-platform

python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python descargador_definitivo.pyw
```
> **Nota al ejecutar desde fuente:** Instala `FFmpeg`/`FFprobe` y `Deno` (≥ 2.3.0) o `Node.js` (≥ 22) en el `PATH` del sistema, o coloca los binarios en `portable_data/bin/`.

### 3. Ayuda rápida / FAQ

* **¿Dónde se guarda `portable_data/`?**
  Junto al ejecutable (`MediaPlatform.exe` / `MediaPlatform`) o en la raíz del proyecto si ejecutas desde fuente. Contiene `settings.json`, `queue.json` (persistencia de cola pendiente), `media_library.db`, `plugins/`, `bin/` (`ffmpeg`/`ffprobe`/`deno`), `cache/` (caché portable EJS, desactivada en modo privacidad estricta) y `temp/`.
* **¿Cómo se actualizan `yt-dlp`, `FFmpeg` y `Deno`?**
  * **`yt-dlp`:** Desde **Sistema y Seguridad → Actualizar Motor yt-dlp Ahora** (o con auto-actualización activa). Descarga el wheel oficial de PyPI, valida su `SHA-256`, lo instala en `portable_data/plugins/` y permite rollback en un clic.
  * **`FFmpeg` / `FFprobe` / `Deno`:** Los paquetes portables ya los incluyen en `_internal/` y `portable_data/bin/`. Puedes comprobar en **Sistema y Seguridad** que todos aparecen detectados.
* **¿Qué hago si YouTube pide verificación anti-bot (`Sign in to confirm you're not a bot`)?**
  1. Abre una **ventana privada / incógnito**, inicia sesión en YouTube, entra en `https://www.youtube.com/robots.txt`, exporta `cookies.txt` en formato Netscape (p. ej. con *Get cookies.txt LOCALLY*) y **cierra esa ventana privada sin cerrar sesión** (así evitas que YouTube rote e invalide la cookie `LOGIN_INFO`).
  2. Carga el archivo en **Ajustes y Red → Archivo cookies.txt externo** (el selector de navegador se deshabilita automáticamente para evitar bloqueos de base de datos del navegador).
  3. Revisa las líneas `[Cookies]` y `[yt-dlp]` en el **Registro de Descarga** de la cola para diagnóstico inmediato.
* **¿Qué hago si una descarga se corta o ya existe?**
  Usa **Forzar redescarga** en la cola: limpia automáticamente los `.part` / `.part-Frag*` huérfanos de ese vídeo en `portable_data/temp/` y reinicia desde cero con `--force-overwrites`.

### 4. Estructura del proyecto, `pytest` y añadir un idioma

```text
media-platform/
├── descargador_definitivo.pyw               # Punto de entrada y arranque SSL/PATH/plugins
├── locales/                                 # Catálogos JSON externos (en.json, es.json)
├── mpp/
│   ├── __init__.py                          # Exportación del paquete y versión (1.4.0)
│   ├── core.py                              # Ajustes, build_ydl_opts, parser lotes, queue.json, SecurityGuard, SQLite, FFmpeg
│   ├── workers.py                           # Hilos QThread (yt-dlp, BatchImportWorker, SmartSponsor, FFmpeg)
│   ├── themes.py                            # Temas Dragon Forge / ergonómicos y carga de activos
│   ├── i18n.py                              # Detección de idioma y gestor de traducciones
│   ├── ui.py                                # MainWindow, diálogo vista previa y coordinador UI
│   ├── assets/                              # Activos visuales Dragon Forge
│   └── views/                               # Vistas modulares (capturer, queue, library, ffmpeg_lab, settings)
└── tests/                                   # Suite automatizada pytest (94 tests)
    ├── test_batch_import_and_queue.py       # Vista previa/importación .txt, anti-SSRF, acción post-cola y queue.json
    ├── test_cookies_and_youtube_opts.py     # Prioridad cookies, EJS/YouTube, BOM, nombres Windows y resiliencia
    ├── test_database.py                     # SQLite WAL y modo privacidad estricta
    ├── test_engine_update.py                # Hot-swap SHA-256, rollback, reintento y sobrescritura
    ├── test_i18n.py                         # Paridad JSON, marcadores, idioma y valores seguros
    ├── test_security.py                     # SSRF, redirecciones, Zip-Slip y sanitización de rutas
    └── test_sponsor_detector.py             # Detección offline VTT/SRT de SmartSponsor
```

* **Ejecutar los tests (`pytest`):**
  ```bash
  .venv/bin/pip install -r requirements-dev.txt
  QT_QPA_PLATFORM=offscreen .venv/bin/pytest -v
  ```
* **Añadir un nuevo idioma (`locales/<código>.json`):**
  1. Copia `locales/en.json` a `locales/<código>.json` (p. ej. `fr.json`) y traduce los textos manteniendo intactas todas las claves y variables `{...}`.
  2. Registra el código en `I18nManager.SUPPORTED_LANGUAGES`, `LANGUAGE_LABELS`, `detect_system_language()` y `normalize_lang()` dentro de `mpp/i18n.py`.
  3. Añade el idioma a `combo_header_lang` (`mpp/ui.py`) y `combo_language` (`mpp/views/settings.py`), y verifica ejecutando `pytest -v`.

---

## License / Licencia

Copyright (C) 2026 Media Platform Authors & Contributors.  
Repository / Repositorio oficial: [https://github.com/Zonbiusland/media-platform](https://github.com/Zonbiusland/media-platform)

This program is free software: you can redistribute it and/or modify it under the terms of the **GNU General Public License** as published by the Free Software Foundation, either **version 3** of the License, or (at your option) any later version (`GPL-3.0-or-later`). See [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for full details.
