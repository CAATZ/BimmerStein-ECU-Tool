"""Exercise the real lower-bank writer against independent in-memory banks."""
from types import SimpleNamespace

import pytest

import identity
import softbsl_service as service
from engines.softbsl import softbsl_host as host
from softbsl_install import compose_persistent_target
from tests.conftest import ref


@pytest.fixture(scope="module")
def images():
    top = compose_persistent_target(ref("MS41.2"), marker="T")[0]
    bottom = compose_persistent_target(top, marker="B")[0]
    return bytes(top), bytes(bottom)


class BankAgent(host.SoftBSL):
    staged_entry = True

    def __init__(self, images):
        self.top, target = images
        self.lower = bytearray(target)
        self.upper = True
        self.erases = []
        self.fail = False
        self.armed = self.restarted = False
        self.log = lambda *_: None
        self.link = SimpleNamespace(is_open=True, read_mem=self.read_mem)
        self.link.close = lambda: setattr(self.link, "is_open", False)
        self.resets = 0

    def read_mem(self, addr, size):
        assert self.restarted and (addr, size) == (0x1FFC, 4)
        return self.crc_read(addr, size)

    def switch(self, message):
        assert "LOWER" in message and self.upper
        self.upper = False

    def crc_read(self, addr, size):
        start = addr ^ 0x4000
        return bytes((self.top if self.upper else self.lower)[start:start + size])

    def switched(self):
        return chr(self.crc_read(0x1FFE, 1)[0])

    def arm_bootloader(self):
        assert not self.upper
        self.armed = True

    def erase(self, addr):
        assert not self.upper and (addr != 0 or self.armed)
        self.erases.append(addr)
        ends = {0: 0x2000, 0x2000: 0x4000, 0x4000: 0x8000, 0x8000: 0x10000,
                0x10000: 0x20000, 0x20000: 0x30000, 0x30000: 0x40000}
        for cpu in range(addr, ends[addr], 1024):
            start = cpu ^ 0x4000
            self.lower[start:start + 1024] = b"\xff" * 1024
        return 1

    def program_chunk(self, addr, data):
        assert not self.upper and (addr >= 0x2000 or self.armed)
        if self.fail:
            raise host.SoftBSLError("link lost")
        start = addr ^ 0x4000
        assert self.lower[start:start + len(data)] == b"\xff" * len(data)
        self.lower[start:start + len(data)] = data
        return 1

    def reset(self):
        assert self.upper == (not self.erases)
        self.resets += 1
        self.restarted = True

    def finalize_marker0(self, already_sent):
        if not already_sent:
            self.reset()
        return self.restarted


@pytest.fixture
def agent(monkeypatch, images):
    agent = BankAgent(images)
    monkeypatch.setattr(service, "_open_session", lambda *a, **k: (agent.link, agent))
    return agent


def recover(agent, target, prompt=None, progress=None, **options):
    return service.run_bottom_recovery(
        "offline", target, prompt or agent.switch, agent.log, chip_family="amd",
        progress_cb=progress, **options)


@pytest.mark.parametrize("fault", ["calibration", "program", "boot", "marker", "empty"])
def test_restore_with_lower_geometry_and_verify(agent, images, fault):
    target = images[1]
    if fault == "empty":
        agent.lower[:] = b"\xff" * len(target)
    else:
        agent.lower[{"boot": 0x4001, "marker": 0x5FFC, "calibration": 0x14000,
                     "program": 0x30000}[fault]] ^= 1
    phases = []
    assert recover(agent, target, progress=lambda _, __, label: phases.append(label))
    assert set(phases) == {"erase", "program", "verify"}
    assert agent.armed == (fault in ("boot", "marker", "empty"))
    assert set(agent.erases) == {0x2000, 0x4000, 0x8000, 0x10000, 0x20000, 0x30000} | (
        {0} if agent.armed else set())
    assert agent.restarted and not agent.link.is_open
    for f in range(0, len(target), 1024):
        if not host._in_hole(f ^ 0x4000):
            assert agent.lower[f:f + 1024] == target[f:f + 1024]


@pytest.mark.parametrize("problem", ["wrong_start", "forgot", "unstable", "wrong_target", "cancel", "cancel_lower"])
def test_aborts_without_erase_and_finalizes_only_reconfirmed_top(agent, images, problem):
    if problem == "wrong_start":
        agent.upper = False
    if problem == "unstable":
        agent.switched = lambda: "T"

    def prompt(message):
        if problem == "cancel":
            raise PermissionError("cancelled")
        if problem != "forgot":
            agent.switch(message)
        if problem == "cancel_lower":
            raise PermissionError("cancelled on LOWER")

    with pytest.raises((service.CrossBankSafetyError, PermissionError)):
        recover(agent, images[0 if problem == "wrong_target" else 1], prompt)
    assert not agent.erases and not agent.armed
    assert agent.restarted == (problem in ("forgot", "cancel"))


def test_top_cleanup_failure_is_reported(agent, images):
    agent.finalize_marker0 = lambda already_sent: False
    with pytest.raises(service.SoftBSLRecoveryStateError, match="still be in flash mode"):
        recover(agent, images[1], prompt=lambda _: None)
    assert not agent.link.is_open and not agent.erases


@pytest.mark.parametrize("back_on_top", [False, True])
def test_interruption_after_sa1_erase_binds_retry_to_lower(agent, images, back_on_top):
    agent.lower[:] = b"\xff" * len(agent.lower)
    agent.fail = True
    with pytest.raises(service.SoftBSLWriteRecoveryRequired) as caught:
        recover(agent, images[1])
    session = caught.value.recovery
    assert session.is_open and session.retry_supported and session.expected_bank == "B"
    assert not agent.restarted and session.target == images[1]
    agent.upper = back_on_top
    agent.fail = False
    if back_on_top:
        before = list(agent.erases)
        with pytest.raises(service.SoftBSLWriteRecoveryRequired):
            service.resume_write_recovery(session)
        assert agent.erases == before and not agent.restarted
        assert session.retry_supported
        agent.upper = False
    assert service.resume_write_recovery(session)
    assert not session.is_open and agent.restarted


@pytest.mark.parametrize("when", [
    "after_erase", "erase_retry", "program", "program_retry", "verify", "verify_preserved",
    "before_reset", "changed_preserved_boot",
])
def test_unexpected_switch_or_corruption_never_replays_or_resets(agent, images, when):
    if when not in ("verify_preserved", "changed_preserved_boot"):
        agent.lower[:] = b"\xff" * len(agent.lower)

    def erase(addr):
        result = BankAgent.erase(agent, addr)
        if when in ("after_erase", "erase_retry"):
            agent.upper = True
        return 2 if when == "erase_retry" else result

    def program(addr, data):
        result = BankAgent.program_chunk(agent, addr, data)
        if when == "program_retry":
            agent.upper = True
            return 4
        return result

    def progress(done, total, phase):
        if phase == "program" and when == "program":
            agent.upper = True
        if phase == "verify":
            if when in ("verify", "verify_preserved") or (when == "before_reset" and done == total):
                agent.upper = True
            if when == "changed_preserved_boot" and done == 0:
                agent.lower[0x4001] ^= 1

    agent.erase, agent.program_chunk = erase, program
    with pytest.raises(service.SoftBSLWriteRecoveryRequired) as caught:
        recover(agent, images[1], progress=progress)
    session = caught.value.recovery
    # BankAgent asserts on any attempt to erase, program or reset TOP.
    assert isinstance(session.error, host.SoftBSLError)
    assert not agent.restarted and session.retry_supported
    assert len(agent.erases) == len(set(agent.erases))
    if when in ("after_erase", "erase_retry"):
        assert len(agent.erases) == 1


def test_switch_after_boot_inspection_preserves_unused_retry(agent, images):
    agent.lower[:] = b"\xff" * len(agent.lower)
    agent.fail = True
    with pytest.raises(service.SoftBSLWriteRecoveryRequired) as caught:
        recover(agent, images[1])
    session = caught.value.recovery
    before = agent.erases.copy()
    agent.fail = False
    agent.arm_bootloader = lambda: setattr(agent, "upper", True)
    with pytest.raises(service.SoftBSLWriteRecoveryRequired):
        service.resume_write_recovery(session)
    assert agent.erases == before and session.retry_supported and not agent.restarted


def test_retry_that_reaches_erase_cannot_attempt_another_write(agent, images):
    agent.fail = True
    with pytest.raises(service.SoftBSLWriteRecoveryRequired) as caught:
        recover(agent, images[1])
    session = caught.value.recovery
    with pytest.raises(service.SoftBSLWriteRecoveryRequired):
        service.resume_write_recovery(session)
    assert session.is_open and not session.retry_supported
    before = list(agent.erases)
    with pytest.raises(service.SoftBSLWriteRecoveryRequired):
        service.resume_write_recovery(session)
    assert agent.erases == before and not agent.restarted


@pytest.mark.parametrize("persistent", [False, True])
def test_first_marker_failure_only_resets_reconfirmed_top(agent, images, persistent):
    reads = 0

    def read(addr, size):
        nonlocal reads
        if (addr, size) == (0x1FFC, 4):
            reads += 1
            if persistent or reads == 1:
                raise host.SoftBSLError("bad first marker read")
        return BankAgent.crc_read(agent, addr, size)

    agent.crc_read = read
    error = service.CrossBankSafetyError if persistent else host.SoftBSLError
    with pytest.raises(error, match="still be in flash mode" if persistent else "bad first marker"):
        recover(agent, images[1], prompt=lambda _: pytest.fail("premature switch"))
    assert reads == 2 and agent.resets == int(not persistent)
    assert not agent.erases and not agent.link.is_open


@pytest.mark.parametrize("offset", [identity.SERIAL_OFF, identity.AIF_END - 1])
def test_live_top_identity_mismatch_stops_before_switch(agent, images, offset):
    previous = bytearray(images[0])
    previous[offset] ^= 1
    with pytest.raises(service.CrossBankSafetyError, match="identity changed"):
        recover(agent, images[1], prompt=lambda _: pytest.fail("stale switch"),
                expected_top_identity=bytes(previous))
    assert not agent.erases and agent.resets == 1 and not agent.link.is_open


def test_original_top_identity_uses_only_the_grafted_ranges(agent, images):
    source = bytearray(0x6100)
    for lo, hi in identity.IDENTITY_GRAFT_RANGES:
        source[lo:hi] = images[0][lo:hi]
    assert recover(agent, images[1], expected_top_identity=bytes(source))
    assert agent.resets == 1


def interrupted_write(agent, target):
    agent.fail = True
    with pytest.raises(service.SoftBSLWriteRecoveryRequired) as caught:
        recover(agent, target)
    agent.fail = False
    return caught.value.recovery


@pytest.mark.parametrize("retry", [False, True])
@pytest.mark.parametrize("fault", ["reset_echo", "booted_top", "invalid", "unreadable"])
def test_unconfirmed_reboot_never_offers_live_retry(agent, images, retry, fault):
    session = interrupted_write(agent, images[1]) if retry else None

    def timeout(*_):
        raise TimeoutError()

    def reset():
        BankAgent.reset(agent)
        if fault == "reset_echo":
            raise host.SoftBSLError("reset echo lost")
        if fault == "booted_top":
            agent.upper = True
        if fault == "invalid":
            agent.lower[0x5FFF] ^= 1
        if fault == "unreadable":
            agent.link.read_mem = timeout

    agent.reset = reset
    with pytest.raises(service.SoftBSLRecoveryStateError, match="Golden TOP"):
        if retry:
            service.resume_write_recovery(session)
        else:
            recover(agent, images[1])
    assert agent.resets == 1 and not agent.link.is_open
    assert session is None or not session.retry_supported


@pytest.mark.parametrize("retry", [False, True])
def test_last_verify_log_switch_stops_before_reset(agent, images, retry):
    session = interrupted_write(agent, images[1]) if retry else None

    def log(message):
        if message.startswith("verify OK"):
            agent.upper = True

    agent.log = log
    with pytest.raises(service.SoftBSLWriteRecoveryRequired, match="marker changed"):
        if retry:
            service.resume_write_recovery(session, log=log)
        else:
            recover(agent, images[1])
    assert agent.upper and not agent.resets and agent.link.is_open


@pytest.mark.parametrize("fault", ["switch", "crc"])
def test_pre_erase_rejection_after_progress_never_spends_retry(agent, images, fault):
    session = interrupted_write(agent, images[1])
    before = agent.erases.copy()
    read = agent.crc_read

    def lost(*_):
        raise host.SoftBSLError("marker CRC")

    def progress(done, total, phase):
        if phase == "erase":
            if fault == "switch":
                agent.upper = True
            else:
                agent.crc_read = lost

    with pytest.raises(service.SoftBSLWriteRecoveryRequired):
        service.resume_write_recovery(session, progress_cb=progress)
    assert agent.erases == before and session.retry_supported and not agent.resets
    agent.upper = False
    agent.crc_read = read
    assert service.resume_write_recovery(session)


@pytest.mark.parametrize("callback_fails", [False, True])
def test_initial_switch_after_progress_reports_no_erase(agent, images, callback_fails):
    def progress(done, total, phase):
        if phase == "erase":
            agent.upper = True
            if callback_fails:
                raise RuntimeError("progress interrupted")

    message = "progress interrupted" if callback_fails else "No erase"
    with pytest.raises(service.CrossBankSafetyError, match=message) as caught:
        recover(agent, images[1], progress=progress)
    assert not caught.value.destructive_started
    assert not agent.erases and agent.resets == 1 and not agent.link.is_open
