"""A refused record read must leave the next compatibility check usable."""

from types import SimpleNamespace

import pytest

import ds2_native_fast_reentry as reentry
from ds2_write_authorization import (
    NATIVE_FAST_REENTRY_LATCH_ADDRESS,
    NATIVE_FAST_REENTRY_TIMER_ADDRESS,
)
from tests.test_ds2_fast_read import ReadOnlyStockSerial
from tests.test_transmission_conversion import manual_ms412_vehicle


@pytest.mark.parametrize("status", [0xA1, 0xA2])
def test_compatibility_retry_after_physical_record_refusal(
        status, manual_ms412_vehicle, qapp, monkeypatch, request):
    _, manual_record = manual_ms412_vehicle
    ident = b"1406464" + bytes(35)
    normal = SimpleNamespace(identify=lambda: ident, close=lambda: None)
    refused = ReadOnlyStockSerial(refuse_selector=(status, b""))
    accepted = ReadOnlyStockSerial()
    refused.identity = accepted.identity = ident
    accepted.eeprom[0x1CA:0x1CE] = manual_record
    connections = iter([refused, accepted])
    monkeypatch.setattr(reentry, "_pending_ports", set())

    def serial_factory(**kwargs):
        assert kwargs["port"] == port
        return next(connections)

    from gui import MS41FlashGUI
    from engines.softbsl import d2xx_serial

    port = "COM57"
    window = MS41FlashGUI()
    request.addfinalizer(window.close)
    window._ds2 = normal
    window._connection_port = port
    window._port_owner.acquire("flasher")
    monkeypatch.setattr(window, "_reopen_ds2_with_retry",
                        lambda *_args, **_kwargs: setattr(window, "_ds2", normal))
    monkeypatch.setattr(d2xx_serial, "D2XXSerial", serial_factory)

    def check():
        return window._prepare_transmission_swap_core("manual", lambda *_: None, lambda *_: None)

    first = check()
    assert any(f"0x{status:02X}" in message for message in first["reasons"])
    assert not reentry.reentry_required(port)
    assert check()["title"] == "Already configured for a manual transmission"
    assert not refused.is_open and not accepted.is_open
    # Refusal leaves only the initial readiness probe, with no pending session.
    assert accepted.read_hits[NATIVE_FAST_REENTRY_LATCH_ADDRESS] == 1
    assert not accepted.read_hits[NATIVE_FAST_REENTRY_TIMER_ADDRESS]
    assert reentry.reentry_required(port)
