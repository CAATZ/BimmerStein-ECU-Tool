"""Offline MS41 diagnostics with synthetic DS2 replies and the real Qt widgets."""

import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt5.QtWidgets import QApplication, QFileDialog, QMessageBox

import gui


@pytest.fixture
def window(monkeypatch):
    app = QApplication.instance() or QApplication([])
    gui.configure_application(app)
    monkeypatch.setattr(gui.MS41FlashGUI, "_refresh_ports", lambda self: None)
    ui = gui.MS41FlashGUI()
    ui._ecu_variant = ui._ecu_program_variant = "MS41.3"

    def run(task, on_success=None, on_failure=None, **kwargs):
        try:
            result = task(lambda *_: None, lambda *_: None)
        except OSError as error:
            on_failure(error)
        else:
            on_success(result)
        return True

    monkeypatch.setattr(ui, "_run_task", run)
    monkeypatch.setattr(ui, "_run_state_changing_task", run)
    yield ui
    ui._ds2 = None
    ui.close()
    app.processEvents()


def test_shadow_only_selection_status_detail_and_report(window, monkeypatch, tmp_path):
    window._ds2 = SimpleNamespace(
        read_dtc=lambda n: bytes(5) if n == 0 else bytes(2),
        read_shadow_dtc=lambda: bytes.fromhex(
            "03 1D 04 00 02 28 10 20 30 40 00 00 "
            "1E 24 50 01 28 10 20 30 40 00 00 "
            "1F 64 50 01 28 10 20 30 40 00 00"),
    )
    window._on_read_dtc()
    assert window.cb_dtc_memory.currentData() == "shadow"
    assert [window.dtc_table.item(i, 3).text() for i in range(3)] == [
        "Unconfirmed", "Stored", "Active",
    ]
    detail = window.dtc_detail.toPlainText()
    assert "Debounce counter" in detail and "raw=0x04" in detail
    assert window._dtcs[0].debounce_counter == 0
    assert window._dtcs[0].frequency == 2
    window.cb_dtc_memory.setCurrentIndex(window.cb_dtc_memory.findData("stored"))
    assert "0 stored and 3 shadow" in window.lbl_dtc_count.text()
    assert not window.dtc_detail.toPlainText()
    path = tmp_path / "faults.txt"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(path), ""))
    window._on_export_dtc()
    report = path.read_text(encoding="utf-8")
    assert "Unconfirmed" in report and "Debounce counter: 0" in report
    assert "Frequency: 2" in report and "Debounce counter: 80" in report


@pytest.mark.parametrize("outcome", ["cancel", "rejected", "unread", "empty", "shadow", "both"])
def test_clear_acknowledgement_precedes_readback_and_is_not_persistence(window, monkeypatch, outcome):
    events = []
    questions = []

    def ask(parent, title, text, buttons, default):
        questions.append(text)
        assert default == QMessageBox.No
        return QMessageBox.No if outcome == "cancel" else QMessageBox.Yes

    def clear():
        events.append("clear")
        if outcome == "rejected":
            raise OSError("no acknowledgement")

    def read(selector):
        events.append(selector)
        if selector == 0:
            return bytes(5)
        return bytes.fromhex("01 1D 24 01 28 10 20 30 40 00 00") if outcome == "both" else bytes(2)

    def shadow():
        events.append("shadow")
        if outcome == "unread":
            raise OSError("link lost")
        return bytes(2) if outcome == "empty" else bytes.fromhex("01 1D 04 00 01 28 10 20 30 40 00 00")

    window._ds2 = SimpleNamespace(clear_dtc=clear, read_dtc=read, read_shadow_dtc=shadow)
    monkeypatch.setattr(window, "_remember_ms41_clear",
                        lambda *, v4_covered: events.append(("remember", v4_covered)))
    monkeypatch.setattr(QMessageBox, "question", ask)
    monkeypatch.setattr(QMessageBox, "critical", lambda *_: None)
    window.dtc_detail.setPlainText("Prior details")
    window._on_clear_dtc()
    guidance = window._ms41_shutdown_guidance()
    assert "stored and shadow" in questions[0] and guidance in questions[0]
    label = window.lbl_dtc_count.text()
    if outcome == "cancel":
        assert not events and window.dtc_detail.toPlainText() == "Prior details"
        return
    if outcome == "rejected":
        assert events == ["clear"] and "Fault Clear Failed" in label
        assert not window.dtc_detail.toPlainText()
        return
    assert events == ["clear", ("remember", True), 0, 1, "shadow"]
    assert guidance in label and "Clear accepted" in label
    if outcome == "unread":
        assert "confirmation read failed" in label and "link lost" in label
        assert not window.cb_dtc_memory.isEnabled() and not window._fault_memories
        assert not window.dtc_detail.toPlainText()
    else:
        assert "Immediate read found" in label
        assert window.cb_dtc_memory.currentData() == ("shadow" if outcome == "shadow" else "stored")
        if outcome == "empty":
            assert "0 stored and 0 shadow" in label and not window._dtcs
        elif outcome == "both":
            assert window._dtcs[0].debounce_counter is None
            assert "Debounce counter" not in window.dtc_detail.toPlainText()
        else:
            assert "Unconfirmed" in window.dtc_detail.toPlainText()
