"""Resident framing and interruption checks, with an injected port only."""
from types import SimpleNamespace

import pytest

from ds2 import DS2Error, DS2Interface, _xor
import ms42_ms43_resident as resident
from ms42_ms43_resident import ResidentReader, ResidentRejected
from tests.test_ms42_ms43_ram_workflow import response, workflow as workflow


class Serial:
    is_open = True

    def __init__(self, **kwargs):
        self.pending = b""
        self.requests = []
        self.failure = None
        self.parity = "E"
        self.baudrate = kwargs["baudrate"]

    def reset_input_buffer(self):
        self.pending = b""

    def write(self, message):
        self.requests.append(message)
        assert len(message) == message[0] + 1 and _xor(message) == 0
        assert message[1] == 1
        if self.failure == "short_write":
            return len(message) - 1
        data = b""
        if message[2] == 0x71:
            assert len(message) == 9
            address = int.from_bytes(message[3:6], "big")
            words = int.from_bytes(message[6:8], "big")
            assert address % 2 == 0 and 1 <= words <= 126
            data = bytes((address + offset) % 256
                         for word in range(words) for offset in (word * 2 + 1, word * 2))
        reply = bytes((len(data) + 3, 1, 0xA0)) + data
        reply += bytes((_xor(reply),))
        if self.failure == "xor":
            reply = reply[:-1] + bytes((reply[-1] ^ 1,))
        elif self.failure == "short_reply":
            reply = reply[:-1]
        elif self.failure == "negative":
            reply = bytes.fromhex("03 01 B0 B2")
        elif isinstance(self.failure, int):
            reply = bytes((3, 1, self.failure, 3 ^ 1 ^ self.failure))
        elif self.failure == "bad_length":
            reply = b"\x02\x01\x03"
        elif self.failure == "length_too_large":
            reply = bytes((reply[0] + 2,)) + reply[1:]
        elif self.failure == "timeout":
            reply = b""
        self.pending = (bytes(len(message)) if self.failure == "echo" else message) + reply
        return len(message)

    def read(self, count):
        result, self.pending = self.pending[:count], self.pending[count:]
        return result

    def flush(self):
        pass


@pytest.fixture
def reader(monkeypatch):
    monkeypatch.setattr("ds2.time.sleep", lambda _: None)
    link = DS2Interface("FAKE_ONLY", serial_factory=Serial, two_stop=False)
    link.open()
    return ResidentReader(SimpleNamespace(transport=link, family="MS43"))


def test_word_order_chunking_and_segment_crossing(reader):
    events = []
    assert reader._read(0x8FFF0, 508, lambda *args: events.append(args)) == bytes(
        (0xF0 + offset) % 256 for offset in range(508))
    assert [int.from_bytes(frame[3:6], "big") for frame in reader.transport._ser.requests] == [
        0x8FFF0, 0x900EC, 0x901E8]
    assert [event[0] for event in events] == [252, 504, 508]


@pytest.mark.parametrize("failure", ["short_write", "xor", "short_reply", "negative",
                                     "bad_length", "timeout", "echo"])
def test_fault_stops_read_without_replay_or_any_flash_request(reader, failure):
    reader.transport._ser.failure = failure
    with pytest.raises(DS2Error):
        reader._read(0x80000, 512)
    assert len(reader.transport._ser.requests) == 1
    assert reader.transport._ser.requests[0][2] == 0x71


@pytest.mark.parametrize("fault,received,declared", [("short_reply", 3, 4), ("length_too_large", 4, 6)])
def test_incomplete_reply_reports_lengths_without_replaying_request(reader, fault, received, declared):
    reader.transport._ser.failure = fault
    with pytest.raises(DS2Error) as failure:
        reader._exchange(0x78, b"\x00\x00\xB7\x48\xB7\xB7")
    assert str(failure.value) == (
        "Incomplete resident-service response to 0x78 "
        f"(9600 baud, parity E; received {received} of {declared} declared bytes, expected 4)")
    assert len(reader.transport._ser.requests) == 1


@pytest.mark.parametrize("baud", (9600, 187500))
@pytest.mark.parametrize("status", (0xB4, 0xD0))
def test_rejected_reply_reports_link_context_without_replaying_request(reader, baud, status):
    events = []
    reader.transport.diagnostic_fn = lambda event, fields: events.append((event, fields))
    reader.transport.baud = reader.transport._ser.baudrate = baud
    reader.transport._ser.parity = "N"
    reader.transport._ser.failure = status
    with pytest.raises(ResidentRejected) as failure:
        reader._exchange(0x02, count=12)
    assert (failure.value.command, failure.value.status) == (0x02, status)
    assert failure.value.response == bytes((3, 1, status, 3 ^ 1 ^ status))
    detail = " (flash manufacturer check failed)" if status == 0xD0 else ""
    assert str(failure.value) == (
        f"Resident command 0x02 rejected (0x{status:02X}){detail} ({baud} baud, parity N)")
    assert len(reader.transport._ser.requests) == 1
    assert len(events) == 1 and events[0][0] == "request_failed"
    assert events[0][1]["status"] == status and events[0][1]["phase"] == "validation"


def test_resident_rejection_keeps_two_argument_constructor():
    error = ResidentRejected(0x73, 0xD0)
    assert error.response == b""
    assert str(error) == (
        "Resident command 0x73 rejected (0xD0) (flash manufacturer check failed)")
    reply = bytearray.fromhex("03 01 B4 B6")
    error = ResidentRejected(2, 0xB4, response=reply)
    reply[2] = 0
    assert error.response == bytes.fromhex("03 01 B4 B6")


@pytest.mark.parametrize("address,length", [(-2, 2), (1, 2), (0, 3), (0, -2), (0xFFFFFE, 4)])
def test_invalid_range_is_rejected_before_io(reader, address, length):
    with pytest.raises(ValueError):
        reader._read(address, length)
    assert not reader.transport._ser.requests


def test_flash_commands_are_not_exposed(reader):
    for command in (0x70, 0x73, 0x74, 0x75, 0x76, 0x7A):
        with pytest.raises(ValueError):
            reader._exchange(command)
    assert not reader.transport._ser.requests


def test_cancellation_after_one_chunk_does_not_send_another(reader):
    cancelled = False

    def check():
        if cancelled:
            raise RuntimeError("cancelled")

    def progress(*_):
        nonlocal cancelled
        cancelled = True

    reader.transport.operation_check = check
    with pytest.raises(RuntimeError, match="cancelled"):
        reader._read(0x80000, 512, progress)
    assert len(reader.transport._ser.requests) == 1


def _entry_probe(workflow, monkeypatch, replies=()):
    """Reuse the existing qualified fake peer and production enter/parser."""
    ecu, peer = workflow
    entry = resident.select_reader(ecu)
    trace = dict(formats=[], requests=[], terminals=[])
    pending = list(replies)
    loader, purge, write = peer.loader, peer.reset_input_buffer, peer.write
    host_format = entry._host_format
    purged_at = [None]

    def scripted_loader(command, args):
        if command == 2 and not peer.resident_baud_selected and pending:
            reply = pending.pop(0)
            if reply is not None:
                peer.initial_probes += 1
                return reply
        return loader(command, args)

    def record_format(baud, parity):
        host_format(baud, parity)
        trace["formats"].append((baud, parity, resident.time.monotonic()))

    def record_purge():
        purge()
        purged_at[0] = resident.time.monotonic()

    def record_write(message):
        if peer.mode == "resident":
            now = resident.time.monotonic()
            trace["requests"].append((message[2], peer.baudrate, now, now - purged_at[0]))
        return write(message)

    def diagnostic(event, fields):
        trace["terminals"].append((event, dict(fields), resident.time.monotonic()))

    monkeypatch.setattr(peer, "loader", scripted_loader)
    monkeypatch.setattr(peer, "reset_input_buffer", record_purge)
    monkeypatch.setattr(peer, "write", record_write)
    monkeypatch.setattr(entry, "_host_format", record_format)
    ecu.transport.diagnostic_fn = diagnostic
    return ecu, peer, entry, trace


def _assert_entry_not_replayed(peer):
    assert [args for mode, command, args in peer.requests if mode == "ds2" and command == 0x90] == [
        bytes.fromhex("FC 00 00 00"), peer.image[0x3F60:0x3F64]]
    uploads = [args for mode, command, args in peer.requests if mode == "ds2" and command == 7]
    assert len(uploads) == 1
    assert uploads[0][:5] == b"\x00" + peer.profile["ram"].to_bytes(3, "big") + b"\x18"
    assert peer.requests.count(("ds2", 0x53, b"\xFC")) == 1
    assert not any(mode == "resident" and command in (0x71, 0x78, 0x79)
                   for mode, command, _ in peer.requests)


def test_startup_wait_changes_ms43_only(workflow, monkeypatch):
    ecu, peer, entry, trace = _entry_probe(workflow, monkeypatch)
    entry.enter()
    first = trace["requests"][0]
    assert first[:2] == (2, 9600)
    assert first[2] - trace["formats"][0][2] == pytest.approx(.25 if ecu.family == "MS43" else .1)
    assert peer.initial_probes == 1 and entry._entry_protocol == "resident"
    _assert_entry_not_replayed(peer)


@pytest.mark.parametrize("workflow", ["MS43"], indirect=True)
def test_first_exact_b4_retries_only_identity_after_settle(workflow, monkeypatch):
    ecu, peer, entry, trace = _entry_probe(workflow, monkeypatch, [response(stock=False, status=0xB4)])
    logs = []
    entry.enter(log_fn=logs.append)
    initial = [item for item in trace["requests"] if item[:2] == (2, 9600)]
    failure_time = next(at for event, fields, at in trace["terminals"]
                        if event == "request_failed" and fields.get("status") == 0xB4)
    assert len(initial) == 2
    assert initial[0][2] - trace["formats"][0][2] == pytest.approx(.25)
    assert [item[3] for item in initial] == pytest.approx([0, 0])
    assert initial[1][2] - failure_time == pytest.approx(.1)
    assert len([line for line in logs if "B4" in line]) == 1
    assert entry._entry_protocol == "resident"
    assert [command for mode, command, _ in peer.requests if mode == "resident"] == [2, 2, 1, 2]
    _assert_entry_not_replayed(peer)


@pytest.mark.parametrize("workflow", ["MS43"], indirect=True)
@pytest.mark.parametrize("second", ["B4", "timeout", "bad_xor", "wrong_identity"])
def test_b4_retry_second_fault_is_terminal(workflow, monkeypatch, second):
    bad = response(stock=False, status=0xB4)
    second_reply = {
        "B4": bad,
        "timeout": b"",
        "bad_xor": bad[:-1] + bytes((bad[-1] ^ 1,)),
        "wrong_identity": response(b"WRONG-ID0000", stock=False),
    }[second]
    _, peer, entry, _ = _entry_probe(workflow, monkeypatch, [bad, second_reply])
    with pytest.raises(DS2Error):
        entry.enter()
    assert peer.initial_probes == 2 and entry._entry_protocol is None
    assert [command for mode, command, _ in peer.requests if mode == "resident"] == [2, 2]
    _assert_entry_not_replayed(peer)


@pytest.mark.parametrize("workflow", ["MS43"], indirect=True)
@pytest.mark.parametrize("fault", ["oversized_B4", "bad_xor", "wrong_address", "truncated", "other_status"])
def test_initial_b4_requires_exact_validated_negative_frame(workflow, monkeypatch, fault):
    bad = response(stock=False, status=0xB4)
    wrong_address = bytes((3, 2, 0xB4))
    reply = {
        "oversized_B4": response(b"\x00", stock=False, status=0xB4),
        "bad_xor": bad[:-1] + bytes((bad[-1] ^ 1,)),
        "wrong_address": wrong_address + bytes((_xor(wrong_address),)),
        "truncated": bad[:-1],
        "other_status": response(stock=False, status=0xB5),
    }[fault]
    _, peer, entry, _ = _entry_probe(workflow, monkeypatch, [reply])
    with pytest.raises(DS2Error):
        entry.enter()
    assert peer.initial_probes == 1 and entry._entry_protocol is None
    assert [command for mode, command, _ in peer.requests if mode == "resident"] == [2]
    _assert_entry_not_replayed(peer)


@pytest.mark.parametrize("workflow", ["MS42"], indirect=True)
def test_ms42_initial_b4_remains_terminal(workflow, monkeypatch):
    _, peer, entry, _ = _entry_probe(workflow, monkeypatch, [response(stock=False, status=0xB4)])
    with pytest.raises(ResidentRejected):
        entry.enter()
    assert peer.initial_probes == 1
    _assert_entry_not_replayed(peer)


@pytest.mark.parametrize("workflow", ["MS43"], indirect=True)
def test_b4_after_an_initial_timeout_does_not_gain_another_probe(workflow, monkeypatch):
    _, peer, entry, _ = _entry_probe(workflow, monkeypatch, [b"", response(stock=False, status=0xB4)])
    with pytest.raises(ResidentRejected):
        entry.enter()
    assert peer.initial_probes == 2 and entry._entry_protocol is None
    _assert_entry_not_replayed(peer)


@pytest.mark.parametrize("workflow", ["MS43"], indirect=True)
def test_cancellation_after_b4_prevents_retry_transmission(workflow, monkeypatch):
    ecu, peer, entry, trace = _entry_probe(workflow, monkeypatch, [response(stock=False, status=0xB4)])

    def check():
        if any(fields.get("status") == 0xB4 for _, fields, _ in trace["terminals"]):
            raise RuntimeError("cancelled before identity retry")

    ecu.operation_check = check
    with pytest.raises(RuntimeError, match="cancelled before identity retry"):
        entry.enter()
    assert peer.initial_probes == 1 and entry._entry_protocol is None
    _assert_entry_not_replayed(peer)
