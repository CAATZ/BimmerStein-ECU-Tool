"""MS41 reset feedback on the actual Qt page, with a simulated ECU."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt5.QtWidgets import QApplication, QInputDialog, QMessageBox

import gui
from tests.test_desktop_parity import window as window
from tests.test_windows_diagnostics_live_layout import (
    _page_for, _render, presentation_window as presentation_window,
)


def _adaptations():
    return {
        "additive": [0.0, 0.0], "ltft": [0.0, 0.0], "throttle": 12.0,
        "load": (10, 30, 60, 100), "rpm": tuple(range(400, 6800, 400)),
        "knock": [[[0.375] * 4 for _ in range(16)] for _ in range(6)],
    }


def _reset(window, monkeypatch, choice, readback):
    window._ecu_id = "SHINDE1"
    window._ecu_variant = "MS41.3"
    window._ds2 = gui.DS2Interface("offline")
    events, logs = [], []

    def confirm(_window, _title, message, _buttons, default):
        assert window._ms41_shutdown_guidance() in message
        assert default == QMessageBox.No
        return QMessageBox.Yes

    def read(ds2, ecu_id):
        assert ds2 is window._ds2 and ecu_id == "SHINDE1"
        events.append("read")
        if isinstance(readback, Exception):
            raise readback
        return readback

    monkeypatch.setattr(QInputDialog, "getItem", lambda *a: (gui.ui_language.tr(choice), True))
    monkeypatch.setattr(QMessageBox, "question", confirm)
    monkeypatch.setattr(window._ds2, "clear_adaptations", lambda *args: events.append(args))
    monkeypatch.setattr(window, "_remember_ms41_clear",
                        lambda *, v4_covered: events.append(("reminder", v4_covered)))
    monkeypatch.setattr(window, "_log", lambda message, level: logs.append((message, level)))
    monkeypatch.setattr(gui, "read_adaptations", read)
    window._on_reset_adaptations()
    assert events[1:] == [("reminder", choice == "Lambda / fuel trim adaptation"), "read"]
    assert window._ms41_shutdown_guidance() in window.lbl_adapt_status.text()
    return events[0], logs


@pytest.mark.parametrize("choice,selector,field,bank,value,warn", [
    ("All adaptations", (255, 255), "ltft", 0, 12.0, True),
    ("All adaptations", (255, 255), "additive", 1, -0.16, True),
    ("Lambda / fuel trim adaptation", (4, 0), "additive", 0, 0.16, True),
    ("Lambda / fuel trim adaptation", (4, 0), "ltft", 1, -100 / 65535, True),
    ("Lambda / fuel trim adaptation", (4, 0), "ltft", 0, 0.0, False),
    ("All adaptations", (255, 255), "additive", 1, None, False),
    ("Idle adaptation", (2, 0), "ltft", 0, 12.0, False),
])
def test_ms41_immediate_fuel_readback(window, monkeypatch, choice, selector, field, bank, value, warn):
    values = _adaptations()
    values[field][bank] = value
    sent, logs = _reset(window, monkeypatch, choice, values)
    assert sent == selector
    assert logs[0][1] == ("warn" if warn else "ok")
    status = window.lbl_adapt_status.text()
    assert ("nonzero fuel trim" if warn else "values refreshed") in status
    cell = window.adapt_fuel_table.item(int(field == "ltft"), bank + 1).text()
    if value is None:
        assert cell == "—"
    else:
        assert float(cell) == pytest.approx(value, abs=0.0005)


def test_ms41_failed_immediate_read_preserves_units_and_clears_stale_values(window, monkeypatch):
    window._show_adaptations(_adaptations())
    _, logs = _reset(window, monkeypatch, "All adaptations", OSError("read failed"))
    QApplication.processEvents()
    assert "Immediate refresh unavailable" in window.lbl_adapt_status.text()
    assert logs[0][1] == "warn" and ("read failed", "warn") in logs
    fuel = window.adapt_fuel_table
    assert [fuel.item(row, 3).text() for row in range(3)] == ["ms", "%", "%"]
    assert all(fuel.item(row, col).text() == "—" for row in range(3) for col in (1, 2))
    assert all(table.item(15, 3).text() == "—" for table in window._adapt_knock_tables)


@pytest.mark.parametrize("action", ["read_failure", "disconnect", "failed_handoff"])
def test_live_readings_do_not_survive_failure_or_disconnect(window, monkeypatch, action):
    window._ds2 = gui.DS2Interface("offline")
    window._ecu_id = "SHINDE1"
    window._ecu_variant = window._ecu_program_variant = "MS41.3"
    window._ecu_calguard_recovery_ready = True
    window._last_ident_raw = b"SHINDE1"
    window._info_labels["VIN"].setText("old VIN")
    window._on_show_raw_ident()
    window._fault_memories = {"stored": []}
    window._show_adaptations(_adaptations())
    window.lbl_adapt_status.setText("Previous result")
    if action == "read_failure":
        monkeypatch.setattr(window, "_run_task", lambda _, **kw: kw["on_failure"]("timeout"))
        monkeypatch.setattr(QMessageBox, "critical", lambda *a: None)
        window._on_read_adaptations()
        assert window.lbl_adapt_status.text() == "Read failed"
        assert window._ecu_id == "SHINDE1" and window._fault_memories
    else:
        if action == "disconnect":
            assert window._disconnect()
        else:
            window._mark_ds2_reconnect_failed()
        assert window.lbl_adapt_status.text() == "Not read"
        assert not window._ecu_id and not window._ecu_variant and not window._ecu_program_variant
        assert not window._ecu_calguard_recovery_ready and not window._fault_memories
        assert not window.raw_ident_view.toPlainText()
        assert window._info_labels["VIN"].text() == "—"
    assert window.adapt_fuel_table.item(1, 1).text() == "—"
    assert window.adapt_fuel_table.item(1, 3).text() == "%"
    for table in window._adapt_knock_tables:
        assert table.item(15, 3).text() == table.verticalHeaderItem(15).text() == "—"
        assert table.horizontalHeaderItem(3).text() == "—"


@pytest.mark.parametrize("accepted", [True, False])
def test_real_reset_worker_never_reuses_previous_results(window, monkeypatch, accepted):
    window._ecu_id = "SHINDE1"
    window._ecu_variant = "MS41.3"
    window._ds2 = gui.DS2Interface("offline")
    window._show_adaptations(_adaptations())
    window.lbl_adapt_status.setText("Previous result")
    errors = []

    def clear(*args):
        if not accepted:
            raise OSError("missing acknowledgement")

    def run(task, on_success, on_failure):
        worker = gui.WorkerThread(task)
        completed = []
        worker.done_signal.connect(lambda *result: completed.append(result))
        worker.start()
        assert worker.wait(5000)
        QApplication.processEvents()
        (success, result), = completed
        (on_success if success else on_failure)(result)

    monkeypatch.setattr(window, "_run_state_changing_task", run)
    monkeypatch.setattr(window._ds2, "clear_adaptations", clear)
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a: ("All adaptations", True))
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: errors.append(args[2]))
    monkeypatch.setattr(gui, "read_adaptations", lambda *_: _adaptations())
    window._on_reset_adaptations()
    assert window._ms41_clear_pending(window._ecu_id) is accepted
    assert window.adapt_fuel_table.item(1, 1).text() == ("0.00" if accepted else "—")
    assert ("values refreshed" if accepted else "not confirmed") in window.lbl_adapt_status.text()
    assert errors == ([] if accepted else ["missing acknowledgement"])


@pytest.mark.parametrize("presentation_window", [(9, "en", 980), (14, "fr-FR", 980)], indirect=True)
def test_ms41_populated_reset_guidance_fits(presentation_window, monkeypatch, tmp_path):
    window, width, points, _ = presentation_window
    monkeypatch.setattr(window, "_run_state_changing_task",
                        lambda task, on_success, **kw: on_success(task(lambda *_: None, lambda *_: None)))
    values = _adaptations()
    values["ltft"][0] = 12.0
    _reset(window, monkeypatch, "All adaptations", values)
    status = window.lbl_adapt_status
    page = _page_for(window, status)
    _render(page, width, tmp_path / "adaptation-reset.png", height=470 if points == 9 else 650)
    assert status.height() >= status.heightForWidth(status.width())
