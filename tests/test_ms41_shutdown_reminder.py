"""Offline PC reminder coverage. All modal decisions use the actual Qt dialog."""
from types import SimpleNamespace

import pytest
from PyQt5.QtCore import QSettings
from PyQt5.QtGui import QCloseEvent, QShowEvent
from PyQt5.QtWidgets import QApplication, QMessageBox

import gui
from tests.conftest import ref
from tests.test_desktop_parity import window as window
from tests.test_gui_smoke import _top_full_write_gui, connected_golden_top as connected_golden_top


@pytest.fixture
def connected(window):
    window._ds2 = SimpleNamespace(close=lambda: None)
    window._ecu_id = "SHINDE1"
    window._ecu_variant = window._ecu_program_variant = "MS41.3"
    window.cb_port.clear()
    window.cb_port.addItem("COM_TEST")
    window._connection_port = "COM_TEST"
    return window


def _decide(monkeypatch, button, during=None):
    """Drive the buttons without a native modal loop on the offscreen backend."""
    seen = []

    def answer(box):
        QApplication.sendEvent(box, QShowEvent())
        assert box.windowTitle() == gui.ui_language.tr("Recent MS41 reset")
        assert box.defaultButton() is box.button(QMessageBox.Cancel)
        assert box.escapeButton() is box.defaultButton()
        assert box.button(QMessageBox.Ok).text() == gui.ui_language.tr("Continue")
        seen.append(button)
        if during:
            during()
        if button is None:
            QApplication.sendEvent(box, QCloseEvent())
        else:
            box.button(button).click()
        return box.result()

    monkeypatch.setattr(QMessageBox, "exec_", answer)
    return seen


@pytest.mark.parametrize("button", [None, QMessageBox.Cancel, QMessageBox.Ok])
def test_dtc_reset_reminder_survives_failed_read_and_reconnect(connected, monkeypatch, button):
    w = connected
    w._ds2.clear_dtc = lambda: None
    def fail_read(*args):
        assert w._ms41_clear_pending("SHINDE1")
        raise OSError("disconnected")
    monkeypatch.setattr(gui, "read_ms41_fault_memory", fail_read)
    w._on_clear_dtc()
    assert "confirmation read failed" in w.lbl_dtc_count.text()
    w._live_settings().sync()
    next_window = gui.MS41FlashGUI()
    try:
        next_window._ds2 = object()
        next_window._ecu_id = "1406464"
        seen = _decide(monkeypatch, button)
        assert next_window._confirm_ms41_restart()
        assert not seen
        next_window._ecu_id = "SHINDE1"
        assert next_window._confirm_ms41_restart() is (button == QMessageBox.Ok)
        if button == QMessageBox.Ok:
            assert next_window._confirm_ms41_restart()
        assert seen == [button]
        assert w._ms41_clear_pending("SHINDE1") is (button != QMessageBox.Ok)
    finally:
        next_window._ds2 = None
        next_window.close()


def test_recovery_other_families_and_native_reads_do_not_consume_reminder(connected, monkeypatch):
    w = connected
    w._remember_ms41_clear()
    seen = _decide(monkeypatch, QMessageBox.Cancel)
    for family in ("MS42", "MS43"):
        w._ds2.family = family
        assert w._confirm_ms41_restart()
    del w._ds2.family
    for route in ("native_ds2", "legacy_ds2"):
        assert w._confirm_ms41_read_route(route)
    for mode in ("direct", "retained"):
        assert w._confirm_ms41_restart(mode)
    w._ecu_calguard_recovery_ready = True
    w._d2xx_ok = False
    assert w._confirm_ms41_restart()
    w._ecu_calguard_recovery_ready = False
    for attr in ("_softbsl_write_recovery", "_native_write_recovery",
                 "_softbsl_install_recovery", "_eeprom_write_recovery"):
        with monkeypatch.context() as patch:
            patch.setattr(w, attr, SimpleNamespace(is_open=True))
            assert w._confirm_ms41_restart()
    assert not seen and w._ms41_clear_pending(w._ecu_id)
    assert not w._confirm_ms41_read_route("softbsl")
    assert seen == [QMessageBox.Cancel]


def _connect_live_door(w, monkeypatch, version="V4", *, normal=False, bank="B"):
    monkeypatch.setattr(w, "_start_session_log", lambda: None)
    # Exercise the real read worker and its failure callback for the live recheck.
    monkeypatch.setattr(w, "_run_task", gui.MS41FlashGUI._run_task.__get__(w))
    if version == "V4":
        w._ds2 = _DoorBus(bank)
    w._on_connected(
        ident=b"SHINDE1".ljust(gui.ds2_fast_read.IDENTITY_LENGTH, b"\0"),
        softbsl_marker_raw=bytes.fromhex("a55a42bd" if bank == "B" else "a55a54ab"),
        chip_sig=bytes.fromhex("e00e0d58f04ec084"),
        softbsl_hook_present=bool(version), door_version=version, normal_entry=normal,
        live_variants=("MS41.3", "MS41.3", True))


class _DoorBus:
    """The bank behind an open serial adapter can change without a new handle."""

    def __init__(self, bank="B", version="door_magic"):
        from engines.patcher.patch_ms41 import build
        self.image = build(ref("MS41.3"), ["amd_flash", "softbsl_loader", "cal_guard", version],
                           marker=bank, allow_deprecated=True)[0]
        self.reads = []

    def read_mem(self, address, length):
        self.reads.append((address, length))
        if address == 0xE740:
            return b"\x00"
        offset = address ^ 0x4000
        return bytes(self.image[offset:offset + length])

    def close(self):
        pass


@pytest.mark.parametrize("bank,door", [("T", "door_magic"), ("T", "door_magic_v2"),
                                        ("B", "door_magic_v3"), ("B", "door_magic_v2")])
def test_pending_clear_rechecks_live_bank_and_door_on_same_adapter(
        connected, monkeypatch, bank, door):
    w = connected
    _connect_live_door(w, monkeypatch)
    seen = _decide(monkeypatch, QMessageBox.Cancel)
    w._remember_ms41_clear(v4_covered=True)
    assert w._confirm_ms41_restart("auto")
    w._ds2.image = _DoorBus(bank, door).image
    assert not w._confirm_ms41_restart("auto")
    assert seen == [QMessageBox.Cancel]
    assert w._ms41_clear_pending(w._ecu_id)


@pytest.mark.parametrize("changed", [None, "identity", "port", "bank", "door", "timeout"])
def test_automatic_reopen_uses_fresh_v4_evidence(connected, monkeypatch, changed):
    w = connected
    _connect_live_door(w, monkeypatch)
    replacement = _DoorBus("T" if changed == "bank" else "B",
                           "door_magic_v2" if changed == "door" else "door_magic")
    ident = w._last_ident_raw
    if changed == "identity":
        ident = ident[:-1] + b"\x01"
    if changed == "timeout":
        def lost(*args):
            raise TimeoutError("no reply")
        replacement.read_mem = lost
    monkeypatch.setattr(gui, "open_identified", lambda *args, **kw: (replacement, ident))
    port = "COM_OTHER" if changed == "port" else "COM_TEST"
    assert w._reopen_ds2_with_retry(port, lambda *_: None)
    assert not replacement.reads
    assert w._confirm_ms41_restart("auto")
    assert not replacement.reads
    seen = _decide(monkeypatch, QMessageBox.Cancel)
    w._remember_ms41_clear(v4_covered=True)
    assert w._confirm_ms41_restart("auto") is (changed is None)
    assert bool(seen) is (changed is not None)
    assert w._ms41_clear_pending(w._ecu_id)


def test_v4_check_is_scoped_to_covered_entry_and_rereads_after_a_change(connected, monkeypatch):
    w = connected
    _connect_live_door(w, monkeypatch)
    seen = _decide(monkeypatch, QMessageBox.Cancel)
    bus = w._ds2
    w._remember_ms41_clear(v4_covered=True)
    assert w._confirm_ms41_restart("direct")
    assert not w._confirm_ms41_restart("stock")
    assert not bus.reads
    assert w._confirm_ms41_restart("auto")
    assert len(bus.reads) == len(set(bus.reads)) == 9  # bank, signature, entry state and six V4 reads
    bus.image = bytearray(bus.image)
    bus.image[gui.SS1V2_PROG_SIG_ADDR] ^= 1
    assert not w._confirm_ms41_restart("auto")
    bus.reads.clear()
    w._remember_ms41_clear(v4_covered=False)
    assert not w._confirm_ms41_restart("auto")
    assert not bus.reads and seen == [QMessageBox.Cancel] * 3


def test_v4_clear_scope_only_skips_live_normal_entry(connected, monkeypatch):
    w = connected
    _connect_live_door(w, monkeypatch)
    seen = _decide(monkeypatch, QMessageBox.Cancel)
    w._remember_ms41_clear(v4_covered=True)
    w._remember_ms41_clear(v4_covered=True)
    assert w._confirm_ms41_read_route("softbsl")
    assert not seen and w._ms41_clear_pending(w._ecu_id)
    assert not w._confirm_ms41_restart("stock")
    w._on_softbsl_install()
    assert len(seen) == 2 and w._ms41_clear_pending(w._ecu_id)
    original = w._ds2
    w._ds2 = SimpleNamespace(close=lambda: None)
    assert not w._confirm_ms41_restart("auto")
    w._ds2 = original
    w._ecu_softbsl_marker = "T"
    assert not w._confirm_ms41_restart("auto")
    w._ecu_softbsl_marker = "B"
    assert w._confirm_ms41_restart("auto")
    w._remember_ms41_clear(v4_covered=False)
    assert not w._confirm_ms41_restart("auto")
    w._remember_ms41_clear(v4_covered=True)
    assert not w._confirm_ms41_restart("auto")
    assert len(seen) == 6


def test_pending_v4_requires_new_live_evidence_after_reconnect(connected, monkeypatch):
    w = connected
    w._remember_ms41_clear(v4_covered=True)
    for version, normal in (("V2", True), ("V3", True), (None, False), ("V4", False)):
        _connect_live_door(w, monkeypatch, version, normal=normal)
        assert w._ms41_restart_reminder_key("auto")
    _connect_live_door(w, monkeypatch, normal=True)
    assert w._ms41_restart_reminder_key("auto") is None
    # A preference written by a previous release has no scope.
    key = w._ms41_clear_key(w._ecu_id)
    w._live_settings().remove(key + "/v4")
    w._remember_ms41_clear(v4_covered=True)
    assert w._ms41_restart_reminder_key("auto") == key


@pytest.mark.parametrize("mode", ["auto", "direct", "eeprom", "failed"])
def test_only_successful_normal_entry_consumes_v4_clear(connected, monkeypatch, mode):
    w = connected
    _connect_live_door(w, monkeypatch)
    w._remember_ms41_clear(v4_covered=True)
    w._port_owner.acquire("flasher")
    monkeypatch.setattr(w, "_reopen_ds2_with_retry", lambda *a, **kw: True)

    def transfer(*_args):
        assert w._ms41_clear_pending(w._ecu_id)
        if mode == "failed":
            raise OSError("lost connection")
        return b"result"

    try:
        if mode == "failed":
            with pytest.raises(OSError, match="lost connection"):
                w._run_via_softbsl(transfer, None, None)
        elif mode == "eeprom":
            w._run_via_eeprom(transfer, None, lambda *_: None)
        else:
            w._run_via_softbsl(transfer, None, None, entry_mode=mode)
        assert w._ms41_clear_pending(w._ecu_id) is (mode in ("direct", "failed"))
    finally:
        w._port_owner.release("flasher")


@pytest.mark.parametrize("change", ["session", "selection"])
def test_restart_acceptance_cannot_follow_another_connection(connected, monkeypatch, change):
    w = connected
    w._remember_ms41_clear()
    def switch():
        if change == "session":
            w._ds2 = object()
        else:
            w.cb_port.clear()
    seen = _decide(monkeypatch, QMessageBox.Ok, switch)
    assert not w._confirm_ms41_restart()
    assert seen and w._ms41_clear_pending(w._ecu_id)


@pytest.mark.parametrize("method", ["_on_eeprom_read", "_on_eeprom_write",
                                    "_on_identity_read_flash_ecu", "_on_softbsl_install"])
def test_normal_agent_cancel_precedes_handoff_even_with_flash_override(connected, monkeypatch, method):
    w = connected
    w._remember_ms41_clear()
    ds2 = w._ds2
    monkeypatch.setattr(w, "_softbsl_entry_mode", lambda: "direct")
    monkeypatch.setattr(w, "_fast_read_available", lambda: True)
    monkeypatch.setattr(w, "_ask_identity_backup_choice", lambda: "partial")
    monkeypatch.setattr(w, "_confirm_eeprom_target_replace", lambda *_: True)
    w._eeprom_image = bytes(512)
    w.btn_eeprom_read.setEnabled(True)
    w.btn_eeprom_write.setEnabled(True)
    for name in ("_acquire_softbsl_port", "_run_eeprom_task", "_run_task", "_automatic_eeprom_path"):
        monkeypatch.setattr(w, name, lambda *a, **kw: pytest.fail("started before confirmation"))
    seen = _decide(monkeypatch, QMessageBox.Cancel)
    getattr(w, method)()
    assert seen == [QMessageBox.Cancel] and w._ms41_clear_pending(w._ecu_id)
    assert w._ds2 is ds2


def test_cancelled_installer_setup_retains_reminder(connected, monkeypatch):
    w = connected
    w._remember_ms41_clear()
    w.chk_install_force_base.setChecked(True)
    monkeypatch.setattr(w, "_prewrite_battery_notice", lambda: "")
    monkeypatch.setattr(w, "_select_softbsl_base_file", lambda: None)
    seen = _decide(monkeypatch, QMessageBox.Ok)
    w._on_softbsl_install()
    assert seen and w._port_owner.is_free()
    assert w._ms41_clear_pending(w._ecu_id)


def test_native_write_cancel_keeps_cached_read(connected, monkeypatch):
    w = connected
    w._ecu_id = "1429861"
    w._ecu_variant = w._ecu_program_variant = "MS41.0"
    w._ecu_program_compatibility_id = "0641"
    w._remember_ms41_clear()
    w._last_full_read = cached = bytes(0x40000)
    w.chk_correct_cksum.setChecked(False)
    monkeypatch.setattr(w, "_auto_transfer_route", lambda: "legacy_ds2")
    monkeypatch.setattr(w, "_live_coding_family", lambda: b"606")
    monkeypatch.setattr(w, "_prewrite_battery_notice", lambda: "")
    monkeypatch.setattr(gui, "verify_checksum", lambda _data: (True, []))
    monkeypatch.setattr(w, "_run_state_changing_task", lambda *a, **kw: pytest.fail("write started"))
    tune = bytearray(b"\xff" * gui.MS41ECU.TUNE_SIZE)
    tune[0x0C:0x16] = b"0641011110"
    seen = _decide(monkeypatch, QMessageBox.Cancel)
    w._ds2_write_tune(tune, "tune.bin")
    assert seen and w._last_full_read is cached and w._ms41_clear_pending(w._ecu_id)


def _pending_top(w, monkeypatch, tmp_path, *, swap=False):
    monkeypatch.setattr(w, "_live_settings", lambda: QSettings(str(tmp_path / "top.ini"), QSettings.IniFormat))
    w._ecu_id = "SHINDE1"
    # Even an exact V4 target is not evidence of the currently running door.
    w._remember_ms41_clear(v4_covered=True)
    monkeypatch.setattr(w, "_run_state_changing_task", lambda *a, **kw: pytest.fail("write started"))
    if swap:
        return _decide(monkeypatch, QMessageBox.Ok, lambda: setattr(w, "_softbsl_image", None))
    return _decide(monkeypatch, QMessageBox.Cancel)


def test_full_write_cancel_keeps_top_cache(monkeypatch, tmp_path):
    target = ref("MS41.3")
    app, w, state = _top_full_write_gui(monkeypatch)
    try:
        seen = _pending_top(w, monkeypatch, tmp_path)
        w._last_full_read = cached = bytes(target)
        w._ds2_write_full(bytearray(target), "donor.bin")
        assert seen and not state["writes"] and not state["errors"]
        assert w._last_full_read is cached and w._ms41_clear_pending(w._ecu_id)
    finally:
        w._ds2 = None
        w.close()


@pytest.mark.parametrize("destination,swap", [("B", False), ("B", True), ("T", True)])
def test_bank_handoff_keeps_port_on_cancel_or_changed_target(
        connected_golden_top, monkeypatch, tmp_path, destination, swap):
    w = connected_golden_top
    seen = _pending_top(w, monkeypatch, tmp_path, swap=swap)
    top = bytes(gui.softbsl_install.compose_persistent_target(ref("MS41.3"), marker="T")[0])
    if destination == "B":
        w._ecu_identity_source = top[:0x6100]
        assert w._set_softbsl_crossbank_base(top, "Golden TOP", "top")
    else:
        w._ecu_softbsl_marker = "B"
        w._update_softbsl_crossbank_button()
        w._show_softbsl_image(top, "top.bin")
    ds2, target = w._ds2, w._softbsl_image
    assert target and gui.softbsl_service.marker(target) == destination
    monkeypatch.setattr(gui, "typed_confirmation", lambda *_: True)
    if destination == "B":
        w._on_recover_bottom()
    else:
        w._on_softbsl_cross_bank()
    assert seen and w._ms41_clear_pending(w._ecu_id)
    assert w._ds2 is ds2 and w._port_owner.owner == "flasher"
    assert w._softbsl_image is (None if swap else target)


@pytest.mark.parametrize("destination", ["T", "B"])
def test_live_v4_crossbank_consumes_only_after_confirmed_write(connected, monkeypatch, destination):
    w = connected
    _connect_live_door(w, monkeypatch, bank="B" if destination == "T" else "T")
    w._remember_ms41_clear(v4_covered=True)
    w._port_owner.acquire("flasher")
    w._update_softbsl_crossbank_button()
    target = gui.softbsl_install.compose_persistent_target(ref("MS41.3"), marker=destination)[0]
    w._show_softbsl_image(target, "prepared.bin")
    monkeypatch.setattr(gui, "typed_confirmation", lambda *_: True)
    monkeypatch.setattr(w, "_ask_ms41_restart", lambda: pytest.fail("unexpected reminder"))
    callbacks = []
    monkeypatch.setattr(w, "_run_state_changing_task",
                        lambda task, on_success, **kw: callbacks.append(on_success) or True)
    if destination == "T":
        w._on_softbsl_cross_bank()
    else:
        w._on_recover_bottom()
    assert w._ms41_clear_pending("SHINDE1")
    done, = callbacks
    done(True)
    assert not w._ms41_clear_pending("SHINDE1")
