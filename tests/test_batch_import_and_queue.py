# -*- coding: utf-8 -*-
"""Pruebas de importación de listas .txt por lotes, resiliencia de cola y persistencia queue.json."""
import json
import os
import socket
import time

import pytest
import yt_dlp
from PySide6.QtCore import QEventLoop, QMimeData, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QLabel, QMessageBox

import mpp.core as core_mod
import mpp.ui as ui_mod
import mpp.workers as workers_mod
from mpp.core import (
    DiagnosticEngine,
    QueuePersistenceManager,
    SettingsManager,
    build_ydl_opts,
    format_batch_naming_template,
    format_failed_batch_txt,
    normalize_queue_post_action,
    parse_batch_txt_file,
)
from mpp.workers import BatchImportWorker


def _mock_public_dns(host, port, *args, **kwargs):
    """Simula resolución DNS pública en entornos sin red sin alterar el bloqueo real de IPs locales."""
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", int(port or 443)))]


def _wait_for(condition_fn, timeout_ms: int = 3000):
    app = QApplication.instance() or QApplication([])
    deadline = time.monotonic() + (timeout_ms / 1000.0)
    while time.monotonic() < deadline:
        app.processEvents()
        if condition_fn():
            return True
        time.sleep(0.02)
    app.processEvents()
    return bool(condition_fn())


class TestBatchTxtParser:
    def test_parses_utf8_replace_bom_comments_dedup_and_anti_ssrf(self, tmp_path, monkeypatch):
        monkeypatch.setattr(socket, "getaddrinfo", _mock_public_dns)

        txt_file = tmp_path / "lote.txt"
        raw_bytes = (
            b"\xef\xbb\xbf"
            b"# Comentario con byte inv\xfflido UTF-8\n"
            b"   \n"
            b"  https://www.youtube.com/watch?v=video_uno_01  \n"
            b"\t# otro comentario\n"
            b"http://127.0.0.1/interno.mp4\n"
            b"http://[::1]:8000/loopback.m3u8\n"
            b"http://localhost/local.mp4\n"
            b"http://192.168.1.10/privado.mp4\n"
            b"file:///etc/passwd\n"
            b"ftp://example.com/archivo.mp4\n"
            b"linea_no_es_url\n"
            b"https://www.youtube.com/watch?v=video_dos_02\n"
            b"https://www.youtube.com/watch?v=video_uno_01\n"
            b"https://vimeo.com/123456789\n"
        )
        txt_file.write_bytes(raw_bytes)

        parsed = parse_batch_txt_file(str(txt_file))
        assert parsed["valid_urls"] == [
            "https://www.youtube.com/watch?v=video_uno_01",
            "https://www.youtube.com/watch?v=video_dos_02",
            "https://vimeo.com/123456789",
        ]
        assert [it["url"] for it in parsed["valid_items"]] == parsed["valid_urls"]
        assert [it["line"] for it in parsed["valid_items"]] == [3, 12, 14]
        assert parsed["duplicate_count"] == 1
        assert parsed["comment_lines"] == 2
        assert parsed["empty_lines"] == 1
        assert parsed["ignored_lines"] == 3
        assert len(parsed["rejected_items"]) == 7

        rejected_raws = [item["raw"] for item in parsed["rejected_items"]]
        assert "http://127.0.0.1/interno.mp4" in rejected_raws
        assert "http://[::1]:8000/loopback.m3u8" in rejected_raws
        assert "http://localhost/local.mp4" in rejected_raws
        assert "file:///etc/passwd" in rejected_raws

    def test_empty_or_only_comments_returns_zero_valid_urls(self, tmp_path):
        txt_file = tmp_path / "vacio.txt"
        txt_file.write_text("# Solo comentarios\n\n   \n# Nada válido\nhttp://127.0.0.1/bloqueado\n", encoding="utf-8")

        parsed = parse_batch_txt_file(str(txt_file))
        assert parsed["valid_urls"] == []
        assert len(parsed["rejected_items"]) == 1

    def test_batch_naming_template_and_windowsfilenames(self):
        tpl = format_batch_naming_template("%(title).120B.%(ext)s", batch_index=1, batch_pad=2)
        assert not tpl.startswith("01 - ")
        assert tpl == "%(title).120B.%(ext)s"

        tpl_100 = format_batch_naming_template("%(title).80s.%(ext)s", batch_index=7, batch_pad=3)
        assert not tpl_100.startswith("007 - ")
        assert tpl_100 == "%(title).80s.%(ext)s"

        opts = build_ydl_opts(
            {"naming_template": "%(title).80s [%(id)s].%(ext)s", "batch_index": 2, "batch_pad": 2},
            url="https://www.youtube.com/watch?v=abc12345678",
        )
        assert opts["windowsfilenames"] is True
        assert not opts["outtmpl"]["default"].startswith("02 - ")
        assert opts["outtmpl"]["default"] == "%(title).80s [%(id)s].%(ext)s"

        with yt_dlp.YoutubeDL(opts) as ydl:
            fname = ydl.prepare_filename({
                "id": "abc12345678",
                "title": "Episodio 2: Título con: caracteres prohibidos?",
                "ext": "mp4",
            })
        base = os.path.basename(fname)
        assert not base.startswith("02 - ")
        assert base.startswith("Episodio 2")
        assert ":" not in base
        assert "?" not in base


class TestBatchImportWorkerAndPersistence:
    def test_batch_import_worker_runs_asynchronously(self, tmp_path, monkeypatch):
        monkeypatch.setattr(socket, "getaddrinfo", _mock_public_dns)
        app = QApplication.instance() or QApplication([])

        txt_file = tmp_path / "async_list.txt"
        txt_file.write_text(
            "# Lista de prueba\n"
            "https://93.184.216.34/v1\n"
            "https://93.184.216.34/v2\n"
            "http://127.0.0.1/blocked\n",
            encoding="utf-8",
        )

        received = {}
        loop = QEventLoop()
        worker = BatchImportWorker(str(txt_file))

        def _on_done(res):
            received["result"] = res
            loop.quit()

        worker.finished_signal.connect(_on_done)
        QTimer.singleShot(3000, loop.quit)
        worker.start()
        loop.exec()
        worker.wait(1000)

        assert "result" in received
        assert received["result"]["valid_urls"] == [
            "https://93.184.216.34/v1",
            "https://93.184.216.34/v2",
        ]
        assert len(received["result"]["rejected_items"]) == 1

    def test_queue_persistence_roundtrip_and_ssrf_revalidation(self, tmp_path):
        qfile = tmp_path / "portable_data" / "queue.json"
        store = QueuePersistenceManager(str(qfile))

        saved_ok = store.save_pending([
            {
                "url": "https://93.184.216.34/item1",
                "state": "queued",
                "batch_id": "b1",
                "batch_index": 1,
                "batch_total": 2,
                "batch_pad": 2,
                "config": {"quality": "1080p", "container": "MP4", "batch_index": 1, "batch_pad": 2},
            },
            {
                "url": "https://93.184.216.34/item2",
                "state": "running",
                "batch_id": "b1",
                "batch_index": 2,
                "batch_total": 2,
                "batch_pad": 2,
                "config": {"quality": "1080p", "container": "MP4", "batch_index": 2, "batch_pad": 2},
            },
            {
                "url": "https://93.184.216.34/already_done",
                "state": "completed",
                "config": {"quality": "1080p"},
            },
        ])
        assert saved_ok is True
        assert qfile.is_file()

        # Inyectar una URL loopback manualmente en queue.json para verificar re-validación anti-SSRF
        raw_payload = json.loads(qfile.read_text(encoding="utf-8"))
        assert len(raw_payload["items"]) == 2
        raw_payload["items"].append({"url": "http://127.0.0.1/injected", "state": "queued", "config": {}})
        raw_payload["items"].append({"url": "http://[::1]/injected6", "state": "queued", "config": {}})
        qfile.write_text(json.dumps(raw_payload), encoding="utf-8")

        restored = store.load_pending()
        assert [i["url"] for i in restored] == [
            "https://93.184.216.34/item1",
            "https://93.184.216.34/item2",
        ]
        assert restored[0]["batch_index"] == 1
        assert restored[1]["batch_index"] == 2
        assert restored[1]["state"] == "queued"

    def test_diagnostic_engine_rules_for_drm_unsupported_ssrf_and_network(self):
        c_drm, s_drm = DiagnosticEngine.analyze_error("ERROR: This video is DRM protected (Widevine)")
        assert "DRM" in c_drm
        assert s_drm

        c_unsup, s_unsup = DiagnosticEngine.analyze_error("ERROR: Unsupported URL: https://example.com/page")
        assert "no soportada" in c_unsup.lower()
        assert s_unsup

        c_ssrf, s_ssrf = DiagnosticEngine.analyze_error("Dirección IP privada, loopback o reservada bloqueada (127.0.0.1).")
        assert "seguridad" in c_ssrf.lower() or "anti-ssrf" in c_ssrf.lower()
        assert s_ssrf

        c_net, s_net = DiagnosticEngine.analyze_error("urlopen error [Errno 110] Connection timed out")
        assert "red" in c_net.lower() or "conexión" in c_net.lower()
        assert s_net


class _FakeBatchDownloadWorker(QThread):
    progress_signal = Signal(str, float, str, str, str)
    log_signal = Signal(str, str)
    finished_signal = Signal(str, bool, str, dict)

    outcomes_by_url = {}

    def __init__(self, task_id, url, config, ffmpeg_path=""):
        super().__init__()
        self.task_id = task_id
        self.url = url
        self.config = dict(config or {})
        self.ffmpeg_path = ffmpeg_path
        self.is_cancelled = False
        self.is_paused = False

    def cleanup_partials(self):
        pass

    def run(self):
        ok, msg, meta = self.outcomes_by_url.get(
            self.url,
            (True, "Completado", {"title": "Vídeo OK", "filepath": "", "resolution": "1080p", "sha256": "ok", "filesize_mb": 1.0, "platform": "Web", "url": self.url}),
        )
        self.finished_signal.emit(self.task_id, ok, msg, dict(meta))


class TestMainWindowBatchWorkflow:
    def _patch_portable(self, tmp_path, monkeypatch):
        portable_dir = tmp_path / "portable_data"
        portable_dir.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(core_mod, "get_portable_data_dir", lambda: str(portable_dir))
        monkeypatch.setattr(ui_mod, "get_portable_data_dir", lambda: str(portable_dir))
        monkeypatch.setattr(workers_mod, "get_portable_data_dir", lambda: str(portable_dir))
        return portable_dir

    def test_empty_txt_shows_warning_and_enqueues_nothing(self, tmp_path, monkeypatch):
        self._patch_portable(tmp_path, monkeypatch)
        txt_file = tmp_path / "empty.txt"
        txt_file.write_text("# Solo comentario\n\nhttp://127.0.0.1/blocked\n", encoding="utf-8")

        warnings = []
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(txt_file), "Listas (*.txt)"))
        monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text, *a: warnings.append((title, text)))

        app = QApplication.instance() or QApplication([])
        win = ui_mod.MainWindow(check_updates_on_start=False)
        try:
            assert hasattr(win, "btn_import_txt_omni")
            assert hasattr(win, "btn_import_txt")

            win.import_batch_file()
            assert _wait_for(lambda: len(warnings) == 1, timeout_ms=3000)
            assert win.table_queue.rowCount() == 0
            assert len(win.task_info) == 0
        finally:
            win._force_quit = True
            win.close()
            app.processEvents()

    def test_batch_import_continues_after_drm_and_unsupported_errors_without_blocking(self, tmp_path, monkeypatch):
        self._patch_portable(tmp_path, monkeypatch)
        monkeypatch.setattr(socket, "getaddrinfo", _mock_public_dns)

        u1 = "https://93.184.216.34/drm_video"
        u2 = "https://93.184.216.34/unsupported_page"
        u3 = "https://93.184.216.34/good_video"

        txt_file = tmp_path / "lote_mixto.txt"
        txt_file.write_text(
            "# Lote de prueba\n"
            f"{u1}\n"
            "http://127.0.0.1/ssrf_attempt\n"
            f"{u2}\n"
            f"{u1}\n"
            f"{u3}\n",
            encoding="utf-8",
        )

        _FakeBatchDownloadWorker.outcomes_by_url = {
            u1: (False, "ERROR: This video is DRM protected", {}),
            u2: (False, "ERROR: Unsupported URL: https://93.184.216.34/unsupported_page", {}),
            u3: (True, "Completado", {
                "title": "Video Final Exitoso",
                "filepath": str(tmp_path / "Video Final Exitoso.mp4"),
                "resolution": "1080p",
                "sha256": "abc",
                "filesize_mb": 12.5,
                "platform": "Web",
                "url": u3,
            }),
        }
        monkeypatch.setattr(ui_mod, "DownloadWorker", _FakeBatchDownloadWorker)

        critical_popups = []
        monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: critical_popups.append(a))
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(txt_file), "Listas (*.txt)"))

        app = QApplication.instance() or QApplication([])
        win = ui_mod.MainWindow(check_updates_on_start=False)
        preview_calls = []

        def _accept_preview(dlg_self):
            preview_calls.append({
                "valid": dlg_self.lbl_stat_valid.text(),
                "queue_rows_before_confirm": win.table_queue.rowCount(),
            })
            assert win.table_queue.rowCount() == 0
            return QDialog.Accepted

        monkeypatch.setattr(ui_mod.BatchImportPreviewDialog, "exec", _accept_preview)

        try:
            win.spin_max_concurrent.setValue(1)
            win.import_batch_file()

            # Esperar a que las 3 tareas terminen (2 con error diagnosticado, 1 completada)
            assert _wait_for(
                lambda: len(win.task_info) == 3
                and all(info["state"] in ("completed", "error") for info in win.task_info.values()),
                timeout_ms=4000,
            )
            assert len(preview_calls) == 1
            assert preview_calls[0]["valid"] == "3"
            assert preview_calls[0]["queue_rows_before_confirm"] == 0

            # Ningún diálogo modal bloqueante debió detener el lote
            assert critical_popups == []

            by_url = {info["url"]: info for info in win.task_info.values()}
            assert by_url[u1]["state"] == "error"
            assert "DRM" in by_url[u1]["diagnostic"]["cause"]
            assert by_url[u1]["batch_index"] == 1
            assert by_url[u1]["batch_total"] == 3

            assert by_url[u2]["state"] == "error"
            assert "no soportada" in by_url[u2]["diagnostic"]["cause"].lower()
            assert by_url[u2]["batch_index"] == 2
            assert by_url[u2]["batch_total"] == 3

            assert by_url[u3]["state"] == "completed"
            assert by_url[u3]["batch_index"] == 3
            assert by_url[u3]["batch_total"] == 3

            # La cola conserva el progreso de lote [03/03] en la UI (sin prefijar el archivo en disco)
            row3 = next(r for r in range(win.table_queue.rowCount()) if win.table_queue.item(r, 0).text().startswith("[03/03] "))
            assert win.table_queue.item(row3, 0).text() == "[03/03] Video Final Exitoso"
            assert win.table_queue.item(row3, 3).text() == "SHA-256 OK"

            # Verificar que la columna "Estado / Acción" no solapa texto del QTableWidgetItem detrás del badge
            status_item = win.table_queue.item(row3, 4)
            assert status_item is not None
            assert status_item.text() == ""
            assert status_item.data(Qt.UserRole + 1) == "completed"

            status_cell_widget = win.table_queue.cellWidget(row3, 4)
            assert status_cell_widget is not None
            badges = [lbl for lbl in status_cell_widget.findChildren(QLabel) if lbl.objectName() == "StatusBadge"]
            assert len(badges) == 1
            assert badges[0].property("statusKind") == "completed"
            assert badges[0].text() in ("Completado", "Completed")

            # La selección de filas en QTableWidget no debe usar el rojo acento (#C82333)
            win.table_queue.selectRow(row3)
            qss_txt = win.styleSheet()
            assert "selection-background-color: #C82333;" not in qss_txt.split("/* ── Tablas (Cola y Videoteca) ── */")[1].split("/* ── Consolas")[0]

            # El log registra el intento SSRF bloqueado y los diagnósticos de error
            log_text = win.txt_download_log.toPlainText()
            assert "127.0.0.1" in log_text
            assert "DRM" in log_text
        finally:
            win._force_quit = True
            win.close()
            app.processEvents()

    def test_batch_import_preview_cancel_does_not_enqueue_or_download(self, tmp_path, monkeypatch):
        portable_dir = self._patch_portable(tmp_path, monkeypatch)
        monkeypatch.setattr(socket, "getaddrinfo", _mock_public_dns)

        u1 = "https://93.184.216.34/preview_one"
        u2 = "https://93.184.216.34/preview_two"
        u3 = "https://93.184.216.34/preview_three"

        txt_file = tmp_path / "preview_lote.txt"
        txt_file.write_text(
            "# Primer comentario\n"
            "\n"
            f"{u1}\n"
            "linea_invalida_sin_esquema\n"
            "# Segundo comentario\n"
            f"{u2}\n"
            "http://127.0.0.1/blocked_loopback\n"
            f"{u1}\n"
            f"{u3}\n",
            encoding="utf-8",
        )

        started_workers = []

        class _SpyDownloadWorker(_FakeBatchDownloadWorker):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                started_workers.append(args)

        monkeypatch.setattr(ui_mod, "DownloadWorker", _SpyDownloadWorker)
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(txt_file), "Listas (*.txt)"))

        app = QApplication.instance() or QApplication([])
        win = ui_mod.MainWindow(check_updates_on_start=False)
        captured = {}

        def _reject_preview(dlg_self):
            assert win.table_queue.rowCount() == 0
            assert len(win.task_info) == 0
            captured["valid"] = dlg_self.lbl_stat_valid.text()
            captured["duplicates"] = dlg_self.lbl_stat_duplicates.text()
            captured["ignored"] = dlg_self.lbl_stat_ignored.text()
            captured["rejected"] = dlg_self.lbl_stat_rejected.text()
            captured["valid_rows"] = [
                (
                    dlg_self.table_valid.item(r, 0).text(),
                    dlg_self.table_valid.item(r, 1).text(),
                    dlg_self.table_valid.item(r, 2).text(),
                )
                for r in range(dlg_self.table_valid.rowCount())
            ]
            captured["rejected_rows"] = [
                (
                    dlg_self.table_rejected.item(r, 1).text(),
                    dlg_self.table_rejected.item(r, 2).text(),
                )
                for r in range(dlg_self.table_rejected.rowCount())
            ]
            return QDialog.Rejected

        monkeypatch.setattr(ui_mod.BatchImportPreviewDialog, "exec", _reject_preview)

        try:
            win.import_batch_file()
            assert _wait_for(
                lambda: "valid" in captured and win.batch_import_worker is None,
                timeout_ms=3000,
            )

            assert captured["valid"] == "3"
            assert captured["duplicates"] == "1"
            assert captured["ignored"] == "3"
            assert captured["rejected"] == "2"

            assert captured["valid_rows"] == [
                ("[01/03]", "3", u1),
                ("[02/03]", "6", u2),
                ("[03/03]", "9", u3),
            ]
            rejected_raws = [raw for raw, _reason in captured["rejected_rows"]]
            assert "linea_invalida_sin_esquema" in rejected_raws
            assert "http://127.0.0.1/blocked_loopback" in rejected_raws

            assert win.table_queue.rowCount() == 0
            assert len(win.task_info) == 0
            assert started_workers == []
            assert not (portable_dir / "queue.json").exists()
        finally:
            win._force_quit = True
            win.close()
            app.processEvents()

    def test_queue_post_action_persistence_across_restarts_and_execution(self, tmp_path, monkeypatch):
        portable_dir = self._patch_portable(tmp_path, monkeypatch)

        assert normalize_queue_post_action("notify") == "notify"
        assert normalize_queue_post_action("OPEN_DIR") == "open_dir"
        assert normalize_queue_post_action("Abrir carpeta de descargas automáticamente") == "open_dir"
        assert normalize_queue_post_action("Close Media Platform") == "quit"
        assert normalize_queue_post_action("Suspender el equipo (Sleep)") == "sleep"
        assert normalize_queue_post_action("Shut down computer (60s)") == "shutdown"
        assert normalize_queue_post_action("desconocido") == "notify"

        app = QApplication.instance() or QApplication([])
        settings_path = portable_dir / "settings.json"

        # Sesión 1: valor por defecto -> cambiar a 'open_dir' -> debe guardarse al instante en portable_data/settings.json
        win1 = ui_mod.MainWindow(check_updates_on_start=False)
        try:
            assert win1.combo_post_action.currentData() == "notify"
            idx_open = win1.combo_post_action.findData("open_dir")
            assert idx_open >= 0
            win1.combo_post_action.setCurrentIndex(idx_open)
            app.processEvents()

            saved_1 = json.loads(settings_path.read_text(encoding="utf-8"))
            assert saved_1["queue_post_action"] == "open_dir"
        finally:
            win1._force_quit = True
            win1.close()
            app.processEvents()

        # Sesión 2: restaurar sin tocar el desplegable y volver a cerrar
        win2 = ui_mod.MainWindow(check_updates_on_start=False)
        try:
            assert win2.combo_post_action.currentData() == "open_dir"
            assert win2._selected_post_action() == "open_dir"
        finally:
            win2._force_quit = True
            win2.close()
            app.processEvents()

        # Sesión 3: sigue intacto y se aplica al finalizar la cola; luego cambiar a 'quit'
        win3 = ui_mod.MainWindow(check_updates_on_start=False)
        try:
            assert win3.combo_post_action.currentData() == "open_dir"
            opened_urls = []
            monkeypatch.setattr(QDesktopServices, "openUrl", lambda qurl: opened_urls.append(qurl.toLocalFile()) or True)
            win3.task_info = {"t1": {"state": "completed", "url": "https://93.184.216.34/ok"}}
            win3.workers = {}
            win3._check_post_queue_action()
            assert len(opened_urls) == 1
            assert os.path.realpath(opened_urls[0]) == os.path.realpath(win3.download_dir)

            idx_quit = win3.combo_post_action.findData("quit")
            assert idx_quit >= 0
            win3.combo_post_action.setCurrentIndex(idx_quit)
            app.processEvents()
        finally:
            win3._force_quit = True
            win3.close()
            app.processEvents()

        # Sesión 4: 'quit' persistido y aplicado al terminar la cola
        win4 = ui_mod.MainWindow(check_updates_on_start=False)
        try:
            assert win4.combo_post_action.currentData() == "quit"
            quit_calls = []
            monkeypatch.setattr(win4, "quit_application", lambda: quit_calls.append(True))
            win4.task_info = {"t2": {"state": "completed", "url": "https://93.184.216.34/ok2"}}
            win4.workers = {}
            win4._check_post_queue_action()
            assert quit_calls == [True]
        finally:
            win4._force_quit = True
            win4.close()
            app.processEvents()

    def test_pending_queue_persists_to_queue_json_and_restores_on_restart(self, tmp_path, monkeypatch):
        portable_dir = self._patch_portable(tmp_path, monkeypatch)
        monkeypatch.setattr(socket, "getaddrinfo", _mock_public_dns)

        u1 = "https://93.184.216.34/pending_1"
        u2 = "https://93.184.216.34/pending_2"

        app = QApplication.instance() or QApplication([])
        win1 = ui_mod.MainWindow(check_updates_on_start=False)
        try:
            win1.add_download_task(
                u1,
                batch_meta={"batch_id": "lot1", "batch_index": 1, "batch_total": 2, "batch_pad": 2},
                auto_process=False,
                persist=False,
            )
            win1.add_download_task(
                u2,
                batch_meta={"batch_id": "lot1", "batch_index": 2, "batch_total": 2, "batch_pad": 2},
                auto_process=False,
                persist=True,
            )
            qjson_path = portable_dir / "queue.json"
            assert qjson_path.is_file()
            saved = json.loads(qjson_path.read_text(encoding="utf-8"))
            assert [it["url"] for it in saved["items"]] == [u1, u2]
        finally:
            win1._force_quit = True
            win1.close()
            app.processEvents()

        # Al abrir una nueva instancia, debe restaurar los 2 ítems pendientes con su numeración de lote
        win2 = ui_mod.MainWindow(check_updates_on_start=False)
        try:
            assert win2.table_queue.rowCount() == 2
            assert win2.table_queue.item(0, 0).text() == f"[01/02] {u1}"
            assert win2.table_queue.item(1, 0).text() == f"[02/02] {u2}"
            restored_urls = [info["url"] for info in win2.task_info.values()]
            assert restored_urls == [u1, u2]
            assert all(info["state"] == "queued" for info in win2.task_info.values())
        finally:
            win2._force_quit = True
            win2.close()
            app.processEvents()

    def test_batch_parser_uses_scoped_dns_cache_without_weakening_ssrf(self, tmp_path, monkeypatch):
        dns_calls = []

        def _counting_dns(host, port, *args, **kwargs):
            dns_calls.append((host, port))
            if host == "rebind.evil.test":
                return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", int(port or 443)))]
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", int(port or 443)))]

        monkeypatch.setattr(socket, "getaddrinfo", _counting_dns)

        lines = [f"https://www.youtube.com/watch?v=vid_{i:03d}" for i in range(40)]
        lines.append("http://127.0.0.1/blocked_loopback")
        lines.append("https://rebind.evil.test/internal")
        lines.append("https://rebind.evil.test/internal2")
        txt_file = tmp_path / "large_dns.txt"
        txt_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

        parsed = parse_batch_txt_file(str(txt_file))
        assert len(parsed["valid_urls"]) == 40
        assert len(parsed["rejected_items"]) == 3
        # www.youtube.com y rebind.evil.test se resuelven solo una vez cada uno durante el lote
        assert dns_calls.count(("www.youtube.com", 443)) == 1
        assert dns_calls.count(("rebind.evil.test", 443)) == 1

        # Al salir del lote, la caché DNS queda limpia (no persiste entre operaciones -> defensa DNS rebinding)
        assert getattr(core_mod.SecurityGuard._dns_cache_tls, "cache", None) is None
        ok_after, _ = core_mod.SecurityGuard.validate_url("https://www.youtube.com/watch?v=after_batch")
        assert ok_after is True
        assert dns_calls.count(("www.youtube.com", 443)) == 2

    def test_live_progress_reuses_widgets_and_idle_monitors_stay_off(self, tmp_path, monkeypatch):
        self._patch_portable(tmp_path, monkeypatch)
        app = QApplication.instance() or QApplication([])
        win = ui_mod.MainWindow(check_updates_on_start=False)
        try:
            # El monitor de portapapeles desactivado no mantiene el timer corriendo en vacío
            assert win.chk_clip_monitor.isChecked() is False
            assert win.clip_timer.isActive() is False
            win.chk_clip_monitor.setChecked(True)
            assert win.clip_timer.isActive() is True
            win.chk_clip_monitor.setChecked(False)
            assert win.clip_timer.isActive() is False

            # El log inferior está acotado para evitar crecimiento ilimitado de memoria
            assert win.txt_download_log.document().maximumBlockCount() == 1000

            u1 = "https://93.184.216.34/reuse_1"
            u2 = "https://93.184.216.34/reuse_2"
            assert win.add_download_task(u1, auto_process=False, persist=False)
            assert win.add_download_task(u2, auto_process=False, persist=False)

            tid1 = win.table_queue.item(0, 0).data(Qt.UserRole)
            tid2 = win.table_queue.item(1, 0).data(Qt.UserRole)
            holder_before = win.table_queue.cellWidget(0, 4)
            col3_before = win.table_queue.item(0, 3)

            # Ticks repetidos de progreso reutilizan el mismo holder/badge y el mismo QTableWidgetItem
            win.on_worker_progress(tid1, 20, "4.2 MB/s", "00:30", "Descargando")
            holder_tick1 = win.table_queue.cellWidget(0, 4)
            col3_tick1 = win.table_queue.item(0, 3)
            assert holder_tick1 is holder_before
            assert col3_tick1 is col3_before
            assert col3_tick1.text() == "4.2 MB/s  •  ETA: 00:30"
            assert win._get_row_progress_bar(0).value() == 20

            win.on_worker_progress(tid1, 65, "8.1 MB/s", "00:08", "Descargando")
            assert win.table_queue.cellWidget(0, 4) is holder_before
            assert win.table_queue.item(0, 3) is col3_before
            assert win._get_row_progress_bar(0).value() == 65

            # Al completar, reconstruye con el botón 'Mostrar archivo' y mantiene texto subyacente vacío
            win._set_queue_status(0, "Completado", filepath=str(tmp_path / "ok.mp4"))
            holder_done = win.table_queue.cellWidget(0, 4)
            assert holder_done is not holder_before
            assert win.table_queue.item(0, 4).text() == ""
            badges = [lbl for lbl in holder_done.findChildren(QLabel) if lbl.objectName() == "StatusBadge"]
            assert len(badges) == 1
            assert badges[0].property("statusKind") == "completed"

            # Si se elimina la fila 0, el caché de filas se auto-corrige para tid2 (ahora en fila 0)
            win.table_queue.removeRow(0)
            assert win._find_row_by_task_id(tid2) == 0
            assert win._find_row_by_task_id(tid1) == -1
        finally:
            win._force_quit = True
            win.close()
            app.processEvents()

    def test_batch_preview_checkboxes_filter_and_partial_enqueue(self, tmp_path, monkeypatch):
        self._patch_portable(tmp_path, monkeypatch)
        monkeypatch.setattr(socket, "getaddrinfo", _mock_public_dns)

        u1 = "https://93.184.216.34/video_one"
        u2 = "https://93.184.216.34/video_two"
        u3 = "https://93.184.216.34/video_three"

        txt_file = tmp_path / "seleccion.txt"
        txt_file.write_text(f"{u1}\n{u2}\n{u3}\n", encoding="utf-8")

        _FakeBatchDownloadWorker.outcomes_by_url = {
            u1: (True, "Completado", {"title": "Uno", "filepath": "", "resolution": "1080p", "sha256": "a", "filesize_mb": 1.0, "platform": "Web", "url": u1}),
            u3: (True, "Completado", {"title": "Tres", "filepath": "", "resolution": "1080p", "sha256": "c", "filesize_mb": 1.0, "platform": "Web", "url": u3}),
        }
        monkeypatch.setattr(ui_mod, "DownloadWorker", _FakeBatchDownloadWorker)
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(txt_file), "Listas (*.txt)"))

        app = QApplication.instance() or QApplication([])
        win = ui_mod.MainWindow(check_updates_on_start=False)
        preview_checks = {}

        def _filter_and_uncheck_second(dlg_self):
            # Filtrar por 'video_two' oculta las otras dos filas
            dlg_self.input_filter.setText("video_two")
            preview_checks["hidden_while_filtered"] = [
                dlg_self.table_valid.isRowHidden(r) for r in range(dlg_self.table_valid.rowCount())
            ]
            # Desmarcar todos estando filtrado desmarca solo la fila visible (u2)
            dlg_self.btn_select_none.click()
            dlg_self.input_filter.setText("")
            preview_checks["selected_after_uncheck"] = dlg_self.get_selected_urls()
            preview_checks["confirm_text"] = dlg_self.btn_confirm.text()
            preview_checks["confirm_enabled"] = dlg_self.btn_confirm.isEnabled()
            return QDialog.Accepted

        monkeypatch.setattr(ui_mod.BatchImportPreviewDialog, "exec", _filter_and_uncheck_second)

        try:
            win.import_batch_file()
            assert _wait_for(
                lambda: len(win.task_info) == 2
                and all(info["state"] == "completed" for info in win.task_info.values()),
                timeout_ms=4000,
            )

            assert preview_checks["hidden_while_filtered"] == [True, False, True]
            assert preview_checks["selected_after_uncheck"] == [u1, u3]
            assert "(2)" in preview_checks["confirm_text"]
            assert preview_checks["confirm_enabled"] is True

            queued_urls = [info["url"] for info in win.task_info.values()]
            assert queued_urls == [u1, u3]
            assert u2 not in queued_urls
            assert win.table_queue.item(0, 0).text() == "[01/02] Uno"
            assert win.table_queue.item(1, 0).text() == "[02/02] Tres"
        finally:
            win._force_quit = True
            win.close()
            app.processEvents()

    def test_retry_failed_and_export_failed_roundtrip(self, tmp_path, monkeypatch):
        self._patch_portable(tmp_path, monkeypatch)
        monkeypatch.setattr(socket, "getaddrinfo", _mock_public_dns)

        u_ok = "https://93.184.216.34/ok_item"
        u_err1 = "https://93.184.216.34/err_drm"
        u_err2 = "https://93.184.216.34/err_timeout"

        _FakeBatchDownloadWorker.outcomes_by_url = {
            u_ok: (True, "Completado", {"title": "OK Video", "filepath": "", "resolution": "1080p", "sha256": "1", "filesize_mb": 2.0, "platform": "Web", "url": u_ok}),
            u_err1: (False, "ERROR: This video is DRM protected", {}),
            u_err2: (False, "urlopen error [Errno 110] Connection timed out", {}),
        }
        monkeypatch.setattr(ui_mod, "DownloadWorker", _FakeBatchDownloadWorker)
        monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: None)

        info_popups = []
        monkeypatch.setattr(QMessageBox, "information", lambda parent, title, text, *a: info_popups.append((title, text)))

        export_target = tmp_path / "mis_fallidos.txt"
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(export_target), "Listas (*.txt)"))

        app = QApplication.instance() or QApplication([])
        win = ui_mod.MainWindow(check_updates_on_start=False)
        try:
            assert hasattr(win, "btn_retry_failed_q")
            assert hasattr(win, "btn_export_failed_q")

            win.spin_max_concurrent.setValue(1)
            for idx, u in enumerate((u_ok, u_err1, u_err2), start=1):
                win.add_download_task(
                    u,
                    batch_meta={"batch_id": "lot_f", "batch_index": idx, "batch_total": 3, "batch_pad": 2},
                    auto_process=False,
                    persist=False,
                )
            win._process_queue_pool()

            assert _wait_for(
                lambda: len(win.task_info) == 3
                and all(info["state"] in ("completed", "error") for info in win.task_info.values()),
                timeout_ms=4000,
            )

            # 1) Exportar fallidos a .txt y comprobar ida y vuelta con parse_batch_txt_file
            saved_path = win.export_failed_tasks()
            assert saved_path == str(export_target)
            assert export_target.is_file()
            exported_text = export_target.read_text(encoding="utf-8")
            assert "# Motivo:" in exported_text
            assert u_err1 in exported_text
            assert u_err2 in exported_text
            assert u_ok not in exported_text

            reparsed = parse_batch_txt_file(str(export_target))
            assert reparsed["valid_urls"] == [u_err1, u_err2]
            assert reparsed["rejected_items"] == []

            # 2) Reintentar todos los fallidos en un clic -> ahora ambos completan
            _FakeBatchDownloadWorker.outcomes_by_url[u_err1] = (
                True, "Completado", {"title": "Recuperado 1", "filepath": "", "resolution": "1080p", "sha256": "2", "filesize_mb": 3.0, "platform": "Web", "url": u_err1}
            )
            _FakeBatchDownloadWorker.outcomes_by_url[u_err2] = (
                True, "Completado", {"title": "Recuperado 2", "filepath": "", "resolution": "1080p", "sha256": "3", "filesize_mb": 4.0, "platform": "Web", "url": u_err2}
            )
            retried = win.retry_failed_tasks()
            assert retried == 2

            assert _wait_for(
                lambda: all(info["state"] == "completed" for info in win.task_info.values()),
                timeout_ms=4000,
            )

            # 3) Sin tareas fallidas, tanto reintentar como exportar avisan sin errores
            assert win.retry_failed_tasks() == 0
            assert win.export_failed_tasks() == ""
            assert len(info_popups) >= 3
        finally:
            win._force_quit = True
            win.close()
            app.processEvents()

    def test_smart_drag_and_drop_routes_txt_media_and_web_urls(self, tmp_path, monkeypatch):
        self._patch_portable(tmp_path, monkeypatch)

        txt_file = tmp_path / "dropped_list.txt"
        txt_file.write_text("https://93.184.216.34/a\n", encoding="utf-8")

        mp4_file = tmp_path / "clip_local.mp4"
        mp4_file.write_bytes(b"fake_mp4_header")

        class _FakeDropEvent:
            def __init__(self, mime: QMimeData):
                self._mime = mime
                self.accepted = False

            def mimeData(self):
                return self._mime

            def acceptProposedAction(self):
                self.accepted = True

        app = QApplication.instance() or QApplication([])
        win = ui_mod.MainWindow(check_updates_on_start=False)
        try:
            batch_paths = []
            ffmpeg_paths = []
            analyzed = []
            monkeypatch.setattr(win, "_start_batch_import_path", lambda p: batch_paths.append(p))
            monkeypatch.setattr(win, "_load_ffmpeg_input_path", lambda p: ffmpeg_paths.append(p))
            monkeypatch.setattr(win, "analyze_url", lambda: analyzed.append(win.url_input.text()))

            # 1) Soltar .txt -> inicia flujo de importación por lotes
            mime_txt = QMimeData()
            mime_txt.setUrls([QUrl.fromLocalFile(str(txt_file))])
            ev_txt = _FakeDropEvent(mime_txt)
            win.dropEvent(ev_txt)
            assert ev_txt.accepted is True
            assert batch_paths == [str(txt_file)]
            assert ffmpeg_paths == []
            assert analyzed == []

            # 2) Soltar .mp4 local -> cambia a Laboratorio FFmpeg (índice 3) y carga FFprobe
            mime_mp4 = QMimeData()
            mime_mp4.setUrls([QUrl.fromLocalFile(str(mp4_file))])
            ev_mp4 = _FakeDropEvent(mime_mp4)
            win.dropEvent(ev_mp4)
            assert ev_mp4.accepted is True
            assert win.nav_list.currentRow() == 3
            assert ffmpeg_paths == [str(mp4_file)]

            # 3) Soltar URL web -> rellena url_input y analiza
            web_url = "https://www.youtube.com/watch?v=dropTest123"
            mime_url = QMimeData()
            mime_url.setUrls([QUrl(web_url)])
            ev_url = _FakeDropEvent(mime_url)
            win.dropEvent(ev_url)
            assert ev_url.accepted is True
            assert analyzed == [web_url]

            # 4) Prueba unitaria directa de format_failed_batch_txt (dedup + limpieza de saltos)
            formatted = format_failed_batch_txt([
                {"url": "https://93.184.216.34/f1", "title": "T1\ncon salto", "cause": "Error\nde red"},
                {"url": "https://93.184.216.34/f1", "title": "Dup", "cause": "Dup"},
            ])
            assert formatted.count("https://93.184.216.34/f1") == 1
            assert "# T1 con salto" in formatted
            assert "# Motivo: Error de red" in formatted
        finally:
            win._force_quit = True
            win.close()
            app.processEvents()


