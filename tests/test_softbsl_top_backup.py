"""Drive the shared Golden TOP writer through a simulated 29F400 switch."""
from types import SimpleNamespace

import pytest

import identity
import softbsl_service as service
from engines.softbsl import softbsl_host as host


def image(marker):
    # Synthetic AMD image with compatible program/cal IDs and data in every sector.
    data = bytearray(b"\x33" * host.IMAGE_SIZE)
    data[0x8000:0xC000] = b"\xff" * 0x4000
    data[0x423C:0x4244] = bytes.fromhex("e00e0d5ff04ec084")
    data[0x6025:0x602C] = b"1406464"
    data[0x1400E:0x14016] = b"12000000"
    for addr in (0x6007, 0x6013, 0x601F, 0x1400C):
        data[addr:addr + 4] = b"0912"
    data[0x5FFC:0x6000] = bytes((0xA5, 0x5A, ord(marker), ord(marker) ^ 0xFF))
    return bytes(data)


TOP, BOTTOM = image("T"), image("B")
ORDER = [0x10000, 0x20000, 0x30000, 0]  # fused SA7 last


class BankAgent(host.SoftBSL):
    staged_entry = True

    def __init__(self):
        self.top = bytearray(b"\xff" * len(TOP))
        self.bottom = bytearray(BOTTOM)
        self.upper = self.armed = False
        self.erases = []
        self.resets = self.ds2_reads = 0
        self.log = lambda *_: None
        self.link = SimpleNamespace(is_open=True, read_mem=self.read_mem)
        self.link.close = lambda: setattr(self.link, "is_open", False)

    def switch(self, message):
        assert ("LOWER" if self.upper else "UPPER") in message
        self.upper = not self.upper

    def crc_read(self, addr, size):
        start = addr ^ 0x4000
        return bytes((self.top if self.upper else self.bottom)[start:start + size])

    def switched(self):
        return chr(self.crc_read(0x1FFE, 1)[0])

    def arm_bootloader(self):
        self.armed = True

    def erase(self, addr):
        if not self.upper or addr not in ORDER or (addr == 0 and not self.armed):
            pytest.fail("unsafe erase")
        self.erases.append(addr)
        self.top[addr:addr + 0x10000] = b"\xff" * 0x10000
        return 1

    def program_chunk(self, addr, data):
        if not self.upper or (addr < 0x2000 and not self.armed):
            pytest.fail("unsafe program")
        start = addr ^ 0x4000
        self.top[start:start + len(data)] = data
        return 1

    def reset(self):
        if self.upper or service.marker(self.bottom) != "B":
            pytest.fail("unsafe reset")
        self.resets += 1

    def finalize_marker0(self, already_sent=False):
        if not already_sent:
            self.reset()
        return self.resets == 1

    def read_mem(self, addr, size):
        assert self.resets == 1 and (addr, size) == (0x1FFC, 4)
        self.ds2_reads += 1
        return self.crc_read(addr, size)


@pytest.fixture
def agent(monkeypatch):
    sb = BankAgent()
    opened = False

    def enter(*args, **kwargs):
        nonlocal opened
        if opened:
            pytest.fail("unexpected second RAM-agent entry")
        opened = True
        return sb.link, sb

    monkeypatch.setattr(service, "_open_session", enter)
    yield sb
    assert sb.bottom == BOTTOM


def backup(agent, prompt=None, **options):
    return service.run_cross_bank("offline", TOP, prompt or agent.switch, agent.log,
                                  chip_family="amd", **options)


def test_entry_failure_cannot_be_reported_as_verified(monkeypatch, agent):
    def fail(*args, **kwargs):
        raise service.SoftBSLRecoveryStateError("entry failed")

    monkeypatch.setattr(service, "_open_session", fail)
    with pytest.raises(service.SoftBSLRecoveryStateError) as exc:
        backup(agent)
    assert not exc.value.destructive_started and not getattr(exc.value, "top_verified", False)


@pytest.mark.parametrize("fault", ["ok", "cancel_upper", "cancel_lower", "forgot", "moved", "wrong_ds2"])
def test_connected_top_source_checks_return_to_lower(agent, fault):
    agent.top[:] = TOP
    prompts = []
    if fault == "wrong_ds2":
        agent.link.read_mem = lambda *_: TOP[0x5FFC:0x6000]

    def prompt(message):
        prompts.append(message)
        if "UPPER" in message:
            agent.switch(message)
            return fault != "cancel_upper"
        assert "LOWER" in message
        if fault == "cancel_lower":
            raise PermissionError("stopped")
        agent.upper = fault == "forgot"

    def progress(done, total):
        if fault == "moved" and done == total:
            agent.upper = False

    def read():
        return service.read_cross_bank_image("offline", prompt, agent.log, progress_cb=progress)

    if fault == "ok":
        assert read() == TOP
    elif fault == "moved":
        with pytest.raises(service.CrossBankSafetyError):
            read()
    else:
        with pytest.raises(service.SoftBSLRecoveryStateError, match="LOWER") as exc:
            read()
        assert exc.value.read_data == (None if fault == "cancel_upper" else TOP)
    assert len(prompts) == (1 if fault == "cancel_upper" else 2)
    assert agent.resets == int(fault in ("ok", "moved", "wrong_ds2"))
    assert not agent.link.is_open and not agent.erases


@pytest.mark.parametrize("previous", [b"\xff" * 4, TOP[0x5FFC:0x6000], b"bad!"])
def test_verified_top_returns_to_original_bottom(agent, previous):
    agent.top[0x5FFC:0x6000] = previous
    assert backup(agent, expected_bottom_identity=BOTTOM)
    assert agent.erases == ORDER and agent.top == TOP
    assert not agent.upper and not agent.link.is_open
    assert agent.resets == agent.ds2_reads == 1


@pytest.mark.parametrize("fault", ["top", "unmarked", "identity", "forgot", "unstable",
                                   "refused", "callback", "progress", "log"])
def test_pre_erase_bank_checks(agent, fault):
    expected = bytearray(BOTTOM)
    if fault == "top":
        agent.upper = True
        agent.top[:] = TOP
    if fault == "unmarked":
        agent.bottom[0x5FFF] ^= 1
    if fault == "identity":
        expected[identity.AIF_END - 1] ^= 1

    def prompt(message):
        if fault in ("top", "unmarked", "identity"):
            pytest.fail("asked to switch without proving the source")
        if fault != "forgot":
            agent.switch(message)
        if fault == "refused":
            return False  # even a visible change cannot override cancellation
        if fault == "unstable":
            agent.switched = lambda: "T"  # inconsistent with the blank flash

    def progress(done, total, phase):
        if phase == "erase":
            if fault == "callback":
                raise RuntimeError("journal unavailable")
            if fault == "progress":
                agent.upper = False
            if fault == "log":
                agent.log = lambda *_: setattr(agent, "upper", False)

    try:
        with pytest.raises(service.CrossBankSafetyError) as exc:
            backup(agent, prompt, expected_bottom_identity=bytes(expected), progress_cb=progress)
        assert not exc.value.destructive_started
        assert not agent.erases and not agent.link.is_open
        assert agent.resets == int(fault in ("identity", "forgot", "progress", "log"))
    finally:
        if fault == "unmarked":
            agent.bottom[0x5FFF] ^= 1


def test_declined_switch_with_unconfirmed_cleanup(agent):
    agent.finalize_marker0 = lambda already_sent: False
    with pytest.raises(service.SoftBSLRecoveryStateError) as exc:
        backup(agent, prompt=lambda _: False)
    assert not exc.value.destructive_started
    assert not agent.erases and not agent.link.is_open


@pytest.mark.parametrize("when", ["erase_retry", "program_retry", "program", "marker",
                                  "verify", "verify_log"])
def test_guard_again_after_callbacks_retries_and_marker_program(agent, when):
    def erase(addr):
        result = BankAgent.erase(agent, addr)
        if when == "erase_retry":
            agent.upper = False
            return 2
        return result

    def program(addr, data):
        result = BankAgent.program_chunk(agent, addr, data)
        if when == "program_retry":
            agent.upper = False
            return 4
        if when == "marker" and addr <= 0x1FFC < addr + len(data):
            agent.upper = False
        return result

    def progress(done, total, phase):
        if when == phase:
            agent.upper = False
        if when == "verify_log" and phase == "verify" and done == total:
            agent.log = lambda *_: setattr(agent, "upper", False)

    agent.erase, agent.program_chunk = erase, program
    with pytest.raises(service.SoftBSLWriteRecoveryRequired) as exc:
        backup(agent, progress_cb=progress)
    assert exc.value.recovery.retry_supported and not agent.resets
    assert not agent.upper and agent.erases


def interrupted(agent):
    def fail(addr, data):
        if agent.erases[-1] == 0:
            raise host.SoftBSLError("interrupted after SA7 erase")
        return BankAgent.program_chunk(agent, addr, data)

    agent.program_chunk = fail
    with pytest.raises(service.SoftBSLWriteRecoveryRequired) as exc:
        backup(agent)
    del agent.program_chunk
    recovery = exc.value.recovery
    assert recovery.operation == "cross_bank" and recovery.expected_bank == "T"
    assert recovery.agent is agent and recovery.target == TOP and recovery.retry_supported
    assert agent.erases == ORDER and not agent.resets and service.marker(agent.top) is None
    return recovery


@pytest.mark.parametrize("fault", ["lower", "callback"])
def test_replay_requires_upper_and_uses_current_prompt(agent, fault):
    recovery = interrupted(agent)
    recovery.prompt = lambda *_: pytest.fail("used stale prompt")
    agent.upper = fault != "lower"

    def progress(done, total, phase):
        if phase == "erase" and fault == "callback":
            raise RuntimeError("journal unavailable")

    with pytest.raises(service.SoftBSLWriteRecoveryRequired):
        service.resume_write_recovery(recovery, progress_cb=progress)
    assert recovery.retry_supported and agent.erases == ORDER and not agent.resets
    agent.upper = True
    assert service.resume_write_recovery(recovery, prompt=agent.switch)
    assert agent.erases == ORDER * 2 and agent.top == TOP
    assert agent.resets == agent.ds2_reads == 1 and not recovery.is_open


def test_readback_mismatch_retains_agent_without_automatic_rewrite(agent):
    def corrupt(done, total, phase):
        if phase == "verify" and done == 0:
            agent.top[0x30001] ^= 1

    with pytest.raises(service.SoftBSLWriteRecoveryRequired) as exc:
        backup(agent, progress_cb=corrupt)
    assert exc.value.recovery.retry_supported and agent.upper
    assert agent.erases == ORDER and not agent.resets and agent.top != TOP


def test_lost_first_erase_reply_retains_only_one_destructive_retry(agent):
    def lost_reply(addr):
        BankAgent.erase(agent, addr)
        raise host.SoftBSLError("erase response lost")

    agent.erase = lost_reply
    with pytest.raises(service.SoftBSLWriteRecoveryRequired) as exc:
        backup(agent)
    recovery = exc.value.recovery
    assert recovery.retry_supported and agent.erases == ORDER[:1]
    for _ in range(2):
        with pytest.raises(service.SoftBSLWriteRecoveryRequired):
            service.resume_write_recovery(recovery)
        assert not recovery.retry_supported and recovery.is_open
        assert agent.erases == ORDER[:1] * 2 and not agent.resets


@pytest.mark.parametrize("fault", ["forgot", "cancel", "reset_progress", "lost_reset",
                                   "wrong_ds2", "unreadable_ds2"])
def test_verified_top_return_failures_close_without_replay(agent, fault):
    recovery = interrupted(agent) if fault in ("cancel", "wrong_ds2") else None

    def prompt(message):
        if agent.upper:
            if fault == "forgot":
                return
            if fault == "cancel":
                raise PermissionError("cancelled")
        agent.switch(message)

    def progress(done, total, phase):
        if phase == "reset" and fault == "reset_progress":
            agent.upper = True

    def reset():
        BankAgent.reset(agent)
        if fault == "lost_reset":
            raise host.SoftBSLError("no echo")
        if fault == "wrong_ds2":
            agent.upper = True
        if fault == "unreadable_ds2":
            agent.link.read_mem = lambda *_: b""

    agent.reset = reset
    with pytest.raises(service.TopBackupRestartError) as exc:
        if recovery:
            service.resume_write_recovery(recovery, prompt=prompt, progress_cb=progress)
        else:
            backup(agent, prompt, progress_cb=progress)
    assert exc.value.top_verified and exc.value.destructive_started
    assert agent.top == TOP and not agent.link.is_open
    assert agent.resets == int(fault in ("lost_reset", "wrong_ds2", "unreadable_ds2"))
    assert recovery is None or not recovery.retry_supported
