"""Сквозной тест Windows-интерфейса (Tk) в тестовом режиме.

Запускается, если доступен Tk и дисплей (локально: xvfb-run pytest).
Проходит те же действия, что пользователь: подключение, опрос, Band Lock,
AUTO/возврат, антенна, перезагрузка с автопереподключением, смена языка,
крышный режим, CSV, диагностика, белые списки, отключение; а также
запуск: самопроверку --self-test и закрытие заставки.
"""
import json
import os
import pathlib
import subprocess
import sys
import time
import types

import pytest

tk = pytest.importorskip("tkinter")
if sys.platform != "win32" and not os.environ.get("DISPLAY"):
    pytest.skip("нет дисплея для Tk", allow_module_level=True)

import core  # noqa: E402
import core.demo as demo_mod  # noqa: E402
import core.router as router_mod  # noqa: E402
import main  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent


def pump(app, cond, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.root.update()
        if cond():
            return True
        time.sleep(0.02)
    return False


def _create_root():
    """Один интерпретатор Tk на весь модуль — как в самой программе.

    На Windows-раннерах GitHub повторное создание Tk() в одном процессе
    изредка падает на чтении собственных скриптов Tcl (TclError
    «couldn't read file …init.tcl: No error»). Приложение создаёт Tk
    один раз, поэтому тесты делают так же; повтор с паузой — на случай
    такого же разового сбоя при единственном создании.
    """
    for attempt in range(3):
        try:
            return tk.Tk()
        except tk.TclError:
            if attempt == 2:
                raise
            time.sleep(0.5)
    raise AssertionError("unreachable")


@pytest.fixture(scope="module")
def shared_app():
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(router_mod, "RECONNECT_DELAY_INITIAL", 0.05)
        mp.setattr(router_mod, "RECONNECT_DELAY_MAX", 0.1)
        mp.setattr(demo_mod, "REBOOT_SECONDS", 0.5)
        mp.setattr(demo_mod, "REREGISTER_SECONDS", 0.1)
        mp.setattr(main.messagebox, "askyesno", lambda *a, **k: True)
        mp.setattr(main.messagebox, "showinfo", lambda *a, **k: None)
        mp.setattr(main.messagebox, "showwarning", lambda *a, **k: None)
        core.set_language("ru")
        a = main.Hua4GMon(_create_root())
        assert a.graph_param.get() == a.signal_graph.param == a.state.graph_param == 'rsrp'
        yield a
        a.on_closing()
        core.set_language("ru")


@pytest.fixture
def app(shared_app):
    """Общее окно, приведённое к исходному состоянию перед каждым тестом."""
    a = shared_app
    a.disconnect()
    a._close_roof()
    core.set_language("ru")
    if a.lang_var.get() != core.LANGUAGES["ru"]:
        a.rebuild_ui()
    a.reconnect_var.set(True)
    a.update_interval.set('0.5')
    a.graph_param.set('rsrp')
    a._on_graph_param()
    a.root.update()
    yield a
    a.disconnect()
    a._close_roof()


def online(app):
    app.start_demo()
    assert pump(app, lambda: app.link == 'online' and len(app.state.log) >= 2)


def test_connection_version(app):
    assert app.version_label.cget("text") == f"v{core.__version__}"
    assert app.version_label.winfo_manager() == "pack"


def test_speed_tab_requires_router(app):
    app.refresh_speed()
    assert app.speed_button.instate(["disabled"])
    assert "роутеру" in app.speed_label.cget("text")
    app.toggle_speed()
    assert not app.speed_test.running


def test_demo_monitoring(app):
    online(app)
    assert "PCI" in app.tower_line.cget('text')
    assert app.health_progress.cget('value') > 0
    assert app.lbl_vars['rsrp']['val'].cget('text') != "-"
    assert app.signal_graph.param == "rsrp"
    app.graph_param.set('sinr')
    app._on_graph_param()
    assert app.state.graph_param == app.signal_graph.param == "sinr"
    assert not hasattr(app, "dir_frame")
    assert "Cell ID" in app.tower_line.cget("text")
    app.graph_param.set('rsrp')
    app._on_graph_param()
    assert app.signal_graph.param == "rsrp"
    assert app.state.graph_param == 'rsrp'
    app.reset_peaks()
    assert app.state.peaks['rsrp'] is None
    assert sorted(app.band_vars) == sorted(set(demo_mod.DEMO_SUPPORTED_BANDS))


def test_band_lock_flow(app):
    online(app)
    modem = app.demo_modem
    app.mark_current_bands()
    assert {b for b, v in app.band_vars.items() if v.get()} == set(app.state.last.bands)
    for b, v in app.band_vars.items():
        v.set(b == 20)
    before = set(app.state.cells)
    app.apply_bands()
    assert pump(app, lambda: not app._busy)
    assert modem.lte_mask == 1 << 19 and modem.network_mode == '03'
    assert pump(app, lambda: "B20" in app.lock_state_lbl.cget('text'))
    # Сота B20 добавилась в «Лучшие соты», прежние строки остались.
    assert pump(app, lambda: any(c.key.earfcn and 6150 <= c.key.earfcn <= 6449
                                 for c in app.state.cells.values()))
    assert before <= set(app.state.cells)
    app._render_cells()
    rows = [app.cells_tree.item(i)['values'] for i in app.cells_tree.get_children()]
    assert len(rows) >= 2 and all("25002" in str(r[0]) for r in rows)
    app.restore_bands()
    assert pump(app, lambda: not app._busy)
    assert modem.lte_mask == core.constants.LTE_ALL_MASK and modem.network_mode == '00'
    assert pump(app, lambda: "AUTO" in app.lock_state_lbl.cget('text'))


def test_antenna_and_reattach(app):
    online(app)
    app.antenna_var.set("Внешняя")
    app.apply_antenna()
    assert pump(app, lambda: not app._busy)
    assert app.demo_modem.antenna == 1
    assert "Внешняя" in app.net_msg.cget('text')
    app.reattach()
    assert pump(app, lambda: not app._busy, timeout=15)
    assert app.demo_modem.data_on


def test_reboot_reconnects_automatically(app):
    app.reconnect_var.set(False)
    online(app)
    cells = set(app.state.cells)
    app.reboot_router()
    assert pump(app, lambda: app.link == 'reconnecting', timeout=10)
    assert pump(app, lambda: app.link == 'online', timeout=15)
    n = len(app.state.log)
    assert pump(app, lambda: len(app.state.log) > n)
    # Перезагрузка (в том числе с заменой SIM «на холодную») с
    # автопереподключением — та же сессия: «Лучшие соты» сохраняются.
    assert cells and cells <= set(app.state.cells)


def test_staleness_is_shown(app):
    online(app)
    app.worker.pause()
    assert pump(app, lambda: "⚠" in app.health_text_lbl.cget('text'), timeout=8)
    assert app.signal_graph.stale
    app.worker.resume()


def test_language_switch_keeps_state(app):
    online(app)
    app.lang_var.set("English")
    app._on_language_change()
    try:
        assert app.status_label.cget('text') == "🧪 Test mode"
        assert app.tower_line.cget('text') != "—"
        assert app.signal_graph.param == app.state.graph_param
        assert pump(app, lambda: len(app.state.log) >= 3)
    finally:
        core.set_language("ru")


def test_roof_mode(app):
    online(app)
    app.toggle_roof_mode()
    assert app.roof_win is not None
    assert pump(app, lambda: "RSRP" in app.r_primary.cget('text'))
    app.toggle_roof_mode()
    assert app.roof_win is None


def test_exports(app, tmp_path, monkeypatch):
    online(app)
    csv_path = tmp_path / "s.csv"
    diag_path = tmp_path / "d.json"
    monkeypatch.setattr(main.filedialog, "asksaveasfilename",
                        lambda **k: str(csv_path if k['defaultextension'] == '.csv' else diag_path))
    app.export_csv()
    assert csv_path.read_text(encoding='utf-8-sig').startswith("ts;rsrp")
    with monkeypatch.context() as mp:
        mp.setattr(main.messagebox, "askyesno", lambda *a, **k: False)
        app.save_diagnostics()
        assert not app._busy and not diag_path.exists()
    app.save_diagnostics()
    assert pump(app, lambda: not app._busy and diag_path.exists())
    report = json.loads(diag_path.read_text(encoding='utf-8'))
    assert report['app_version'] == core.__version__
    assert '860000000000001' not in diag_path.read_text(encoding='utf-8')


def test_whitelist_render(app, monkeypatch):
    report = core.WhitelistReport(
        white=[core.ProbeResult("gosuslugi.ru", 443, True, True, "OK")],
        neutral=[core.ProbeResult("example.com", 443, True, False, "TLS")],
        title="⚠ Вероятна фильтрация (белые списки)", detail="d", color="#d63031")
    monkeypatch.setattr(main, "run_whitelist_check", lambda: report)
    app._start_whitelist_check()
    assert pump(app, lambda: app.wl_title.cget('text') == report.title)
    assert "❌" in app.wl_labels["example.com"].cget('text')


def test_invalid_ip_and_discovery(app, monkeypatch):
    app.ip_entry.delete(0, tk.END)
    app.ip_entry.insert(0, "999.1.1.1")
    app.start_connect()
    assert app.worker is None and "999.1.1.1" in app.conn_msg.cget('text')
    monkeypatch.setattr(main, "discover_router",
                        lambda c: core.FoundRouter("192.168.3.1", "B535"))
    app.start_discovery()
    assert pump(app, lambda: app.ip_entry.get() == "192.168.3.1")
    assert "B535" in app.conn_msg.cget('text')


def test_disconnect_is_immediate(app):
    online(app)
    worker = app.worker
    start = time.monotonic()
    app.disconnect()
    assert time.monotonic() - start < 0.5          # не ждёт ответа роутера (запас на медленный CI)
    assert app.link == 'offline'
    worker.join(5)
    assert not worker.is_alive()


def test_beep_frequency():
    assert main.beep_frequency('rsrp', 0) == 2500
    assert main.beep_frequency('sinr', -10) == 1400
    assert main.beep_frequency('rsrp', -100) == 300


# ---------- запуск: самопроверка и заставка ----------

def test_self_test_of_program(tmp_path):
    """Тот же вызов, что CI делает для собранного .exe — в отдельном процессе."""
    report = tmp_path / "report.txt"
    proc = subprocess.run([sys.executable, str(ROOT / "main.py"), "--self-test", str(report)],
                          capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    text = report.read_text(encoding="utf-8")
    assert f"huawei-lte-api {core.library_version()}" in text
    assert "window built" in text and "\nOK in " in text
    assert text.strip() == proc.stdout.strip()


def test_self_test_reports_failure(tmp_path, monkeypatch):
    def broken():
        raise RuntimeError("no crypto")
    monkeypatch.setattr(main, "library_self_test", broken)
    report = tmp_path / "report.txt"
    assert main.run_self_test(str(report)) == 1
    text = report.read_text(encoding="utf-8")
    assert "ERROR: RuntimeError: no crypto" in text and "\nFAIL in " in text


def test_self_test_argument():
    assert main.parse_args([]).self_test is None
    assert main.parse_args(["--self-test"]).self_test == ""
    assert main.parse_args(["--self-test", "r.txt"]).self_test == "r.txt"


def test_close_splash(monkeypatch):
    monkeypatch.setitem(sys.modules, "pyi_splash", None)     # не собранный .exe
    main.close_splash()
    calls = []
    monkeypatch.setitem(sys.modules, "pyi_splash",
                        types.SimpleNamespace(close=lambda: calls.append(1)))
    main.close_splash()
    assert calls == [1]

    def gone():
        raise OSError("bootloader closed the socket")
    monkeypatch.setitem(sys.modules, "pyi_splash", types.SimpleNamespace(close=gone))
    main.close_splash()


def test_splash_status(monkeypatch):
    shown = []
    monkeypatch.setitem(sys.modules, "pyi_splash",
                        types.SimpleNamespace(update_text=shown.append))
    main.splash_status("Построение окна…")
    assert shown == ["Построение окна…"]

    def not_started(_text):
        raise RuntimeError("This module is not initialized")
    monkeypatch.setitem(sys.modules, "pyi_splash", types.SimpleNamespace(update_text=not_started))
    main.splash_status("x")
    monkeypatch.setitem(sys.modules, "pyi_splash", None)     # запуск из исходников
    main.splash_status("x")


def test_fmt_num_keeps_integers():
    assert main.fmt_num(1048575) == "1048575"
    assert main.fmt_num(-8.4) == "-8.4" and main.fmt_num(None) == "-"


def test_shortcuts_work_with_russian_layout_and_caps(app, monkeypatch):
    calls = []
    monkeypatch.setattr(app, "reset_peaks", lambda: calls.append('r'))
    monkeypatch.setattr(app, "_toggle_sound", lambda: calls.append('m'))
    assert app.root.bind_all("<Control-KeyPress>")
    # X11: клавиша — по keysym (тест идёт и на Windows, поэтому платформа задана явно).
    monkeypatch.setattr(main, "IS_WINDOWS", False)
    for sym in ("r", "R", "Cyrillic_ka", "Cyrillic_KA", "m", "M",
                "Cyrillic_softsign", "Cyrillic_SOFTSIGN", "c"):
        app._on_ctrl_key(types.SimpleNamespace(keysym=sym, keycode=0))
    assert calls == ['r'] * 4 + ['m'] * 4
    calls.clear()
    # Tk на Windows: keysym — символ раскладки (к, ь), keycode — VK_R / VK_M.
    monkeypatch.setattr(main, "IS_WINDOWS", True)
    for code, sym in ((0x52, "\u043a"), (0x4D, "\u044c"), (0x43, "c")):
        app._on_ctrl_key(types.SimpleNamespace(keysym=sym, keycode=code))
    assert calls == ['r', 'm']


def test_reboot_only_when_online(app):
    online(app)
    app.link = 'connecting'
    app.worker.auto_reconnect = False
    app.reboot_router()
    assert app.worker.auto_reconnect is False      # флаг не включается без команды
    assert "Сначала подключитесь" in app.net_msg.cget('text')
    app.link = 'online'
    app._busy = True                               # идёт другая команда
    try:
        app.reboot_router()
        assert app.worker.auto_reconnect is False
    finally:
        app._busy = False


def test_roof_window_follows_on_top(app, monkeypatch):
    """Крышное окно получает «Поверх окон» сразу при открытии (Xvfb без
    оконного менеджера не отражает -topmost, поэтому проверяется вызов)."""
    seen = []
    real = app.toggle_on_top
    monkeypatch.setattr(app, "toggle_on_top", lambda: (seen.append(app.roof_win), real()))
    app.toggle_roof_mode()
    assert seen and seen[-1] is app.roof_win is not None


def test_lock_state_survives_language_switch(app):
    online(app)
    assert pump(app, lambda: "AUTO" in app.lock_state_lbl.cget('text'))
    app.lang_var.set("English")
    app._on_language_change()
    try:
        assert app.lock_state_lbl.cget('text') == core.t("Сейчас на модеме: AUTO (все бэнды)")
        assert "AUTO" in app.lock_state_lbl.cget('text')
    finally:
        core.set_language("ru")


def test_band_grid_not_rebuilt_every_poll(app, monkeypatch):
    """Бэнд, которого нет в списке модема, не пересоздаёт сетку на каждом опросе."""
    online(app)
    app.session.supported_bands = [7]
    rebuilds = []
    monkeypatch.setattr(app, "_rebuild_band_grid", rebuilds.append)
    n = len(app.state.log)
    assert pump(app, lambda: len(app.state.log) >= n + 4)
    assert len(rebuilds) <= 1


def test_busy_buttons_stay_disabled_after_language_switch(app):
    online(app)
    app._busy = True
    try:
        app.lang_var.set("English")
        app._on_language_change()
        assert all(str(b.cget('state')) == 'disabled' for b in app._net_buttons)
    finally:
        app._busy = False
        core.set_language("ru")


def test_diagnostics_file_error_is_not_router_error(app, tmp_path, monkeypatch):
    online(app)
    monkeypatch.setattr(main.filedialog, "asksaveasfilename",
                        lambda **k: str(tmp_path / "missing" / "d.json"))
    app.save_diagnostics()
    assert pump(app, lambda: not app._busy)
    text = app.net_msg.cget('text')
    assert "Не удалось записать файл" in text and "Команда не выполнена" not in text


def test_labels_share_theme_background(app):
    """За надписями нет светлых прямоугольников: фон tk.Label = фон темы ttk."""
    assert main.ttk.Style(app.root).lookup('TFrame', 'background') == core.WINDOWS_BG
    labels, stack = [], [app.root]
    while stack:
        w = stack.pop()
        if w is app.roof_win:
            continue                    # крышный режим — свой чёрный фон
        stack.extend(w.winfo_children())
        if w.winfo_class() == 'Label':
            labels.append(w)
    assert len(labels) >= 15
    for w in labels:
        assert w.cget('background') == core.WINDOWS_BG, w.cget('text')


def test_status_colors_readable_on_window_background(app):
    """Цифры и подписи статусов читаются на светлом фоне окна (≥ 4,5:1)."""
    online(app)
    assert pump(app, lambda: app.state.jitter() is not None)
    widgets = [app.health_text_lbl]
    for w in app.lbl_vars.values():
        widgets += [w['val'], w['status'], w['peak']]
    for w in widgets:
        r, g, b = (v // 257 for v in app.root.winfo_rgb(w.cget('fg')))
        assert core.contrast_ratio(f"#{r:02x}{g:02x}{b:02x}", core.WINDOWS_BG) >= 4.5, w.cget('text')
    jitter_fg = str(app.jitter_label.cget('foreground'))
    r, g, b = (v // 257 for v in app.root.winfo_rgb(jitter_fg))
    assert core.contrast_ratio(f"#{r:02x}{g:02x}{b:02x}", core.WINDOWS_BG) >= 4.5


def test_fullscreen_graph_live_scaling(app):
    online(app)
    app.open_fullscreen_graph()
    graph = app.full_graph
    assert graph is not None
    graph.zoom('level', 0.5)
    graph.zoom('time', 0.5)
    bounds, seconds = graph.viewport.levels, graph.viewport.seconds
    n = len(app.state.log)
    assert pump(app, lambda: len(app.state.log) > n)
    assert graph.viewport.levels == bounds and graph.viewport.seconds == seconds
    graph.auto()
    assert graph.viewport.levels is None and graph.viewport.seconds is None
    app._close_graph()
    assert app.graph_win is None and app.full_graph is None


def test_new_session_clears_demo_settings(app, monkeypatch):
    online(app)
    for v in app.band_vars.values():
        v.set(True)
    app.antenna_var.set('Внешняя')
    app.net_msg.config(text='demo')
    app.disconnect()
    monkeypatch.setattr(main.SessionWorker, 'start', lambda self: None)
    session = core.RouterSession('192.168.8.1', '')
    app._start_session(session)
    assert not any(v.get() for v in app.band_vars.values())
    assert app.antenna_var.get() == core.t('Не прочитано')
    assert app.net_msg.cget('text') == ''
    assert app.state.last is None
    assert app.lbl_vars['rsrp']['val'].cget('text') == '-'
    callbacks = []
    monkeypatch.setattr(app, '_run_bg', lambda work, done, failed: callbacks.append(done))
    app.load_router_config()
    callbacks[0](types.SimpleNamespace(locked=None, antenna=None))
    assert not any(v.get() for v in app.band_vars.values())
    assert app.antenna_var.get() == core.t('Не прочитано')


def test_empty_survey_save_reports_zero(monkeypatch, tmp_path):
    from core.scanner import Survey

    path = tmp_path / "survey.csv"
    messages = []
    monkeypatch.setattr(main.filedialog, "asksaveasfilename", lambda **kwargs: str(path))
    monkeypatch.setattr(main.messagebox, "showinfo", lambda title, msg, **kwargs: messages.append(msg))
    main.Hua4GMon._save_survey(types.SimpleNamespace(survey=Survey(), _survey_win=None))
    assert len(path.read_text(encoding="utf-8-sig").splitlines()) == 1
    assert len(messages) == 1 and messages[0].count("0") == 2


def test_foreign_network_is_hidden_and_survey_keeps_observation(app):
    online(app)
    app.worker.pause()
    pump(app, lambda: False, 0.1)
    app.open_survey()
    app._start_survey()
    bad = core.build_snapshot({'ServiceStatus': '1', 'ConnectionStatus': '902',
                               'rsrp': '-89dBm', 'sinr': '20dB', 'Numeric': '25035',
                               'earfcn': '1276', 'pci': '15'})
    peak = app.state.peaks['rsrp']
    app._on_snapshot(bad)
    assert app.lbl_vars['rsrp']['val'].cget('text') == '-'
    assert 'Нет регистрации' in app.health_text_lbl.cget('text')
    assert app.state.peaks['rsrp'] == peak
    assert 'Мотив' in app._survey_text.get('1.0', 'end')
    app.toggle_roof_mode()
    assert 'Нет регистрации' in app.r_status.cget('text')
    app._stop_survey()
    count = len(app.survey.rows)
    app._on_snapshot(core.Snapshot(earfcn=1400, pci=20))
    assert len(app.survey.rows) == count
    app._survey_win.destroy()


def test_network_summary_only_warns_on_problem(shared_app):
    from dataclasses import replace

    from core.models import Snapshot
    snap = Snapshot(registration='registered', connection=901, data_enabled=True,
                    bands=(3,), band_label='B3', pci=114)
    assert 'В сети' not in shared_app._tower_summary(snap)
    assert 'B3' in shared_app._tower_summary(snap)
    assert 'нет мобильного' in shared_app._tower_summary(replace(snap, connection=902))
    assert 'Нет регистрации' in shared_app._tower_summary(replace(snap, registration='unregistered'))


def test_lte_nr_graphs_main_and_fullscreen(app):
    from core import Snapshot
    app.state.reset()
    for now in range(3):
        app.state.ingest(Snapshot(registration='registered', sinr=5 + now,
                                  nr_sinr=20 + now, nr_rsrq=-9), float(now))
    app.graph_param.set('sinr')
    app._on_graph_param()
    app.open_fullscreen_graph()
    try:
        app.root.update()
        for graph in (app.signal_graph, app.full_graph):
            assert graph.viewport.has_comparison
            assert len(graph.viewport.segments(True)) == 2
            labels = [graph.itemcget(i, 'text') for i in graph.find_all()
                      if graph.type(i) == 'text']
            assert any(label.startswith('LTE: 7') for label in labels)
            assert any(label.startswith('NR: 22') for label in labels)
        app.state.ingest(Snapshot(registration='registered', sinr=8), 3.0)
        app._refresh_graph(False)
        assert app.signal_graph.viewport.latest_value(True) is None
        app.graph_param.set('nr_rsrq')
        app._on_graph_param()
        assert app.signal_graph.viewport.param == 'nr_rsrq'
    finally:
        app._close_graph()


def test_disconnect_marks_open_graph_and_roof_stale(app):
    online(app)
    app.toggle_roof_mode()
    app.open_fullscreen_graph()
    try:
        app.disconnect()
        assert app.signal_graph.stale and app.full_graph.stale
        assert app.r_status.cget("text")
    finally:
        app._close_roof()
        app._close_graph()
