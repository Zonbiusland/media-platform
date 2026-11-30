# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
import json
import os
import shutil
import stat
import pytest

import mpp.core as core_mod
import mpp.workers as workers_mod
import mpp.ui as ui_mod
from mpp.core import (
    CookieHelper,
    DiagnosticEngine,
    SettingsManager,
    build_ydl_opts,
    configure_portable_binary_paths,
    is_youtube_url,
    normalize_cookies_browser,
)
from mpp.workers import AnalyzerWorker, DownloadWorker


class TestBuildYdlOptsAndCookiesMutualExclusion:
    def test_cookie_file_takes_strict_priority_over_browser(self, tmp_path):
        cfile = tmp_path / "cookies.txt"
        cfile.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")

        opts = build_ydl_opts(
            {"cookies_file": str(cfile), "cookies_browser": "Chrome"},
            url="https://www.youtube.com/watch?v=DT9WhHNnl6g",
            base_opts={"cookiesfrombrowser": ("chrome",)},
        )
        assert opts.get("cookiefile") == str(cfile)
        assert "cookiesfrombrowser" not in opts

        # También soporta las claves alternativas cookie_file / browser
        opts_alt = build_ydl_opts(
            {"cookie_file": str(cfile), "browser": "Firefox"},
            url="https://www.youtube.com/watch?v=DT9WhHNnl6g",
        )
        assert opts_alt.get("cookiefile") == str(cfile)
        assert "cookiesfrombrowser" not in opts_alt

    @pytest.mark.parametrize("none_val", ["", "Ninguno", "ninguno", "None", "none", "desactivado", None])
    def test_ninguno_or_empty_browser_sets_no_cookies(self, none_val):
        opts = build_ydl_opts(
            {"cookies_file": "", "cookies_browser": none_val},
            url="https://www.youtube.com/watch?v=DT9WhHNnl6g",
            base_opts={"cookiesfrombrowser": ("chrome",), "cookiefile": "/nonexistent/cookies.txt"},
        )
        assert "cookiesfrombrowser" not in opts
        assert "cookiefile" not in opts

    def test_browser_used_only_when_cookie_file_absent_or_missing(self, tmp_path):
        missing_file = tmp_path / "does_not_exist.txt"
        opts = build_ydl_opts(
            {"cookies_file": str(missing_file), "cookies_browser": "Firefox"},
            url="https://www.youtube.com/watch?v=DT9WhHNnl6g",
        )
        assert opts.get("cookiesfrombrowser") == ("firefox",)
        assert "cookiefile" not in opts

    def test_youtube_ejs_and_player_clients_applied(self, tmp_path):
        cfile = tmp_path / "cookies.txt"
        cfile.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")

        opts = build_ydl_opts(
            {"cookies_file": str(cfile), "cookies_browser": ""},
            url="https://www.youtube.com/watch?v=DT9WhHNnl6g",
        )
        assert opts["remote_components"] == ["ejs:github"]
        assert opts["extractor_args"]["youtube"]["player_client"] == ["tv", "web_safari", "web"]
        assert "deno" in opts["js_runtimes"]
        assert "node" in opts["js_runtimes"]

        # Verificar compatibilidad real con yt_dlp.YoutubeDL instalado
        ydl = core_mod._OrigYoutubeDL(opts)
        assert "ejs:github" in ydl.params["remote_components"]
        assert ydl.params["extractor_args"]["youtube"]["player_client"] == ["tv", "web_safari", "web"]

    def test_non_youtube_url_does_not_inject_youtube_extractor_args(self):
        assert is_youtube_url("https://www.youtube.com/watch?v=DT9WhHNnl6g") is True
        assert is_youtube_url("https://youtu.be/DT9WhHNnl6g") is True
        assert is_youtube_url("ytsearch15:python") is True
        assert is_youtube_url("https://vimeo.com/123456") is False

        opts = build_ydl_opts(
            {"cookies_file": "", "cookies_browser": ""},
            url="https://vimeo.com/123456",
        )
        assert "extractor_args" not in opts
        assert "remote_components" not in opts


class TestInspectorAndDownloadWorkerConsistency:
    def test_analyzer_and_download_worker_build_identical_cookie_and_youtube_opts(self, tmp_path, monkeypatch):
        cfile = tmp_path / "cookies.txt"
        cfile.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
        out_media = tmp_path / "video.mp4"
        out_media.write_bytes(b"mp4-content")

        captured_opts = []

        class _CaptureYDL:
            def __init__(self, opts):
                self.opts = dict(opts)
                captured_opts.append(dict(opts))

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def extract_info(self, url, download=True):
                return {
                    "id": "DT9WhHNnl6g",
                    "title": "Test YouTube Video",
                    "uploader": "Channel",
                    "extractor_key": "Youtube",
                    "height": 1080,
                    "formats": [{"height": 1080, "fps": 60, "vcodec": "avc1", "acodec": "mp4a"}],
                    "filepath": str(out_media),
                }

        monkeypatch.setattr(workers_mod.yt_dlp, "YoutubeDL", _CaptureYDL)
        monkeypatch.setattr(core_mod.SecurityGuard, "validate_url", classmethod(lambda cls, u: (True, u)))

        shared_cfg = {
            "base_dir": str(tmp_path),
            "quality": "Mejor Calidad Disponible",
            "container": "MP4",
            "fragments": 4,
            "allow_playlist": False,
            "subtitles": False,
            "sub_langs": "Español (España) [es-ES]",
            "embed_subs": False,
            "trim_enabled": False,
            "trim_start": "00:00:00",
            "trim_end": "00:05:00",
            "embed_thumbnail": False,
            "sponsorblock": False,
            "smart_sponsor": False,
            "split_chapters": False,
            "live_from_start": False,
            "loudnorm": False,
            "naming_template": "%(title)s.%(ext)s",
            "auto_organize": False,
            "skip_duplicates": False,
            "overwrite_existing": False,
            "speed_limit_kb": 0,
            "proxy": "",
            "cookies_browser": "Chrome",
            "cookies_file": str(cfile),
            "privacy_mode": True,
            "auto_update_engine": False,
        }

        yt_url = "https://www.youtube.com/watch?v=DT9WhHNnl6g"

        # 1. Inspector Multimedia (AnalyzerWorker)
        analyzer_res = []
        analyzer = AnalyzerWorker(yt_url, shared_cfg["cookies_browser"], shared_cfg["cookies_file"], config=shared_cfg)
        analyzer.finished_signal.connect(analyzer_res.append)
        analyzer.run()
        assert len(analyzer_res) == 1
        inspector_opts = captured_opts[-1]

        # 2. Worker de Cola (DownloadWorker)
        dl_res = []
        worker = DownloadWorker("task-yt", yt_url, shared_cfg, None)
        worker.finished_signal.connect(lambda tid, ok, msg, meta: dl_res.append((tid, ok, msg, meta)))
        worker.run()
        assert len(dl_res) == 1 and dl_res[0][1] is True
        download_opts = captured_opts[-1]

        for opts in (inspector_opts, download_opts):
            assert opts.get("cookiefile") == str(cfile)
            assert "cookiesfrombrowser" not in opts
            assert opts.get("remote_components") == ["ejs:github"]
            assert opts.get("extractor_args", {}).get("youtube", {}).get("player_client") == [
                "tv", "web_safari", "web"
            ]


class TestSettingsPersistenceAndUI:
    def test_settings_manager_saves_empty_string_for_ninguno(self, tmp_path, monkeypatch):
        portable_dir = tmp_path / "portable_data"
        portable_dir.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(core_mod, "get_portable_data_dir", lambda: str(portable_dir))

        sm = SettingsManager()
        assert sm.data["cookies_browser"] == ""

        sm.save({"cookies_browser": "Chrome"})
        with open(sm.filepath, "r", encoding="utf-8") as f:
            assert json.load(f)["cookies_browser"] == "chrome"

        sm.save({"cookies_browser": "Ninguno"})
        with open(sm.filepath, "r", encoding="utf-8") as f:
            assert json.load(f)["cookies_browser"] == ""

        sm.save({"cookies_browser": None})
        with open(sm.filepath, "r", encoding="utf-8") as f:
            assert json.load(f)["cookies_browser"] == ""

        reloaded = SettingsManager()
        assert reloaded.data["cookies_browser"] == ""

    def test_settings_ui_persists_ninguno_and_disables_browser_with_cookie_file(self, tmp_path, monkeypatch):
        from PySide6.QtWidgets import QApplication

        portable_dir = tmp_path / "portable_data"
        portable_dir.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(core_mod, "get_portable_data_dir", lambda: str(portable_dir))
        monkeypatch.setattr(ui_mod, "get_portable_data_dir", lambda: str(portable_dir))

        cfile = tmp_path / "cookies.txt"
        cfile.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")

        app = QApplication.instance() or QApplication([])
        win = ui_mod.MainWindow(check_updates_on_start=False)
        try:
            # Cambiar navegador a Chrome y luego a Ninguno debe persistir "" inmediatamente
            idx_chrome = win.combo_cookies.findData("chrome")
            assert idx_chrome > 0
            win.combo_cookies.setCurrentIndex(idx_chrome)
            with open(win.settings.filepath, "r", encoding="utf-8") as f:
                assert json.load(f)["cookies_browser"] == "chrome"

            idx_none = win.combo_cookies.findData("")
            assert idx_none == 0
            win.combo_cookies.setCurrentIndex(idx_none)
            with open(win.settings.filepath, "r", encoding="utf-8") as f:
                assert json.load(f)["cookies_browser"] == ""

            # Cargar cookies.txt válido deshabilita visualmente combo_cookies
            win.ux_cookies_file_edit.setText(str(cfile))
            win.ux_cookies_file_edit.editingFinished.emit()
            assert win.combo_cookies.isEnabled() is False
            with open(win.settings.filepath, "r", encoding="utf-8") as f:
                saved = json.load(f)
                assert saved["cookies_file"] == str(cfile)
                assert saved["cookies_browser"] == ""

            # Recargar la ventana debe reflejar Ninguno y mantener deshabilitado combo_cookies
            win2 = ui_mod.MainWindow(check_updates_on_start=False)
            try:
                assert win2.combo_cookies.currentIndex() == 0
                assert win2.combo_cookies.currentText() == "Ninguno"
                assert win2.combo_cookies.isEnabled() is False
                assert win2.ux_cookies_file_edit.text() == str(cfile)

                # Limpiar cookies.txt reactiva combo_cookies
                win2.btn_clear_cf.click()
                assert win2.ux_cookies_file_edit.text() == ""
                assert win2.combo_cookies.isEnabled() is True
            finally:
                win2.close()
        finally:
            win.close()
            app.processEvents()


class TestPortableInternalPathAndDiagnostics:
    def test_configure_portable_binary_paths_adds_internal_to_path_for_deno(self, tmp_path, monkeypatch):
        app_root = tmp_path / "MediaPlatform"
        internal_dir = app_root / "_internal"
        internal_dir.mkdir(parents=True)
        portable_dir = app_root / "portable_data"
        portable_dir.mkdir(parents=True)

        fake_deno = internal_dir / ("deno.exe" if os.name == "nt" else "deno")
        fake_deno.write_text("#!/bin/sh\necho deno 2.5.0\n", encoding="utf-8")
        fake_deno.chmod(fake_deno.stat().st_mode | stat.S_IEXEC)

        monkeypatch.setattr(core_mod, "get_app_root_dir", lambda: str(app_root))
        monkeypatch.setattr(core_mod, "get_portable_data_dir", lambda: str(portable_dir))
        monkeypatch.setenv("PATH", "")

        added_first = configure_portable_binary_paths()
        assert str(internal_dir) in added_first
        assert os.environ["PATH"].split(os.pathsep)[0] == str(internal_dir)
        assert shutil.which("deno") == str(fake_deno)

        # Idempotente: segunda invocación no duplica rutas en PATH
        added_second = configure_portable_binary_paths()
        assert added_second == []

    def test_diagnostic_engine_detects_no_video_formats_and_cookie_copy_errors(self):
        causa, sol = DiagnosticEngine.analyze_error(
            "ERROR: [youtube] DT9WhHNnl6g: No video formats found!"
        )
        assert "formatos" in causa.lower()
        assert "deno" in sol.lower()
        assert "node" in sol.lower()
        assert "cookies" in sol.lower()

        causa_ck, sol_ck = DiagnosticEngine.analyze_error(
            "ERROR: Could not copy Chrome cookie database"
        )
        assert "cookies del navegador" in causa_ck.lower()
        assert "cookies.txt" in sol_ck.lower()

    def test_youtube_antibot_error_not_misdiagnosed_as_browser_cookie_or_extractor_bug(self, tmp_path, monkeypatch):
        portable_dir = tmp_path / "portable_data"
        portable_dir.mkdir(parents=True, exist_ok=True)
        cfile = tmp_path / "www.youtube.com_cookies.txt"
        cfile.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
        (portable_dir / "settings.json").write_text(
            json.dumps({"cookies_browser": "", "cookies_file": str(cfile)}),
            encoding="utf-8",
        )
        monkeypatch.setattr(core_mod, "get_portable_data_dir", lambda: str(portable_dir))

        yt_bot_err = (
            "ERROR: [youtube] DT9WhHNnl6g: Sign in to confirm you’re not a bot. "
            "Use --cookies-from-browser or --cookies for the authentication. "
            "See https://github.com/yt-dlp/yt-dlp/wiki/FAQ#how-do-i-pass-cookies-to-yt-dlp for how to manually pass cookies. "
            "Also see https://github.com/yt-dlp/yt-dlp/wiki/Extractors#exporting-youtube-cookies"
        )

        # 1. No debe disparar auto-update por contener 'wiki/Extractors'
        assert DownloadWorker._is_ytdlp_extractor_error(yt_bot_err) is False

        # 2. No debe reportar falsamente 'cookies del navegador'
        causa, sol = DiagnosticEngine.analyze_error(yt_bot_err)
        assert "navegador (bloqueado o cifrado" not in causa.lower()
        assert "anti-bot" in causa.lower()
        assert "cookies.txt" in causa.lower()
        assert "login_info" in sol.lower() or "caducado" in sol.lower()

    def test_bom_cookiefile_is_sanitized_for_ytdlp_and_auth_inspected(self, tmp_path, monkeypatch):
        from yt_dlp.cookies import YoutubeDLCookieJar

        portable_dir = tmp_path / "portable_data"
        portable_dir.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(core_mod, "get_portable_data_dir", lambda: str(portable_dir))

        bom_file = tmp_path / "www.youtube.com_cookies.txt"
        bom_file.write_bytes(
            b"\xef\xbb\xbf# Netscape HTTP Cookie File\n"
            b".youtube.com\tTRUE\t/\tTRUE\t2147483647\tLOGIN_INFO\tdummy_login\n"
            b".youtube.com\tTRUE\t/\tTRUE\t2147483647\tSAPISID\tdummy_sapisid\n"
        )

        info = CookieHelper.inspect_cookies_file(str(bom_file))
        assert info["exists"] is True
        assert info["has_bom"] is True
        assert info["valid_netscape"] is True
        assert info["yt_auth_ok"] is True

        opts = build_ydl_opts(
            {"cookies_file": str(bom_file), "cookies_browser": ""},
            url="https://www.youtube.com/watch?v=DT9WhHNnl6g",
        )
        assert "cookiesfrombrowser" not in opts
        jar = YoutubeDLCookieJar(opts["cookiefile"])
        jar.load()
        assert len(jar) == 2

    def test_safe_youtubedl_does_not_silently_drop_invalid_explicit_cookiefile(self, tmp_path):
        bad_file = tmp_path / "not_netscape.txt"
        bad_file.write_text('{"invalid": "json instead of netscape"}\n', encoding="utf-8")

        ydl = core_mod.SafeYoutubeDL({"cookiefile": str(bad_file)})
        assert ydl.params.get("cookiefile") == str(bad_file)
        with pytest.raises(Exception) as exc_info:
            _ = ydl.cookiejar
        causa, _sol = DiagnosticEngine.analyze_error(str(exc_info.value))
        assert "cookies.txt" in causa.lower()
        assert "netscape" in causa.lower()


class TestWindowsFilenamesAndTempCleanup:
    def test_build_ydl_opts_sets_windowsfilenames_and_sanitizes_colon_in_title(self, tmp_path):
        opts = build_ydl_opts(
            {"cookies_file": "", "cookies_browser": ""},
            url="https://www.youtube.com/watch?v=DT9WhHNnl6g",
            base_opts={"paths": {"home": str(tmp_path / "dl"), "temp": str(tmp_path / "tmp")}},
        )
        assert opts["windowsfilenames"] is True
        assert opts["restrictfilenames"] is False
        assert "%(title).80s" in opts["outtmpl"]["default"]
        assert (tmp_path / "dl").is_dir()
        assert (tmp_path / "tmp").is_dir()

        ydl = core_mod._OrigYoutubeDL(opts)
        info = {
            "id": "DT9WhHNnl6g",
            "title": '29-N en directo: ¿elección? * "Miguel Anxo" <Bastos> | análisis',
            "resolution": "1920x1080",
            "ext": "mp4",
        }
        prepared = ydl.prepare_filename(info)
        basename = os.path.basename(prepared)
        for forbidden in (":", "?", "*", '"', "<", ">", "|"):
            assert forbidden not in basename, f"Carácter prohibido '{forbidden}' presente en: {basename}"
        # Conserva tildes y espacios seguros (restrictfilenames=False)
        assert "elección" in basename
        assert " " in basename

    def test_orphan_temp_fragments_cleaned_on_force_redownload_and_failure(self, tmp_path, monkeypatch):
        portable_dir = tmp_path / "portable_data"
        temp_dir = portable_dir / "temp"
        temp_dir.mkdir(parents=True)
        dl_dir = tmp_path / "downloads_new"  # No existe aún; el worker debe crearla
        monkeypatch.setattr(core_mod, "get_portable_data_dir", lambda: str(portable_dir))

        assert core_mod.extract_video_id_from_url("https://www.youtube.com/watch?v=DT9WhHNnl6g") == "DT9WhHNnl6g"

        # Crear fragmentos huérfanos del vídeo objetivo y de otro vídeo distinto
        frag_target = temp_dir / "29-N en directo [1920x1080] [DT9WhHNnl6g].mp4.part-Frag193"
        part_target = temp_dir / "29-N en directo [1920x1080] [DT9WhHNnl6g].mp4.part"
        frag_other = temp_dir / "Otro video [1920x1080] [OTHERVID123].mp4.part-Frag5"
        for f in (frag_target, part_target, frag_other):
            f.write_bytes(b"partial")

        created_during_run = {"dirs_ok": False, "frags_cleaned_before_ydl": False}

        class _FailYDL:
            def __init__(self, opts):
                self.opts = opts

            def __enter__(self):
                created_during_run["dirs_ok"] = dl_dir.is_dir() and temp_dir.is_dir()
                created_during_run["frags_cleaned_before_ydl"] = (
                    not frag_target.exists() and not part_target.exists()
                )
                return self

            def __exit__(self, *args):
                return False

            def extract_info(self, url, download=True):
                # Simular fragmento nuevo dejado tras un fallo en mitad de la descarga
                (temp_dir / "nuevo [DT9WhHNnl6g].mp4.part-Frag194").write_bytes(b"broken")
                raise RuntimeError("Unable to download video: [Errno 2] No such file or directory")

        monkeypatch.setattr(workers_mod.yt_dlp, "YoutubeDL", _FailYDL)
        monkeypatch.setattr(core_mod.SecurityGuard, "validate_url", classmethod(lambda cls, u: (True, u)))

        cfg = {
            "base_dir": str(dl_dir),
            "quality": "Mejor Calidad Disponible",
            "container": "MP4",
            "fragments": 4,
            "allow_playlist": False,
            "subtitles": False,
            "sub_langs": "Español (España) [es-ES]",
            "embed_subs": False,
            "trim_enabled": False,
            "trim_start": "00:00:00",
            "trim_end": "00:05:00",
            "embed_thumbnail": False,
            "sponsorblock": False,
            "smart_sponsor": False,
            "split_chapters": False,
            "live_from_start": False,
            "loudnorm": False,
            "naming_template": "%(title)s [%(resolution)s] [%(id)s].%(ext)s",
            "auto_organize": False,
            "skip_duplicates": False,
            "overwrite_existing": True,
            "force_overwrite": True,
            "speed_limit_kb": 0,
            "proxy": "",
            "cookies_browser": "",
            "cookies_file": "",
            "privacy_mode": True,
            "auto_update_engine": False,
        }

        results = []
        w = DownloadWorker("task-clean", "https://www.youtube.com/watch?v=DT9WhHNnl6g", cfg, None)
        w.finished_signal.connect(lambda tid, ok, msg, meta: results.append((tid, ok, msg, meta)))
        w.run()

        assert created_during_run["dirs_ok"] is True
        assert created_during_run["frags_cleaned_before_ydl"] is True
        assert len(results) == 1 and results[0][1] is False
        # El fragmento creado durante el intento fallido también debe haberse limpiado
        assert not (temp_dir / "nuevo [DT9WhHNnl6g].mp4.part-Frag194").exists()
        # Los fragmentos de otro vídeo distinto no se tocan
        assert frag_other.exists()

    def test_diagnostic_engine_errno2_rule(self):
        err = (
            "Unable to download video: [Errno 2] No such file or directory: "
            "'C:\\Users\\Lucas\\Downloads\\MediaPlatform\\portable_data\\temp\\"
            "29-N en directo: la noche electoral con Miguel Anxo Bastos [1920x1080] [DT9WhHNnl6g].mp4.part-Frag193'"
        )
        causa, sol = DiagnosticEngine.analyze_error(err)
        assert "errno 2" in causa.lower()
        assert "windows" in sol.lower()
        assert "max_path" in sol.lower() or "longitud" in sol.lower()
        assert "portable_data/temp" in sol.lower()

    def test_fragment_resilience_options_and_youtube_cookies_concurrency_cap(self, tmp_path):
        cfile = tmp_path / "cookies.txt"
        cfile.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")

        # YouTube CON cookies -> concurrencia limitada a 1 y opciones de resiliencia activas
        yt_cookie_opts = build_ydl_opts(
            {"cookies_file": str(cfile), "cookies_browser": ""},
            url="https://www.youtube.com/watch?v=DT9WhHNnl6g",
            base_opts={"concurrent_fragment_downloads": 4},
        )
        assert yt_cookie_opts["skip_unavailable_fragments"] is True
        assert yt_cookie_opts["fragment_retries"] == 15
        assert yt_cookie_opts["retries"] == 15
        assert yt_cookie_opts["file_access_retries"] == 5
        assert yt_cookie_opts["concurrent_fragment_downloads"] == 1

        # YouTube SIN cookies -> respeta los hilos pedidos y mantiene resiliencia
        yt_no_cookie_opts = build_ydl_opts(
            {"cookies_file": "", "cookies_browser": ""},
            url="https://www.youtube.com/watch?v=DT9WhHNnl6g",
            base_opts={"concurrent_fragment_downloads": 4},
        )
        assert yt_no_cookie_opts["concurrent_fragment_downloads"] == 4
        assert yt_no_cookie_opts["skip_unavailable_fragments"] is True
        assert yt_no_cookie_opts["fragment_retries"] == 15
        assert yt_no_cookie_opts["retries"] == 15
        assert yt_no_cookie_opts["file_access_retries"] == 5

        # Sitio externo CON cookies -> no capa concurrencia de fragmentos
        vimeo_opts = build_ydl_opts(
            {"cookies_file": str(cfile), "cookies_browser": ""},
            url="https://vimeo.com/123456",
            base_opts={"concurrent_fragment_downloads": 4},
        )
        assert vimeo_opts["concurrent_fragment_downloads"] == 4



