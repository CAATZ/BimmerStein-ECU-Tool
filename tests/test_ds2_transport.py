import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import ds2
from ds2 import DS2Interface, _xor
from ds2_fast_contracts import MAX_FLASH_DATA
from ds2_fast_plans import ds2_image_to_file_layout
import ctypes
import pytest

from ds2_write_authorization import (
    AUTHORIZATION_STATE_ADDRESS,
    FLASH_MODE_MARKER_ADDRESS,
    INITIAL_SEED_RETRY_DELAY,
    MAX_INITIAL_SEED_ATTEMPTS,
    NATIVE_FAST_REENTRY_LATCH_ADDRESS,
    NATIVE_FAST_REENTRY_TIMER_ADDRESS,
    WRONG_KEY_COUNTER_ADDRESS,
)


_LEGACY_SEED = bytes(range(42))


def test_write_retry_accepts_one_argument_log_sink(monkeypatch):
    interface = DS2Interface(port="COM_TEST")
    attempts = []
    messages = []

    def flash_sub(*_args):
        attempts.append(None)
        if len(attempts) == 1:
            failure = ds2.DS2Timeout("missing ACK")
            failure.request_context = dict(phase="response_header", response_length=0,
                                           write_complete=True, echo_complete=True)
            raise failure
        return bytes((0x02, 1, 0, 1, 1, 0x01))

    monkeypatch.setattr(interface, "_flash_sub", flash_sub)
    monkeypatch.setattr(interface, "execute", lambda *_args, **_kwargs: b"\xff" * 7)
    monkeypatch.setattr(ds2.time, "sleep", lambda _seconds: None)

    interface._write_block(0x10000, b"\x01", log_fn=messages.append)

    assert len(attempts) == 2
    assert len(messages) == 1 and "Write retry 2/" in messages[0]


class _LegacyAuthorizationHarness(DS2Interface):
    def __init__(
        self,
        *,
        state=0,
        wrong_keys=0,
        challenge_a1=0,
        challenge_a1_state=0,
        challenge_a1_wrong_key_increment=False,
    ):
        self.state = int(state)
        self.wrong_keys = int(wrong_keys)
        self.challenge_a1 = int(challenge_a1)
        self.challenge_a1_state = int(challenge_a1_state)
        self.challenge_a1_wrong_key_increment = bool(challenge_a1_wrong_key_increment)
        self.events = []

    def read_mem(self, address, count):
        self.events.append(("read", address, count))
        if address == AUTHORIZATION_STATE_ADDRESS:
            return bytes((self.state,))
        if address == WRONG_KEY_COUNTER_ADDRESS:
            return bytes((self.wrong_keys,))
        if address == FLASH_MODE_MARKER_ADDRESS:
            return b"\x00"
        return b"\x00" * count

    def _prepare(self):
        self.events.append(("prepare",))

    def status(self):
        self.events.append(("status",))

    def execute(self, command, args=b"", timeout=None):
        del timeout
        args = bytes(args)
        self.events.append(("execute", command, args))
        assert command == 0x90
        if args == b"BMW\x1e":
            if self.state == 2:
                return b"\x00"
            if self.state == 1:
                self.state = 0
                self.wrong_keys += 1
                raise ds2.DS2NegativeResponse(
                    "challenge consumed as wrong key",
                    command=0x90,
                    status=0xA1,
                    response=b"\x12\x04\xA1\xB7",
                )
            if self.challenge_a1:
                self.challenge_a1 -= 1
                self.state = self.challenge_a1_state
                if self.challenge_a1_wrong_key_increment:
                    self.wrong_keys += 1
                raise ds2.DS2NegativeResponse(
                    "contextual A1",
                    command=0x90,
                    status=0xA1,
                    response=b"\x12\x04\xA1\xB7",
                )
            self.state = 1
            return _LEGACY_SEED
        if args == self._compute_ms41_key(0x1E, _LEGACY_SEED):
            self.state = 2
            return b"\x00"
        raise AssertionError(f"unexpected authorization payload {args.hex(' ')}")


def _legacy_0x90_payloads(harness):
    return [
        event[2]
        for event in harness.events
        if event[0] == "execute" and event[1] == 0x90
    ]


def test_legacy_writer_uses_the_shared_243_byte_ceiling():
    assert MAX_FLASH_DATA == DS2Interface.WRITE_CHUNK == 243


def test_legacy_program_writer_trims_the_final_block(monkeypatch):
    d = DS2Interface("COM1")
    writes = []
    monkeypatch.setattr(
        d,
        "_write_block",
        lambda address, data, log_fn=None: writes.append((address, bytes(data))),
    )
    image = bytearray(b"\xFF" * 0x4000)
    image[0] = 0
    image[MAX_FLASH_DATA + 4] = 0

    written, skipped = d._write_program_sectors(bytes(image), 0, len(image))

    assert (written, skipped) == (2, 0)
    assert [(address, len(data)) for address, data in writes] == [(0, 243), (243, 5)]


def test_legacy_partial_writer_trims_the_final_block(monkeypatch):
    d = DS2Interface("COM1")
    writes = []
    monkeypatch.setattr(d, "read_mem", lambda *_args: b"\x00")
    monkeypatch.setattr(d, "_erase_sector", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(d, "status", lambda: b"")
    monkeypatch.setattr(d, "verify_program_region", lambda **_kwargs: (True, 1))
    monkeypatch.setattr(
        d,
        "_write_block",
        lambda address, data, log_fn=None: writes.append((address, bytes(data))),
    )
    tune = bytearray(b"\xFF" * d.PARTIAL_SIZE)
    tune[0] = 0
    tune[MAX_FLASH_DATA + 4] = 0

    d.write_partial(bytes(tune), skip_unlock=True, skip_prepare=True)

    assert [(address, len(data)) for address, data in writes] == [
        (d.PARTIAL_DS2_ADDR, 243),
        (d.PARTIAL_DS2_ADDR + 243, 5),
    ]


def test_legacy_full_writer_trims_the_tune_tail(monkeypatch):
    d = DS2Interface("COM1")
    writes = []
    monkeypatch.setattr(d, "read_mem", lambda *_args: b"\x00")
    monkeypatch.setattr(d, "_erase_sector", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(d, "status", lambda: b"")
    monkeypatch.setattr(d, "verify_program_region", lambda **_kwargs: (True, 1))
    monkeypatch.setattr(
        d,
        "_write_block",
        lambda address, data, log_fn=None: writes.append((address, bytes(data))),
    )
    ds2_image = bytearray(b"\xFF" * d.FULL_SIZE)
    ds2_image[0x2000] = 0
    ds2_image[d._TUNE_DS2_START] = 0
    ds2_image[d._TUNE_DS2_START + MAX_FLASH_DATA + 4] = 0

    d.write_full(
        ds2_image_to_file_layout(ds2_image),
        skip_unlock=True,
        skip_prepare=True,
    )

    tune_writes = [
        (address, len(data))
        for address, data in writes
        if d._TUNE_DS2_START <= address <= d._TUNE_DS2_END
    ]
    assert tune_writes == [
        (d._TUNE_DS2_START, 243),
        (d._TUNE_DS2_START + 243, 5),
    ]


def test_legacy_unlock_defaults_to_proven_challenge_and_sends_one_key():
    d = _LegacyAuthorizationHarness()
    messages = []

    assert d.unlock_write(log_fn=lambda message, *_args: messages.append(message)) == b"\x00"

    assert _legacy_0x90_payloads(d) == [
        b"BMW\x1e",
        d._compute_ms41_key(0x1E, _LEGACY_SEED),
    ]
    assert (d.state, d.wrong_keys) == (2, 0)
    assert messages == [
        "MS41 flash-mode marker (initial authorization): E740=0x00"
    ]


def test_legacy_unlock_does_not_use_native_fast_reentry_latch():
    d = _LegacyAuthorizationHarness()

    assert d.unlock_write() == b"\x00"

    read_addresses = [
        event[1]
        for event in d.events
        if event[0] == "read"
    ]
    assert NATIVE_FAST_REENTRY_TIMER_ADDRESS not in read_addresses
    assert NATIVE_FAST_REENTRY_LATCH_ADDRESS not in read_addresses


def test_legacy_clean_a1_waits_once_refreshes_preamble_then_retries(monkeypatch):
    d = _LegacyAuthorizationHarness(challenge_a1=1, challenge_a1_state=0)
    messages = []
    monkeypatch.setattr(
        ds2.time,
        "sleep",
        lambda seconds: d.events.append(("sleep", float(seconds))),
    )

    assert d.unlock_write(log_fn=lambda message, *_args: messages.append(message)) == b"\x00"

    assert _legacy_0x90_payloads(d) == [
        b"BMW\x1e",
        b"BMW\x1e",
        d._compute_ms41_key(0x1E, _LEGACY_SEED),
    ]
    retry_flow = []
    for event in d.events:
        if event[:2] == ("execute", 0x90) and event[2] == b"BMW\x1e":
            retry_flow.append(("challenge",))
        elif event[0] == "sleep":
            retry_flow.append(event)
        elif event == ("prepare",):
            retry_flow.append(event)
        elif event == ("read", 0x2001, 12):
            retry_flow.append(("read_preamble",))
        elif event == ("status",):
            retry_flow.append(event)
    assert retry_flow == [
        ("challenge",),
        ("sleep", 10.0),
        ("prepare",),
        ("read_preamble",),
        ("status",),
        ("challenge",),
    ]
    assert messages == [
        "MS41 flash-mode marker (initial authorization): E740=0x00",
        "MS41 flash-mode marker (after challenge A1 attempt 1): E740=0x00",
        "ECU seed not ready; waiting 10 seconds before one final retry",
    ]
    assert MAX_INITIAL_SEED_ATTEMPTS == 2
    assert INITIAL_SEED_RETRY_DELAY == 10.0
    assert (d.state, d.wrong_keys) == (2, 0)


def test_legacy_clean_a1_stops_after_second_challenge(monkeypatch):
    d = _LegacyAuthorizationHarness(
        challenge_a1=MAX_INITIAL_SEED_ATTEMPTS,
        challenge_a1_state=0,
    )
    sleeps = []
    monkeypatch.setattr(ds2.time, "sleep", lambda seconds: sleeps.append(seconds))

    with pytest.raises(ds2.DS2NegativeResponse, match="after 2 bounded"):
        d.unlock_write()

    assert _legacy_0x90_payloads(d) == [b"BMW\x1e", b"BMW\x1e"]
    assert sleeps == [10.0]


@pytest.mark.parametrize(
    "seed_error",
    (
        ds2.DS2Error("simulated challenge timeout"),
        ds2.DS2NegativeResponse(
            "malformed contextual A1",
            command=0x90,
            status=0xA1,
            response=bytes.fromhex("12 05 A1 00 B6"),
        ),
    ),
    ids=("transport-timeout", "a1-with-payload"),
)
def test_legacy_non_safe_seed_failure_never_retries(monkeypatch, seed_error):
    d = _LegacyAuthorizationHarness()

    def fail_challenge(command, args=b"", timeout=None):
        del timeout
        d.events.append(("execute", command, bytes(args)))
        raise seed_error

    monkeypatch.setattr(d, "execute", fail_challenge)

    with pytest.raises(type(seed_error)):
        d.unlock_write()

    assert _legacy_0x90_payloads(d) == [b"BMW\x1e"]
    assert ("prepare",) not in d.events
    assert ("status",) not in d.events


def test_legacy_a1_in_pending_key_state_never_repeats_challenge():
    d = _LegacyAuthorizationHarness(challenge_a1=1, challenge_a1_state=1)

    with pytest.raises(ds2.DS2Error, match="E658=1"):
        d.unlock_write()

    assert _legacy_0x90_payloads(d) == [b"BMW\x1e"]
    assert d.wrong_keys == 0


def test_legacy_a1_with_counter_change_never_repeats_challenge():
    d = _LegacyAuthorizationHarness(
        challenge_a1=1,
        challenge_a1_state=0,
        challenge_a1_wrong_key_increment=True,
    )

    with pytest.raises(ds2.DS2Error, match="E658=0, E74B=1"):
        d.unlock_write()

    assert _legacy_0x90_payloads(d) == [b"BMW\x1e"]


@pytest.mark.parametrize(("state", "wrong_keys"), ((1, 0), (0, 2)))
def test_legacy_unsafe_auth_state_sends_no_0x90(state, wrong_keys):
    d = _LegacyAuthorizationHarness(state=state, wrong_keys=wrong_keys)

    with pytest.raises(ds2.DS2Error, match="turn ignition off"):
        d.unlock_write()

    assert _legacy_0x90_payloads(d) == []


def test_legacy_existing_authorization_is_confirmed_without_key():
    d = _LegacyAuthorizationHarness(state=2)

    assert d.unlock_write() == b"\x00"
    assert _legacy_0x90_payloads(d) == [b"BMW\x1e"]


def test_wire_decoded_a1_preserves_command_status_and_payload_context():
    class A1Serial:
        is_open = True

        def __init__(self):
            self.timeout = 1.5
            self.pending = bytearray()

        def reset_input_buffer(self):
            self.pending.clear()

        def write(self, _frame):
            response = bytearray((0x12, 0x05, 0xA1, 0x7E))
            response.append(_xor(response))
            self.pending.extend(response)
            return len(_frame)

        def flush(self):
            pass

        def read(self, count):
            data = bytes(self.pending[:count])
            del self.pending[:count]
            return data

    d = DS2Interface("COM1", echo=False)
    d._ser = A1Serial()

    with pytest.raises(ds2.DS2NegativeResponse) as caught:
        d.execute(0x90, b"BMW\x1e")

    assert caught.value.command == 0x90
    assert caught.value.status == 0xA1
    assert caught.value.payload == b"\x7e"
    assert caught.value.response == bytes.fromhex("12 05 A1 7E C8")


@pytest.mark.parametrize("command,checksum", [(0x22, 0x30), (0x23, 0x31), (0x2B, 0x39)])
@pytest.mark.parametrize("status", [0xA0, 0xA1, 0xB0, 0xFF])
def test_systemcheck_wire_commands_require_a0_and_use_selector_five(command, checksum, status):
    class Serial:
        is_open = True
        timeout = 1.5

        def __init__(self):
            self.pending = bytearray()
            self.frames = []

        def reset_input_buffer(self):
            self.pending.clear()

        def write(self, frame):
            self.frames.append(bytes(frame))
            reply = bytearray((0x12, 0x05, status, 0x00))
            reply.append(_xor(reply))
            self.pending.extend(reply)
            return len(frame)

        def flush(self):
            pass

        def read(self, count):
            result = bytes(self.pending[:count])
            del self.pending[:count]
            return result

    interface = DS2Interface("COM1", echo=False)
    interface._ser = serial = Serial()
    if status == 0xA0:
        assert interface.execute(command, b"\x05") == b"\x00"
    else:
        with pytest.raises(ds2.DS2NegativeResponse) as caught:
            interface.execute(command, b"\x05")
        assert caught.value.command == command and caught.value.status == status
    assert serial.frames == [bytes((0x12, 0x05, command, 0x05, checksum))]


def test_factory_battery_voltage_telegram_decodes_big_endian(monkeypatch):
    d = DS2Interface("COM1")
    calls = []
    monkeypatch.setattr(
        d, "execute",
        lambda command, args=b"":
        (calls.append((command, bytes(args))), b"\x00\x7B")[1],
    )

    assert d.read_battery_voltage() == pytest.approx(12.423)
    assert calls == [(ds2.DS2Commands.TELEGRAM, b"\x02\x0E\x00\x00\x07")]
    assert d._command_frame(*calls[0]) == bytes.fromhex(
        "12 09 0B 02 0E 00 00 07 1B")

    monkeypatch.setattr(d, "execute", lambda *_args, **_kwargs: b"\x7B")
    with pytest.raises(ds2.DS2Error, match="payload length 1"):
        d.read_battery_voltage()


def test_send_frame_rejects_short_tx_and_impossible_reply(monkeypatch):
    class Serial:
        is_open = True

        def __init__(self, written):
            self.written = written

        def reset_input_buffer(self):
            pass

        def write(self, _frame):
            return self.written

        def flush(self):
            pass

    d = DS2Interface("COM1")
    frame = bytes.fromhex("44 04 00 40")
    d._ser = Serial(3)
    with pytest.raises(ds2.DS2Error, match="short write"):
        d.send_frame(frame, 0x44)

    d._ser = Serial(4)
    monkeypatch.setattr(d, "_discard_echo", lambda _frame: None)
    monkeypatch.setattr(d, "_read_exact", lambda *_args: bytes.fromhex("44 03"))
    with pytest.raises(ds2.DS2Error, match="implausible response length 3"):
        d.send_frame(frame, 0x44)


def test_bmw_fast_transport_frames_and_validates_mk60_reply(monkeypatch):
    class Serial:
        is_open = True

        def __init__(self):
            self.writes = []

        def reset_input_buffer(self):
            pass

        def write(self, frame):
            self.writes.append(bytes(frame))
            return len(frame)

        def flush(self):
            pass

    request = bytes.fromhex("B8 29 F1 03 22 30 00")
    response_body = bytes.fromhex("B8 F1 29 04 62 30 00 01")
    response = response_body + bytes((_xor(response_body),))
    reads = iter((response[:4], response[4:]))
    d = DS2Interface("COM1", echo=False)
    d._ser = Serial()
    monkeypatch.setattr(d, "_read_exact", lambda *_args: next(reads))

    assert d.send_bmw_fast(request, target=0x29) == response
    assert d._ser.writes == [request + bytes((_xor(request),))]

    bad = bytearray(response)
    bad[-1] ^= 1
    reads = iter((bytes(bad[:4]), bytes(bad[4:])))
    monkeypatch.setattr(d, "_read_exact", lambda *_args: next(reads))
    with pytest.raises(ds2.DS2ChecksumError, match="BMW-Fast"):
        d.send_bmw_fast(request, target=0x29)


class _FakeReadSerial:
    """Answers every READ_MEM (0x06) execute() with a valid zero-filled response.
    Enough to drive read_full/read_memory_range end-to-end without real I/O."""
    is_open = True

    def __init__(self, payload_deltas=()):
        self.timeout = 1.5
        self._pending = b""
        self.payload_deltas = iter(payload_deltas)
        self.requests = []

    def reset_input_buffer(self): self._pending = b""
    def reset_output_buffer(self): pass
    def flush(self): pass
    def setDTR(self, v): pass
    def setRTS(self, v): pass

    def write(self, frame):
        args = frame[3:-1]                      # READ_MEM args = addr(4) + len(1)
        n = args[4] if len(args) >= 5 else 1
        self.requests.append((int.from_bytes(args[:4], "big"), n))
        n += next(self.payload_deltas, 0)
        resp = bytes([0x12, n + 4, 0xA0]) + bytes(n)
        self._pending = resp + bytes([_xor(resp)])
        return len(frame)

    def read(self, n):
        chunk, self._pending = self._pending[:n], self._pending[n:]
        return chunk


@pytest.mark.parametrize("payload_delta", (-1, 0, 1))
def test_read_mem_requires_exact_payload_length(payload_delta):
    d = DS2Interface("COM_TEST", echo=False)
    d._ser = _FakeReadSerial((payload_delta,))

    if payload_delta:
        with pytest.raises(ds2.DS2Error, match="expected 4 bytes, got"):
            d.read_mem(0x10000, 4)
    else:
        assert d.read_mem(0x10000, 4) == bytes(4)
    assert d._ser.requests == [(0x10000, 4)]


@pytest.mark.parametrize("payload_delta", (-1, 1))
def test_read_range_retries_wrong_length_at_same_address(monkeypatch, payload_delta):
    monkeypatch.setattr(ds2.time, "sleep", lambda _seconds: None)
    d = DS2Interface("COM_TEST", echo=False)
    d._ser = _FakeReadSerial((payload_delta,))
    progress = []

    assert d.read_memory_range(
        0x10000, 8, chunk=4,
        progress_cb=lambda done, total, label: progress.append((done, total)),
    ) == bytes(8)
    assert d._ser.requests == [(0x10000, 4), (0x10000, 4), (0x10004, 4)]
    assert progress == [(4, 8), (8, 8)]


@pytest.mark.parametrize("payload_delta", (-1, 1))
def test_read_range_exhausts_wrong_length_retries(monkeypatch, payload_delta):
    monkeypatch.setattr(ds2.time, "sleep", lambda _seconds: None)
    d = DS2Interface("COM_TEST", echo=False)
    d._ser = _FakeReadSerial((payload_delta,) * 3)
    progress = []

    with pytest.raises(ds2.DS2Error, match="expected 4 bytes, got"):
        d.read_memory_range(
            0x10000, 8, chunk=4,
            progress_cb=lambda done, total, label: progress.append((done, total)),
        )
    assert d._ser.requests == [(0x10000, 4)] * 3
    assert progress == []


def test_read_full_forwards_numeric_progress():
    """Regression: read_full's per-block progress callback must forward numeric
    (done, total, label) — a prior version captured the block base in a slot that
    the 3rd positional label argument clobbered, raising
    'can only concatenate str (not "int") to str' on every full read."""
    d = DS2Interface(port="COM1", baud=9600, echo=False)
    d._ser = _FakeReadSerial()

    seen = []
    d.read_full(progress_cb=lambda done, total, label="": seen.append((done, total, label)))

    assert seen, "progress callback never fired"
    for done, total, label in seen:
        assert isinstance(done, int) and isinstance(total, int)
        assert isinstance(label, str)
    # progress must be monotonic within [0, FULL_SIZE]
    assert max(done for done, _, _ in seen) <= DS2Interface.FULL_SIZE


def test_open_prefers_d2xx_when_available(monkeypatch):
    calls = []

    class FakeD2XX:
        def __init__(self, **kw):
            calls.append(("d2xx", kw))
        def setDTR(self, v): pass
        def setRTS(self, v): pass
        @property
        def is_open(self): return True
        def close(self): pass

    monkeypatch.setattr(ds2, "_import_d2xx_serial", lambda: FakeD2XX)
    d = ds2.DS2Interface(port="COM7", baud=9600)
    d.open()
    assert calls and calls[0][0] == "d2xx"
    assert d._ser.__class__ is FakeD2XX
    assert d.uses_d2xx is True


def test_injected_serial_factory_bypasses_desktop_backends(monkeypatch):
    calls = []

    class InjectedSerial:
        transport_name = "injected_usb"
        native_fast_capable = True

        def __init__(self, **kwargs):
            calls.append(kwargs)
            self._open = True

        def setDTR(self, _value):
            pass

        def setRTS(self, _value):
            pass

        @property
        def is_open(self):
            return self._open

        def close(self):
            self._open = False

    monkeypatch.setattr(
        ds2,
        "_import_d2xx_serial",
        lambda: (_ for _ in ()).throw(AssertionError("D2XX must not be imported")),
    )
    monkeypatch.setattr(ds2, "serial", None)

    d = ds2.DS2Interface(
        port="usb:0403:6001", baud=9600, serial_factory=InjectedSerial)
    d.open()

    assert calls == [{
        "port": "usb:0403:6001",
        "baudrate": 9600,
        "timeout": ds2.READ_TIMEOUT,
        "write_timeout": 3.0,
        "two_stop": True,
    }]
    assert d.transport_name == "injected_usb"
    assert d.native_fast_capable is True
    assert d.uses_d2xx is False


def test_d2xx_does_not_require_pyserial_to_be_installed(monkeypatch):
    class FakeD2XX:
        def __init__(self, **_kw): pass
        def setDTR(self, _value): pass
        def setRTS(self, _value): pass
        @property
        def is_open(self): return True
        def close(self): pass

    monkeypatch.setattr(ds2, "serial", None)
    monkeypatch.setattr(ds2, "_import_d2xx_serial", lambda: FakeD2XX)
    d = ds2.DS2Interface(port="COM7", baud=9600)
    d.open()
    assert d.uses_d2xx is True


def test_open_falls_back_to_pyserial_when_d2xx_unavailable(monkeypatch):
    def _boom():
        raise ImportError("no ftd2xx")
    monkeypatch.setattr(ds2, "_import_d2xx_serial", _boom)

    calls = []
    class FakeSerial:
        def __init__(self, **kw):
            calls.append(kw)
        def setDTR(self, v): pass
        def setRTS(self, v): pass
        @property
        def is_open(self): return True
        def close(self): pass

    monkeypatch.setattr(ds2, "serial", type("S", (), {
        "Serial": FakeSerial, "EIGHTBITS": 8, "PARITY_EVEN": "E", "STOPBITS_TWO": 2,
    }))
    d = ds2.DS2Interface(port="COM7", baud=9600)
    d.open()
    assert calls and d._ser.__class__ is FakeSerial
    assert d.transport_name == "pyserial"


def test_open_falls_back_when_d2xx_construction_raises(monkeypatch):
    def _ok_import():
        class Boom:
            def __init__(self, **kw):
                raise OSError("device not found")
        return Boom
    monkeypatch.setattr(ds2, "_import_d2xx_serial", _ok_import)

    calls = []
    class FakeSerial:
        def __init__(self, **kw):
            calls.append(kw)
        def setDTR(self, v): pass
        def setRTS(self, v): pass
        @property
        def is_open(self): return True
        def close(self): pass

    monkeypatch.setattr(ds2, "serial", type("S", (), {
        "Serial": FakeSerial, "EIGHTBITS": 8, "PARITY_EVEN": "E", "STOPBITS_TWO": 2,
    }))
    d = ds2.DS2Interface(port="COM7", baud=9600)
    d.open()
    assert calls and d._ser.__class__ is FakeSerial


class _FakeD2XXDriver:
    def __init__(self, com_ports=(3, 7), fail_baud=False, latency_statuses=None,
                 queue_status=(0, 0, 0)):
        self.com_ports = tuple(com_ports)
        self.fail_baud = fail_baud
        self.latency_statuses = list(latency_statuses or ())
        self.latency_calls = []
        self.handles = {}
        self.closed = []
        self.purge_calls = []
        self.queue_status = tuple(queue_status)

    @staticmethod
    def _set(pointer, ctype, value):
        ctypes.cast(pointer, ctypes.POINTER(ctype))[0] = value

    def FT_CreateDeviceInfoList(self, pointer):
        self._set(pointer, ctypes.c_ulong, len(self.com_ports)); return 0
    def FT_Open(self, index, pointer):
        handle = 100 + int(index)
        self.handles[handle] = int(index)
        self._set(pointer, ctypes.c_void_p, handle); return 0
    def FT_GetComPortNumber(self, handle, pointer):
        self._set(pointer, ctypes.c_long, self.com_ports[self.handles[handle.value]]); return 0
    def FT_Close(self, handle):
        self.closed.append(handle.value); return 0
    def FT_SetDataCharacteristics(self, *_args): return 0
    def FT_SetBaudRate(self, *_args): return 5 if self.fail_baud else 0
    def FT_SetLatencyTimer(self, _handle, value):
        self.latency_calls.append(int(value.value))
        return self.latency_statuses.pop(0) if self.latency_statuses else 0
    def FT_SetTimeouts(self, *_args): return 0
    def FT_Purge(self, _handle, mask):
        self.purge_calls.append(int(mask)); return 0
    def FT_GetStatus(self, _handle, rx, tx, events):
        self._set(rx, ctypes.c_ulong, self.queue_status[0])
        self._set(tx, ctypes.c_ulong, self.queue_status[1])
        self._set(events, ctypes.c_ulong, self.queue_status[2])
        return 0


def test_d2xx_binds_to_the_selected_com_port(monkeypatch):
    from engines.softbsl import d2xx_serial
    driver = _FakeD2XXDriver((3, 7))
    monkeypatch.setattr(d2xx_serial, "_ft", driver)

    serial = d2xx_serial.D2XXSerial(port="COM7")
    assert serial.index == 1
    assert 100 in driver.closed                 # non-matching COM3 probe was closed
    assert 101 not in driver.closed
    serial.close()
    assert 101 in driver.closed


def test_d2xx_open_purges_both_queues_and_exposes_full_status(monkeypatch):
    from engines.softbsl import d2xx_serial
    driver = _FakeD2XXDriver((7,), queue_status=(3, 2, 1))
    monkeypatch.setattr(d2xx_serial, "_ft", driver)

    serial = d2xx_serial.D2XXSerial(port="COM7")

    assert driver.purge_calls == [d2xx_serial._PURGE_RX | d2xx_serial._PURGE_TX]
    assert serial.queue_status() == (3, 2, 1)
    assert serial.in_waiting == 3
    serial.close()


def test_d2xx_prefers_one_ms_latency_and_falls_back_to_two(monkeypatch):
    from engines.softbsl import d2xx_serial
    driver = _FakeD2XXDriver((7,), latency_statuses=[5, 0])
    monkeypatch.setattr(d2xx_serial, "_ft", driver)

    serial = d2xx_serial.D2XXSerial(port="COM7")
    assert driver.latency_calls == [1, 2]
    assert serial.latency_timer_ms == 2
    serial.close()


def test_d2xx_configuration_failure_closes_the_open_handle(monkeypatch):
    from engines.softbsl import d2xx_serial
    driver = _FakeD2XXDriver((7,), fail_baud=True)
    monkeypatch.setattr(d2xx_serial, "_ft", driver)

    try:
        d2xx_serial.D2XXSerial(port="COM7")
        assert False, "expected D2XX configuration failure"
    except d2xx_serial.D2XXError:
        pass
    assert driver.closed == [100]


def test_d2xx_maps_none_parity_for_raw_bsl_framing():
    from engines.softbsl.d2xx_serial import D2XXSerial

    assert D2XXSerial._parity_code(0) == 0
    assert D2XXSerial._parity_code("N") == 0
    assert D2XXSerial._parity_code("E") == 2
def test_direct_tap_echo_false_skips_echo_read(monkeypatch):
    d = DS2Interface(port="COM1", baud=9600, echo=False)
    monkeypatch.setattr(d, "_read_exact",
                        lambda *_args: (_ for _ in ()).throw(AssertionError("echo read attempted")))
    d._discard_echo(b"\x12\x04\x00\x16")


def test_kline_echo_true_consumes_exact_transmitted_frame(monkeypatch):
    d = DS2Interface(port="COM1", baud=9600, echo=True)
    seen = []
    monkeypatch.setattr(ds2.time, "sleep", lambda seconds: seen.append(("sleep", seconds)))
    monkeypatch.setattr(d, "_read_exact", lambda n, timeout: seen.append(("read", n, timeout)) or bytes(n))
    frame = b"\x12\x04\x00\x16"
    d._discard_echo(frame)
    assert seen[-1] == ("read", len(frame), d._ECHO_READ_TMO)


def test_kline_echo_uses_transport_specific_timeout(monkeypatch):
    d = DS2Interface(port="injected-ft232:7", baud=9600, echo=True)
    d._ser = type("InjectedSerial", (), {"echo_read_timeout": 0.050})()
    seen = []
    monkeypatch.setattr(ds2.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(
        d, "_read_exact",
        lambda n, timeout: seen.append((n, timeout)) or bytes(n),
    )

    frame = b"\x12\x04\x00\x16"
    d._discard_echo(frame)

    assert seen == [(len(frame), 0.050)]


class _TxOnlySerial:
    is_open = True

    def __init__(self, *, echo=True, short_write=False):
        self.echo = echo
        self.short_write = short_write
        self.pending = b""
        self.writes = []
        self.read_calls = 0

    def reset_input_buffer(self):
        self.pending = b""

    def write(self, frame):
        frame = bytes(frame)
        self.writes.append(frame)
        if self.echo:
            self.pending = frame
        return len(frame) - 1 if self.short_write else len(frame)

    def flush(self):
        pass

    def read(self, size):
        self.read_calls += 1
        data, self.pending = self.pending[:size], self.pending[size:]
        return data


def test_send_no_response_transmits_and_validates_the_complete_kline_echo(monkeypatch):
    serial = _TxOnlySerial(echo=True)
    d = DS2Interface(port="COM1", baud=9600, echo=True)
    d._ser = serial
    monkeypatch.setattr(ds2.time, "sleep", lambda _seconds: None)

    d.send_no_response(0x2A)

    expected = bytes([0x12, 0x04, 0x2A, 0x12 ^ 0x04 ^ 0x2A])
    assert serial.writes == [expected]
    assert serial.read_calls == 1                 # echo only; no ECU-response read


def test_send_no_response_direct_tap_does_not_attempt_a_read():
    serial = _TxOnlySerial(echo=False)
    d = DS2Interface(port="COM1", baud=9600, echo=False)
    d._ser = serial

    d.send_no_response(0x2A)

    assert len(serial.writes) == 1
    assert serial.read_calls == 0


def test_send_no_response_rejects_a_short_adapter_write():
    serial = _TxOnlySerial(echo=False, short_write=True)
    d = DS2Interface(port="COM1", baud=9600, echo=False)
    d._ser = serial

    try:
        d.send_no_response(0x2A)
        assert False, "expected a short-write failure"
    except ds2.DS2Error as error:
        assert "short write" in str(error)


def test_ms412_batch_setup_includes_all_fast_logger_parameters():
    payload = DS2Interface._build_batch_setup("1406464")
    assert payload[:2] == bytes((0x01, 24))
    assert len(payload) == 122
    assert all(payload[offset] in (0, 1) for offset in range(2, len(payload), 5))
    # Dynamic MS41.2/MS41.3 addresses: injector PW, load, TPS, and both trim banks.
    for entry in ("010000EF7E", "010000FC52", "000000E8D0",
                  "010000F030", "010000F0DC", "000000F01F", "000000F0CB",
                  "000000FC9D"):
        assert bytes.fromhex(entry) in payload
    # Shared parameters that previously required six extra cmd-0x06 transactions.
    for entry in ("010000DA36", "000000DA63", "000000E9D9", "000000E9E6"):
        assert bytes.fromhex(entry) in payload
    # The formerly discarded slots now carry state bytes and universal ADC inputs.
    for entry in ("000000DA56", "000000FD24", "000000FD14",
                  "010000FA9A", "010000FA98", "010000FA9E"):
        assert bytes.fromhex(entry) in payload
    assert bytes.fromhex("000000F189") not in payload
    assert bytes.fromhex("000000F191") not in payload


def test_ms410_batch_setup_uses_normalized_tps_and_ms410_battery():
    payload = DS2Interface._build_batch_setup("1429861")

    assert bytes.fromhex("000000E8D0") in payload
    assert bytes.fromhex("000000FB47") in payload
    assert bytes.fromhex("000000E8D7") not in payload
    assert bytes.fromhex("000000FC9D") not in payload


@pytest.mark.parametrize("entries,expected_frame", [
    ([(0xDA2A, 2)], bytes.fromhex("12 0B 0B 01 01 01 00 00 DA 2A E3")),
    ([(0xDA2A, 2), (0xE989, 1), (0x13010, 1), (0xE854, 2),
      (0xFD14, 1), (0xFD30, 2), (0xE861, 1)], bytes.fromhex(
          "12 29 0B 01 07 01 00 00 DA 2A 00 00 00 E9 89 00 00 01 30 10 "
          "01 00 00 E8 54 00 00 00 FD 14 01 00 00 FD 30 00 00 00 E8 61 97")),
    ([(0x1FFFE, 2)] * 49,
     bytes.fromhex("12 FB 0B 01 31") + bytes.fromhex("01 00 01 FF FE") * 49 + b"\xD3"),
])
def test_variable_batch_setup_and_minimal_poll_exact_wire_frames(entries, expected_frame):
    reply_payload = bytes(range(sum(length for _address, length in entries)))

    class Serial(_FakeReadSerial):
        def __init__(self):
            super().__init__()
            self.frames = []

        def write(self, frame):
            self.frames.append(bytes(frame))
            payload = b"" if frame[3] == 0x01 else reply_payload
            response = bytes((0x12, len(payload) + 4, 0xA0)) + payload
            self._pending = response + bytes((_xor(response),))
            return len(frame)

    interface = DS2Interface("COM_TEST", echo=False)
    interface._ser = serial = Serial()
    interface.setup_telegram_batch(entries=entries)
    assert serial.frames == [expected_frame]
    assert interface.poll_telegram_batch() == reply_payload
    assert serial.frames == [expected_frame, bytes.fromhex("12 05 0B 00 1C")]


@pytest.mark.parametrize("entries,message", [
    ([], "requires 1"), ([(0xDA2A, 2)] * 50, "got 50"),
    ([(0xE855, 2)], "must be even"), ([(0x1FFFF, 2)], "must be even"),
    ([(0x20000, 1)], "outside 17-bit"), ([(-1, 1)], "outside 17-bit"),
    ([(0xE854, 0)], "entry length"), ([(0xE854, 3)], "entry length"),
])
def test_invalid_batch_plan_is_rejected_before_transport(entries, message, monkeypatch):
    interface = DS2Interface("COM_TEST")
    monkeypatch.setattr(interface, "execute", lambda *_args: pytest.fail("invalid setup sent"))
    with pytest.raises(ValueError, match=message):
        interface.setup_telegram_batch(entries=entries)


def test_batch_byte_addresses_include_odd_and_17_bit_boundary():
    assert DS2Interface._build_batch_setup(entries=[(0xE855, 1), (0x1FFFF, 1)]) == bytes.fromhex(
        "01 02 00 00 00 E8 55 00 00 01 FF FF")


def test_adaptation_clear_uses_factory_family_frame_lengths():
    interface = DS2Interface("COM1")
    calls = []
    interface.execute = lambda command, payload=b"", **_kwargs: calls.append(
        (command, payload)
    ) or b""

    interface.clear_adaptations(*interface.ADAPT_ALL_MS410)
    interface.clear_adaptations(*interface.ADAPT_ALL)

    assert calls == [
        (ds2.DS2Commands.CLEAR_ADAPT, b"\xFF"),
        (ds2.DS2Commands.CLEAR_ADAPT, b"\xFF\xFF"),
    ]


class _ClearSerial(_FakeReadSerial):
    def __init__(self, *replies):
        super().__init__()
        self.replies = iter(replies)

    def write(self, frame):
        self.requests.append(bytes(frame))
        reply = next(self.replies)
        response = bytes((0x12, len(reply) + 3)) + reply
        self._pending = response + bytes((_xor(response),))
        return len(frame)


@pytest.mark.parametrize("method", ["clear_dtc", "clear_adaptations"])
@pytest.mark.parametrize("reply", [b"\xA0", b"\xA0\x00", b"\xFF", b"\xA2", b"\xA1\x00"])
def test_clear_requires_empty_positive_ack_and_never_replays_ambiguous_replies(method, reply):
    interface = DS2Interface("COM_TEST", echo=False)
    interface._ser = serial = _ClearSerial(reply)
    clear = getattr(interface, method)
    if reply == b"\xA0":
        assert clear() == b""
    elif reply[0] == 0xA0:
        with pytest.raises(ds2.DS2Error, match="Unexpected data"):
            clear()
    else:
        with pytest.raises(ds2.DS2NegativeResponse) as caught:
            clear()
        assert caught.value.status == reply[0]
    assert len(serial.requests) == 1


@pytest.mark.parametrize("selectors,frame", [
    (DS2Interface.ADAPT_ALL_MS410, "12 05 43 FF AB"),
    (DS2Interface.ADAPT_ALL, "12 06 43 FF FF 57"),
    (DS2Interface.ADAPT_LAMBDA, "12 06 43 04 00 53"),
])
def test_adaptation_clear_repeats_same_selector_only_on_explicit_busy(selectors, frame):
    interface = DS2Interface("COM_TEST", echo=False)
    interface._ser = serial = _ClearSerial(b"\xA1", b"\xA0")
    assert interface.clear_adaptations(*selectors) == b""
    assert serial.requests == [bytes.fromhex(frame)] * 2


def test_adaptation_clear_busy_is_bounded_and_dtc_clear_is_single_shot():
    interface = DS2Interface("COM_TEST", echo=False)
    interface._ser = serial = _ClearSerial(*([b"\xA1"] * 32))
    with pytest.raises(ds2.DS2Error, match="remained busy"):
        interface.clear_adaptations()
    assert len(serial.requests) == 32

    interface._ser = serial = _ClearSerial(b"\xA1")
    with pytest.raises(ds2.DS2NegativeResponse) as caught:
        interface.clear_dtc()
    assert caught.value.status == 0xA1
    assert serial.requests == [bytes.fromhex("12 04 05 13")]


def test_adaptation_clear_does_not_retry_timeout_or_bad_checksum(monkeypatch):
    interface = DS2Interface("COM_TEST", echo=False)
    for error in (ds2.DS2Timeout("timeout"), ds2.DS2ChecksumError("bad checksum")):
        calls = []

        def fail(command, payload):
            calls.append((command, payload))
            raise error

        monkeypatch.setattr(interface, "execute", fail)
        with pytest.raises(type(error)):
            interface.clear_adaptations()
        assert calls == [(0x43, b"\xFF\xFF")]


@pytest.mark.parametrize("method", ["execute", "send_no_response", "send_frame", "send_bmw_fast"])
@pytest.mark.parametrize("write_timeout", [0.15, None])
def test_pyserial_stuck_drain_is_bounded_for_every_shared_sender(monkeypatch, method, write_timeout):
    class StuckSerial(_FakeReadSerial):
        out_waiting = 1
        def flush(self):
            pytest.fail("unbounded pyserial.flush must not be called")
        def read(self, count):
            pytest.fail("must not read a response before TX drains")

    now = [0.0]
    monkeypatch.setattr(ds2.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(ds2.time, "sleep", lambda delay: now.__setitem__(0, now[0] + delay))
    d = DS2Interface("COM_TEST", echo=False)
    d._ser = StuckSerial()
    d._ser.write_timeout = write_timeout
    d.transport_name = "pyserial"
    args = {
        "execute": (0x00,), "send_no_response": (0x2A,),
        "send_frame": (bytes.fromhex("44 04 00 40"), 0x44),
        "send_bmw_fast": (bytes.fromhex("B8 29 F1 01 00"), 0x29),
    }[method]
    with pytest.raises(ds2.DS2Timeout, match="transmit queue did not drain"):
        getattr(d, method)(*args)
    assert now[0] == pytest.approx(3.0 if write_timeout is None else write_timeout)


def test_output_drain_waits_for_empty_queue_and_preserves_other_transports(monkeypatch):
    queued = iter((2, 1, 0))
    calls = []
    class Serial:
        write_timeout = 3.0
        @property
        def out_waiting(self):
            return next(queued)
        def flush(self):
            calls.append("flush")

    monkeypatch.setattr(ds2.time, "sleep", lambda delay: calls.append(delay))
    d = DS2Interface("COM_TEST")
    d._ser = Serial()
    d.transport_name = "pyserial"
    d._flush_output()
    assert calls == [0.05, 0.05]
    for transport in ("d2xx", "injected_usb", None):
        d.transport_name = transport
        d._flush_output()
    assert calls == [0.05, 0.05, "flush", "flush", "flush"]


@pytest.mark.parametrize("cancel_at", ["purge", "write", "flush", "header", "body"])
def test_cancelled_io_cannot_continue_or_accept_a_late_response(cancel_at):
    events = []
    cancelled = [False]
    def event(name):
        events.append(name)
        if name == cancel_at:
            cancelled[0] = True
    def check():
        if cancelled[0]:
            raise RuntimeError("cancelled Identify")
    class Serial(_FakeReadSerial):
        def reset_input_buffer(self):
            super().reset_input_buffer()
            event("purge")
        def write(self, frame):
            result = super().write(frame)
            event("write")
            return result
        def flush(self):
            event("flush")
        def read(self, count):
            result = super().read(count)
            event("header" if count == 2 else "body")
            return result

    d = DS2Interface("COM_TEST", echo=False)
    d._ser = Serial()
    d.operation_check = check
    with pytest.raises(RuntimeError, match="cancelled Identify"):
        d.identify()
    order = ["purge", "write", "flush", "header", "body"]
    expected = order[:order.index(cancel_at) + 1]
    assert events == expected
    with pytest.raises(RuntimeError, match="cancelled Identify"):
        d.identify()
    assert events == expected  # Even a caller swallowing cancellation cannot send another probe.


@pytest.mark.parametrize("cancel_at", ["open", "dtr"])
def test_cancel_during_open_suppresses_remaining_setup_and_allows_cleanup(cancel_at):
    events = []
    def check():
        if cancel_at in events:
            raise RuntimeError("cancelled Identify")
    class Serial:
        is_open = True
        def __init__(self, **_kwargs): events.append("open")
        def setDTR(self, _value): events.append("dtr")
        def setRTS(self, _value): events.append("rts")
        def close(self): events.append("close")

    d = DS2Interface("COM_TEST", serial_factory=Serial)
    d.operation_check = check
    with pytest.raises(RuntimeError, match="cancelled Identify"):
        d.open()
    assert events == (["open"] if cancel_at == "open" else ["open", "dtr"])
    d.close()
    assert events[-1] == "close"


def test_cancelled_d2xx_open_cannot_fall_back_to_pyserial(monkeypatch):
    cancelled = [False]
    class FailedD2XX:
        def __init__(self, **_kwargs):
            cancelled[0] = True
            raise OSError("driver open failed after cancellation")
    def check():
        if cancelled[0]:
            raise RuntimeError("cancelled Identify")
    monkeypatch.setenv("SOFTBSL_D2XX", "1")
    monkeypatch.setattr(ds2, "_import_d2xx_serial", lambda: FailedD2XX)
    monkeypatch.setattr(ds2.serial, "Serial", lambda **_kwargs: pytest.fail("cancelled fallback"))
    d = DS2Interface("COM_TEST")
    d.operation_check = check
    with pytest.raises(RuntimeError, match="cancelled Identify"):
        d.open()
    assert d._ser is None


def test_execute_rechecks_cancellation_after_returned_payload(monkeypatch):
    d = DS2Interface("COM_TEST")
    cancelled = [False]
    def check():
        if cancelled[0]:
            raise RuntimeError("cancelled Identify")
    def late_response(*_args, **_kwargs):
        cancelled[0] = True
        return bytes(42)
    d.operation_check = check
    monkeypatch.setattr(d, "_execute", late_response)
    with pytest.raises(RuntimeError, match="cancelled Identify"):
        d.identify()


def test_cancel_pending_io_is_best_effort_and_never_closes():
    calls = []
    class Serial:
        def cancel_read(self):
            calls.append("cancel_read")
            raise OSError("read already completed")
        def cancel_write(self): calls.append("cancel_write")
        def close(self): pytest.fail("cancellation must not close the transport")
    d = DS2Interface("COM_TEST")
    d.cancel_pending_io()  # Opening may not yet have produced a handle.
    d._ser = Serial()
    d.cancel_pending_io()
    assert calls == ["cancel_read", "cancel_write"]
