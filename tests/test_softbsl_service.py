import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import softbsl_service
import ds2 as app_ds2
import ecu_info
import pytest
from engines.softbsl import softbsl_host

BLANK = b"\xFF" * 262144


def test_top_boot_sector_compares_all_mapped_bytes_not_just_boot_patches():
    image = bytearray(BLANK)
    for offset in (0, 0x3FFF, 0x4000, 0x5FFF, 0x6050, 0x7FFF, 0xC000, 0xFFFF):
        image[offset] = 0
        assert not softbsl_service.top_boot_sector_matches(image, BLANK)
        image[offset] = 0xFF
    for offset in (0x8000, 0xBFFF, 0x10000, 0x20000):
        image[offset] = 0
    assert softbsl_service.top_boot_sector_matches(image, BLANK)
    assert not softbsl_service.top_boot_sector_matches(image, None)
    assert not softbsl_service.top_boot_sector_matches(image, BLANK[:0xFFFF])


def _valid_image():
    image = bytearray(BLANK)
    image[0x6025:0x602C] = b"1406464"
    image[0x1400E:0x14016] = b"12000000"
    for address in (0x6007, 0x6013, 0x601F, 0x1400C):
        image[address:address + 4] = b"0912"
    return bytes(image)


VALID_IMAGE = _valid_image()


def _image_with_driver(signature):
    image = bytearray(VALID_IMAGE)
    image[ecu_info.DRV_SIG_FILE_OFFSET:
          ecu_info.DRV_SIG_FILE_OFFSET + ecu_info.DRV_SIG_LEN] = signature
    return bytes(image)


AMD_IMAGE = _image_with_driver(bytes.fromhex("e00e0d58f04ec084"))
INTEL_IMAGE = _image_with_driver(bytes.fromhex("e6f45000b84c6fe0"))


def test_service_uses_the_app_ds2_transport():
    assert softbsl_service._sbds2 is app_ds2


def test_open_session_forwards_qualified_injected_serial_factory(monkeypatch):
    serial_factory = object()
    captured = {}

    class FakeDS2:
        native_fast_capable = True
        transport_name = "injected_usb"

        def open(self):
            pass

        def close(self):
            pass

    class FakeSoftBSL:
        def __init__(self, _ds2, log=None):
            pass

        def ensure_flash_mode(self, **_kwargs):
            pass

        def enter_staged(self, agent, tier, trigger):
            captured["entry"] = (agent, tier, trigger)

    def ds2_factory(_port, **kwargs):
        captured["ds2_kwargs"] = kwargs
        return FakeDS2()

    monkeypatch.setattr(
        softbsl_service, "_sbds2", type("M", (), {"DS2Interface": ds2_factory}))
    monkeypatch.setattr(
        softbsl_service, "_sb", type("M", (), {"SoftBSL": FakeSoftBSL}))

    ds2, _agent = softbsl_service._open_session(
        "usb:0403:6001",
        lambda *_args: None,
        require_d2xx=True,
        baud_tier="high",
        agent_payload=b"agent",
        serial_factory=serial_factory,
    )

    assert isinstance(ds2, FakeDS2)
    assert captured["ds2_kwargs"]["serial_factory"] is serial_factory
    assert captured["entry"] == (b"agent", "high", "5a")


def test_agent_log_downgrades_mechanics_but_preserves_actionable_messages():
    events = []
    log = softbsl_service._agent_log(
        lambda message, level="info": events.append((message, level))
    )

    log("streaming agent (1464 B) into SRAM 0xD800 ...")
    log("E740=0x00 -> DS2 0x2A door")
    log("marker 0 was not confirmed after reset; trying stock program VERIFY ...", "warn")

    assert events == [
        ("streaming agent (1464 B) into SRAM 0xD800 ...", "debug"),
        ("E740=0x00 -> DS2 0x2A door", "info"),
        ("marker 0 was not confirmed after reset; trying stock program VERIFY ...", "warn"),
    ]


@pytest.mark.parametrize(
    "image,connected_family,expected_image_family",
    ((AMD_IMAGE, "intel", "amd"), (INTEL_IMAGE, "amd", "intel")),
    ids=("amd-image-on-intel", "intel-image-on-amd"),
)
def test_cross_family_image_is_allowed_when_boot_is_preserved(
        image, connected_family, expected_image_family):
    assert softbsl_service.validate_flash_image_family(
        image, connected_family, write_bootloader=False
    ) == expected_image_family


def test_known_image_requires_a_known_live_family_even_when_boot_is_preserved():
    with pytest.raises(
            softbsl_service.FlashFamilyMismatchError,
            match="connected ECU flash family could not be identified"):
        softbsl_service.validate_flash_image_family(
            INTEL_IMAGE, None, write_bootloader=False)


def test_hybrid_image_is_blocked_before_agent_entry(monkeypatch):
    image = bytearray(BLANK)
    for address in (0x6007, 0x6013, 0x601F):
        image[address:address + 4] = b"0641"
    for address in (0x1400C, 0x14016, 0x14026, 0x14036):
        image[address:address + 4] = b"0659"
    monkeypatch.setattr(
        softbsl_service, "_open_session",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("hybrid gate entered the RAM agent")))

    with pytest.raises(
            softbsl_service.FlashImageCompatibilityError,
            match="blocked before agent entry"):
        softbsl_service.run_flash(
            "COM1", image, "full", prompt=lambda _message: "",
            log=lambda *_args: None)


def test_amd_image_is_allowed_for_amd_when_boot_is_preserved():
    assert softbsl_service.validate_flash_image_family(
        AMD_IMAGE, "amd", write_bootloader=False) == "amd"


def test_cross_bank_amd_image_is_blocked_on_intel_before_agent_entry(monkeypatch):
    monkeypatch.setattr(
        softbsl_service, "_open_session",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("cross-bank gate entered the RAM agent")))

    try:
        softbsl_service.run_cross_bank(
            "COM1", AMD_IMAGE, prompt=lambda _message: "", log=lambda *_args: None,
            chip_family="intel")
        assert False, "AMD cross-bank image was accepted for an Intel ECU"
    except softbsl_service.FlashFamilyMismatchError:
        pass


def test_armed_boot_write_requires_known_matching_family():
    for image, connected_family in (
            (AMD_IMAGE, "intel"),
            (INTEL_IMAGE, "amd"),
            (INTEL_IMAGE, None)):
        try:
            softbsl_service.validate_flash_image_family(
                image, connected_family, write_bootloader=True)
            assert False, "mismatched or unknown armed boot write was accepted"
        except softbsl_service.FlashFamilyMismatchError:
            pass

    assert softbsl_service.validate_flash_image_family(
        INTEL_IMAGE, "intel", write_bootloader=True) == "intel"


def test_missing_d2xx_skips_pyserial_fast_tiers():
    attempts = []
    logs = []

    def attempt(tier):
        attempts.append(tier)
        if tier != "low":
            raise softbsl_service.D2XXRequiredError("COM1 opened through pyserial")
        return "low-ok"

    result = softbsl_service._with_baud_fallback(attempt, "high", logs.append, "read")
    assert result == "low-ok"
    assert attempts == ["high", "low"]
    assert any("skipping unsupported pyserial fast tiers" in line.lower() for line in logs)


def test_recovery_agent_commits_marker_zero():
    agent = softbsl_host.RECOVERY_AGENT
    assert len(agent) == 12
    assert agent[:2] == bytes.fromhex("e108")


def test_top_flash_plan_reports_top_coarse_geometry():
    image = bytearray(BLANK)
    image[0x5FFC:0x6000] = bytes([0xA5, 0x5A, 0x54, 0x54 ^ 0xFF])
    logs = []
    softbsl_host.flash_dry_run(
        bytes(image), scope="full", write_bootloader=True,
        chip="29f400", log=logs.append)
    text = "\n".join(logs)
    assert "full 29F400 TOP half" in text
    assert "SA8 cal" in text
    assert "SA7 FUSED boot" in text
    assert "full bottom half" not in text


def test_crossbank_plan_flags_brick_class():
    txt = softbsl_service.crossbank_plan(BLANK)
    assert "BRICK-CLASS" in txt


def test_marker_detects_top_bottom_none():
    img = bytearray(BLANK)
    img[0x5FFC:0x6000] = bytes([0xA5, 0x5A, 0x54, 0x54 ^ 0xFF])   # 'T'
    assert softbsl_service.marker(bytes(img)) == "T"
    img[0x5FFC:0x6000] = bytes([0xA5, 0x5A, 0x42, 0x42 ^ 0xFF])   # 'B'
    assert softbsl_service.marker(bytes(img)) == "B"
    assert softbsl_service.marker(BLANK) is None


def test_top_full_write_requires_softbsl_for_live_or_target_bank():
    top = bytearray(BLANK)
    top[0x5FFC:0x6000] = bytes([0xA5, 0x5A, 0x54, 0x54 ^ 0xFF])
    assert softbsl_service.full_write_requires_softbsl("T", BLANK)
    assert softbsl_service.full_write_requires_softbsl("B", top)
    assert not softbsl_service.full_write_requires_softbsl("B", BLANK)


def test_run_flash_forwards_progress_do_verify_write_bootloader(monkeypatch):
    captured = {}

    class FakeSB:
        def __init__(self, *a, **k): pass
        def ensure_flash_mode(self, **kwargs): pass
        def enter_retry(self, agent, trigger="5a"): pass
        def crc_read(self, addr, length): return b"\x00" * length
        def finalize_marker0(self, already_sent=False): return True
        def flash_image(self, image, **kw):
            captured.update(kw)

    class FakeDS2:
        def open(self): pass
        def close(self): pass

    monkeypatch.setattr(softbsl_service, "_sbds2",
                        type("M", (), {"DS2Interface": lambda *a, **k: FakeDS2()}))
    monkeypatch.setattr(softbsl_service, "_sb", type("M", (), {
        "SoftBSL": FakeSB,
        "load_agent": lambda p: b"\x00",
        "_agent_default": lambda: "agent.hex",
        "agent_path_for_family": lambda fam: "agent.hex" if fam != "intel" else "agent_28f.hex",
    }))

    seen_progress = []
    softbsl_service.run_flash("COM1", INTEL_IMAGE, "tune", prompt=lambda m: "", log=lambda *a: None,
                              baud="low", progress_cb=lambda d, t, l="": seen_progress.append(1),
                              do_verify=False, write_bootloader=True, chip_family="intel")

    assert captured["do_verify"] is False
    assert captured["write_bootloader"] is True
    assert captured["progress_cb"] is not None


class _RecordingSB:
    """A fake SoftBSL that records the finalization + transfer calls the service makes."""
    def __init__(self, *a, **k):
        self.calls = []
        self.last_flash_image = None
        self.last_tune = None
    def ensure_flash_mode(self, **kwargs): self.calls.append(("ensure_flash_mode", kwargs))
    def enter_retry(self, agent, trigger="5a"): self.calls.append(("enter_retry", trigger))
    def set_baud(self, tier): self.calls.append(("set_baud", tier))
    def reset(self): self.calls.append("reset")
    def finalize_marker0(self, already_sent=False):
        self.calls.append(("finalize_marker0", already_sent))
        if not already_sent:
            self.reset()
        return True
    def flash_image(self, image, **kw):
        self.last_flash_image = bytes(image)
        self.calls.append(("flash_image", kw))
        if kw.get("do_verify", True):
            self.reset()                 # real flash_image finalizes after a clean verify
    def write_tune_partial(self, partial, *, do_verify=True, progress_cb=None):
        self.last_tune = bytes(partial)
        self.calls.append(("write_tune_partial", len(partial), do_verify))
        if progress_cb:
            progress_cb(len(partial), len(partial), "program")
    def read_range(self, lo, length, *, progress_cb=None, descramble=True, log_fn=None, **kw):
        self.calls.append(("read_range", lo, length, descramble))
        if progress_cb:
            progress_cb(length, length)
        return b"\x11" * length
    def crc_read(self, addr, length):
        self.calls.append(("crc_read", addr, length))
        return b"\xA5\x5A\x42\xBD"


def _install_fakes(
        monkeypatch, sb, close_rec=None,
        driver_signature=bytes.fromhex("e6f45000b84c6fe0")):
    class FakeDS2:
        uses_d2xx = True
        native_fast_capable = True
        transport_name = "d2xx"
        def __init__(self): self.is_open = False
        def open(self): self.is_open = True
        def read_mem(self, address, length):
            if address == ecu_info.BANK_MARKER_ADDR and length == ecu_info.BANK_MARKER_LEN:
                return sb.crc_read(address, length)
            assert address == ecu_info.DRV_SIG_ADDR
            assert length == ecu_info.DRV_SIG_LEN
            return driver_signature
        def close(self):
            if self.is_open and close_rec is not None:
                close_rec.append(True)
            self.is_open = False
    monkeypatch.setattr(softbsl_service, "_sbds2",
                        type("M", (), {"DS2Interface": lambda *a, **k: FakeDS2()}))
    monkeypatch.setattr(softbsl_service, "_sb", type("M", (), {
        "SoftBSL": lambda *a, **k: sb,
        "load_agent": lambda p: b"\x00",
        "_agent_default": lambda: "agent.hex",
        "agent_path_for_family": lambda fam: "agent.hex" if fam != "intel" else "agent_28f.hex",
        "IMAGE_SIZE": 0x40000,
        "PARAM1_FILE": (0x4000, 0x6000),
        "MARKER_OFF": 0x5FFC,
        "DESCR": 0x4000,
        "image_marker": softbsl_host.image_marker,
    }))


def test_write_identity_sector_is_strict_sa1_verified_scope(monkeypatch):
    sb = _RecordingSB()
    _install_fakes(monkeypatch, sb)
    sector = bytearray(b"\x33" * 0x2000)
    sector[0x023C:0x0244] = bytes.fromhex("e00e0d58f04ec084")
    sector[0x1FFC:0x2000] = bytes.fromhex("a55a42bd")

    softbsl_service.write_identity_sector(
        "COM1", bytes(sector), prompt=lambda _m: "", log=lambda *_a: None,
        baud="low", chip_family="amd")

    assert sb.last_flash_image[0x4000:0x6000] == bytes(sector)
    assert sb.last_flash_image[:0x4000] == b"\xFF" * 0x4000
    assert sb.last_flash_image[0x6000:] == b"\xFF" * (0x40000 - 0x6000)
    call = next(call for call in sb.calls if isinstance(call, tuple) and call[0] == "flash_image")
    assert call[1]["scope"] == "sa1"
    assert call[1]["write_bootloader"] is True
    assert call[1]["do_verify"] is True


def test_write_top_identity_sector_builds_a_t_marked_64k_sa7_scope(monkeypatch):
    sb = _RecordingSB()
    _install_fakes(monkeypatch, sb)
    sector = bytearray(b"\x33" * 0x10000)
    sector[ecu_info.DRV_SIG_FILE_OFFSET:
           ecu_info.DRV_SIG_FILE_OFFSET + ecu_info.DRV_SIG_LEN] = bytes.fromhex(
               "e00e0d58f04ec084")
    sector[0x5FFC:0x6000] = bytes.fromhex("a55a54ab")

    softbsl_service.write_identity_sector(
        "COM1", bytes(sector), prompt=lambda _m: "", log=lambda *_a: None,
        baud="low", chip_family="amd", half="T")

    assert sb.last_flash_image[:0x10000] == bytes(sector)
    assert sb.last_flash_image[0x10000:] == b"\xFF" * (0x40000 - 0x10000)
    call = next(call for call in sb.calls if isinstance(call, tuple) and call[0] == "flash_image")
    assert call[1]["scope"] == "sa1"
    assert call[1]["write_bootloader"] is True
    assert call[1]["do_verify"] is True


def test_write_top_identity_sector_rejects_non_amd_or_wrong_marker(monkeypatch):
    sb = _RecordingSB()
    _install_fakes(monkeypatch, sb)
    sector = bytearray(b"\x33" * 0x10000)
    sector[0x5FFC:0x6000] = bytes.fromhex("a55a54ab")

    for family in (None, "intel"):
        try:
            softbsl_service.write_identity_sector(
                "COM1", bytes(sector), prompt=lambda _m: "", log=lambda *_a: None,
                baud="low", chip_family=family, half="T")
            assert False, "expected TOP family rejection"
        except ValueError as error:
            assert "AMD/29F400" in str(error)

    sector[0x5FFC:0x6000] = bytes.fromhex("a55a42bd")
    try:
        softbsl_service.write_identity_sector(
            "COM1", bytes(sector), prompt=lambda _m: "", log=lambda *_a: None,
            baud="low", chip_family="amd", half="T")
        assert False, "expected marker mismatch"
    except ValueError as error:
        assert "bank marker" in str(error)


def test_read_image_tune_reads_the_raw_24k_partition_at_0x10000(monkeypatch):
    sb = _RecordingSB()
    _install_fakes(monkeypatch, sb)

    progress_seen = []
    logs = []
    data = softbsl_service.read_image("COM1", "tune", "low",
                                      lambda d, t: progress_seen.append((d, t)), log=logs.append)

    # 24 KB (not 64 KB), raw CPU 0x10000, descramble=False -- byte-identical to ds2.read_partial.
    assert len(data) == 24 * 1024
    assert ("read_range", 0x10000, 24 * 1024, False) in sb.calls
    assert progress_seen and progress_seen[-1] == (24 * 1024, 24 * 1024)


def test_read_identity_data_uses_file_order_window_and_recovers(monkeypatch):
    sb = _RecordingSB()
    _install_fakes(monkeypatch, sb)
    progress_seen = []

    data = softbsl_service.read_identity_data(
        "COM1", "high", lambda d, t: progress_seen.append((d, t)),
        log=lambda *_a: None, chip_family="amd")

    assert len(data) == 16 * 1024
    assert ("read_range", 0x4000, 16 * 1024, True) in sb.calls
    assert ("set_baud", "high") in sb.calls
    assert ("finalize_marker0", False) in sb.calls
    assert progress_seen[-1] == (16 * 1024, 16 * 1024)


def test_read_top_identity_data_caches_complete_64k_sa7(monkeypatch):
    sb = _RecordingSB()
    _install_fakes(monkeypatch, sb)

    data = softbsl_service.read_identity_data(
        "COM1", "high", None, log=lambda *_a: None,
        chip_family="amd", half="T")

    assert len(data) == 64 * 1024
    assert ("read_range", 0, 64 * 1024, True) in sb.calls


def test_read_identity_sector_uses_bottom_sa1_or_top_sa7_geometry(monkeypatch):
    sb = _RecordingSB()
    _install_fakes(monkeypatch, sb)

    bottom = softbsl_service.read_identity_sector(
        "COM1", "low", None, log=lambda *_a: None,
        chip_family="amd", half="B")
    top = softbsl_service.read_identity_sector(
        "COM1", "low", None, log=lambda *_a: None,
        chip_family="amd", half="T")

    assert len(bottom) == 8 * 1024
    assert len(top) == 64 * 1024
    assert ("read_range", 0x4000, 8 * 1024, True) in sb.calls
    assert ("read_range", 0, 64 * 1024, True) in sb.calls


def test_read_identity_data_falls_back_to_next_baud(monkeypatch):
    sb = _RecordingSB()
    _install_fakes(monkeypatch, sb)
    attempts = []

    def flaky_read(lo, length, **_kwargs):
        attempts.append((lo, length))
        if len(attempts) == 1:
            raise softbsl_service.SoftBSLError("CRC retries exhausted")
        return b"\x22" * length

    sb.read_range = flaky_read
    data = softbsl_service.read_identity_data(
        "COM1", "high", None, log=lambda *_a: None, chip_family="amd")

    assert data == b"\x22" * (16 * 1024)
    assert ("set_baud", "high") in sb.calls
    assert ("set_baud", "mid") in sb.calls
    assert len(attempts) == 2


def _read_bank_switch(sb, prompts, *, stuck=False):
    # The fake read_range returns 0x11 throughout, including the marker on UPPER.
    visible = b"\xA5\x5A\x42\xBD"
    sb.crc_read = lambda addr, length: visible
    sb.switched = lambda: chr(visible[2])

    def prompt(message):
        nonlocal visible
        prompts.append(message)
        if not stuck:
            visible = b"\x11" * 4 if "UPPER" in message else b"\xA5\x5A\x42\xBD"
    return prompt


def test_crossbank_base_read_confirms_a17_then_returns_to_lower(monkeypatch):
    sb = _RecordingSB()
    _install_fakes(monkeypatch, sb)
    prompts = []

    image = softbsl_service.read_cross_bank_image(
        "COM1", _read_bank_switch(sb, prompts), lambda *args: None,
        baud="low", progress_cb=None)

    assert len(image) == 0x40000
    assert len(prompts) == 2
    assert "UPPER" in prompts[0] and "LOWER" in prompts[1]
    assert ("read_range", 0, 0x40000, True) in sb.calls
    assert ("finalize_marker0", False) in sb.calls


def test_crossbank_base_read_same_guard_is_rejected_and_prompts_lower(monkeypatch):
    sb = _RecordingSB()
    _install_fakes(monkeypatch, sb)
    prompts = []

    try:
        softbsl_service.read_cross_bank_image(
            "COM1", _read_bank_switch(sb, prompts, stuck=True), lambda *args: None,
            baud="low", progress_cb=None)
        assert False, "unchanged A17 guard must reject the TOP base"
    except softbsl_service.CrossBankSafetyError as error:
        assert "could not be confirmed" in str(error)

    assert len(prompts) == 2
    assert "UPPER" in prompts[0] and "LOWER" in prompts[1]
    assert not any(call[0] == "read_range" for call in sb.calls if isinstance(call, tuple))
    assert ("finalize_marker0", False) in sb.calls


def test_read_image_full_reads_the_whole_image_in_file_order(monkeypatch):
    sb = _RecordingSB()
    _install_fakes(monkeypatch, sb)

    data = softbsl_service.read_image("COM1", "full", "high",
                                      lambda d, t: None, log=lambda *a: None)

    assert len(data) == 0x40000
    assert ("read_range", 0, 0x40000, True) in sb.calls        # descramble=True, file order


def test_ms412_payloads_use_all_softbsl_read_and_write_paths(monkeypatch):
    from tests.conftest import ref

    image = ref("MS41.2")
    tune = image[0x14000:0x1A000]
    sb = _RecordingSB()

    def read_range(lo, length, *, progress_cb=None, descramble=True, log_fn=None, **_kw):
        sb.calls.append(("read_range", lo, length, descramble))
        if progress_cb:
            progress_cb(length, length)
        return image if length == 0x40000 else tune

    sb.read_range = read_range
    _install_fakes(monkeypatch, sb)

    assert softbsl_service.read_image(
        "COM1", "full", "low", lambda *_args: None, log=lambda *_args: None) == image
    assert softbsl_service.read_image(
        "COM1", "tune", "low", lambda *_args: None, log=lambda *_args: None) == tune

    softbsl_service.run_flash(
        "COM1", image, "full", prompt=lambda _message: "", log=lambda *_args: None,
        baud="low", do_verify=True, chip_family="intel")
    softbsl_service.write_tune(
        "COM1", tune, log=lambda *_args: None, baud="low", do_verify=True,
        chip_family="intel")
    assert sb.last_flash_image == image
    assert sb.last_tune == tune
    assert ("read_range", 0, 0x40000, True) in sb.calls
    assert ("read_range", 0x10000, 24 * 1024, False) in sb.calls


def test_read_image_finalizes_marker0_with_the_running_agent(monkeypatch):
    sb = _RecordingSB()
    _install_fakes(monkeypatch, sb)

    softbsl_service.read_image("COM1", "tune", "low", lambda d, t: None, log=lambda *a: None)

    # R 9C 9C commits marker 0 inside the already-running agent; no second upload/re-entry.
    assert "reset" in sb.calls
    assert ("finalize_marker0", False) in sb.calls
    assert ("recover_to_normal", 0) not in sb.calls
    assert ("recover_normal", 0) not in sb.calls


def test_read_image_recovers_even_when_the_read_itself_fails(monkeypatch):
    closed = []
    sb = _RecordingSB()
    def boom(*a, **k): raise RuntimeError("crc_read link too noisy")
    sb.read_range = boom
    _install_fakes(monkeypatch, sb, close_rec=closed)

    try:
        softbsl_service.read_image("COM1", "tune", "low", lambda d, t: None, log=lambda *a: None)
        assert False, "expected the read failure to propagate"
    except RuntimeError:
        pass

    assert "reset" in sb.calls                    # finalization still ran on the failure path
    assert closed == [True]                        # and the port was closed


def test_marker0_reset_write_failure_cannot_report_recovery_or_retry_reset():
    from types import SimpleNamespace

    class Serial:
        writes = 0

        def reset_input_buffer(self): pass
        def flush(self): pass
        def write(self, data):
            self.writes += 1
            if self.writes == 1:
                raise OSError("first reset write failed")
            return len(data)

    serial = Serial()
    reads = []
    ds2 = SimpleNamespace(
        _ser=serial, echo=True, baud=9600,
        _read_exact=lambda length, timeout: b"\x00" * length,
        execute=lambda *args, **kwargs: reads.append(args) or b"\x01",
        verify_program_region=lambda **kwargs: (False, 0),
    )
    log = []
    sb = softbsl_host.SoftBSL(ds2, log=lambda *_args: None)

    assert softbsl_service._recover_marker0(sb, log.append) is False
    assert serial.writes == 1
    assert reads == []
    assert "first reset write failed" in log[0]


@pytest.mark.parametrize("operation,expected_length", [
    ("tune", 24 * 1024), ("full", 256 * 1024),
    ("read_identity_data", 16 * 1024), ("read_identity_sector", 8 * 1024),
    ("read_cross_bank_image", 256 * 1024),
])
@pytest.mark.parametrize("read_fails", [False, True])
def test_unconfirmed_read_recovery_preserves_data_or_error_and_stops_fallback(
        monkeypatch, operation, expected_length, read_fails):
    closed = []
    prompts = []
    sb = _RecordingSB()
    sb.finalize_marker0 = lambda already_sent=False: False
    read_error = softbsl_service.SoftBSLError("read CRC retries exhausted")
    if read_fails:
        def fail_read(*_args, **_kwargs):
            raise read_error
        sb.read_range = fail_read
    _install_fakes(monkeypatch, sb, close_rec=closed)

    with pytest.raises(softbsl_service.SoftBSLRecoveryStateError) as caught:
        if operation == "read_cross_bank_image":
            softbsl_service.read_cross_bank_image(
                "COM1", _read_bank_switch(sb, prompts), lambda *_args: None, baud="high")
        elif operation.startswith("read_identity"):
            getattr(softbsl_service, operation)(
                "COM1", "high", None, lambda *_args: None, chip_family="amd")
        else:
            softbsl_service.read_image(
                "COM1", operation, "high", None, lambda *_args: None)

    error = caught.value
    assert error.safe_legacy_fallback is False
    assert error.power_cycle_required is True
    assert error.read_data == (None if read_fails else b"\x11" * expected_length)
    assert error.__context__ is (read_error if read_fails else None)
    assert sb.calls.count(("set_baud", "high")) == 1
    assert ("set_baud", "mid") not in sb.calls
    assert closed == [True]
    if operation == "read_cross_bank_image":
        assert len(prompts) == 2
        assert "UPPER" in prompts[0] and "LOWER" in prompts[1]


@pytest.mark.parametrize("operation", ["tune", "full"])
def test_completed_write_finalizer_exception_never_reports_success(monkeypatch, operation):
    sb = _RecordingSB()
    closed = []
    finalizations = []

    def fail_finalize(already_sent=False):
        finalizations.append(already_sent)
        raise OSError("finalizer transport failure")

    sb.finalize_marker0 = fail_finalize
    _install_fakes(monkeypatch, sb, close_rec=closed)

    with pytest.raises(
            softbsl_service.SoftBSLRecoveryStateError, match="finalization was not confirmed"):
        if operation == "tune":
            softbsl_service.write_tune(
                "COM1", TUNE_24K, lambda *_args: None, baud="high", chip_family="intel")
        else:
            softbsl_service.run_flash(
                "COM1", INTEL_IMAGE, "full", lambda _message: "", lambda *_args: None,
                baud="high", chip_family="intel")

    assert finalizations == [operation == "full"]
    assert ("set_baud", "mid") not in sb.calls
    assert closed == [True]


def test_run_flash_recovers_to_marker0_in_finally(monkeypatch):
    sb = _RecordingSB()
    _install_fakes(monkeypatch, sb)

    softbsl_service.run_flash("COM1", VALID_IMAGE, "full", prompt=lambda m: "", log=lambda *a: None,
                              do_verify=True, chip_family="intel")

    assert any(isinstance(c, tuple) and c[0] == "flash_image" for c in sb.calls)
    # a write must ALWAYS end at marker 0, reboots into the app, no key-cycle
    assert "reset" in sb.calls
    assert ("finalize_marker0", True) in sb.calls


def test_run_flash_recovers_to_marker0_even_with_verify_off(monkeypatch):
    sb = _RecordingSB()
    _install_fakes(monkeypatch, sb)

    softbsl_service.run_flash("COM1", VALID_IMAGE, "full", prompt=lambda m: "", log=lambda *a: None,
                              do_verify=False, chip_family="intel")

    # the old behavior left verify-off writes stuck in flash mode (E740=1); now they still recover.
    assert "reset" in sb.calls


TUNE_24K = b"\x5A" * (24 * 1024)


def test_write_tune_uses_the_partial_writer_not_flash_image(monkeypatch):
    sb = _RecordingSB()
    _install_fakes(monkeypatch, sb)

    seen = []
    softbsl_service.write_tune("COM1", TUNE_24K, log=lambda *a: None,
                               baud="high", progress_cb=lambda d, t, l="": seen.append((d, t)),
                               do_verify=True)

    # a 24 KB partial goes through write_tune_partial (no marker), NEVER flash_image (which needs a
    # full 256 KB image + a bank marker -- the cause of the "no valid bank-ID marker @0x5FFC" error).
    assert ("write_tune_partial", 24 * 1024, True) in sb.calls
    assert not any(isinstance(c, tuple) and c[0] == "flash_image" for c in sb.calls)
    probe_calls = [c for c in sb.calls if isinstance(c, tuple) and c[0] == "crc_read"]
    assert probe_calls == [
        ("crc_read", 0x20000, 128),
        ("crc_read", 0x20080, 128),
        ("crc_read", 0x20100, 128),
    ]
    # and it still finalizes to marker 0 like every other Fast op
    assert "reset" in sb.calls
    assert seen


def test_write_tune_recovers_even_when_the_write_fails(monkeypatch):
    closed = []
    sb = _RecordingSB()
    def boom(*a, **k): raise RuntimeError("tune chunk failed")
    sb.write_tune_partial = boom
    _install_fakes(monkeypatch, sb, close_rec=closed)

    try:
        softbsl_service.write_tune("COM1", TUNE_24K, log=lambda *a: None)
        assert False, "expected the write failure to propagate"
    except RuntimeError:
        pass

    assert "reset" in sb.calls
    assert closed == [True]


def test_open_session_uses_steady_state_door_not_the_disposable_43_door(monkeypatch):
    sb = _RecordingSB()
    _install_fakes(monkeypatch, sb)

    softbsl_service.run_flash(
        "COM1", VALID_IMAGE, "tune", prompt=lambda m: "", log=lambda *a: None,
        chip_family="intel")

    assert sb.calls[0] == ("ensure_flash_mode", {"poll_ready": True})
    assert sb.calls[1] == ("enter_retry", "5a")
    assert "reset" in sb.calls


def test_open_session_uses_direct_5a_for_calguard_mismatch(monkeypatch):
    class CalGuardSB(_RecordingSB):
        def calguard_direct_entry_ready(self):
            self.calls.append("calguard_direct_entry_ready")
            return True
        def enter_staged(self, _agent, tier, trigger):
            self.calls.append(("enter_staged", tier, trigger))

    sb = CalGuardSB()
    _install_fakes(monkeypatch, sb)

    d, _session = softbsl_service._open_session(
        "COM1", lambda *_args: None, chip_family="intel",
        baud_tier="low", entry_mode="auto")
    d.close()

    assert "calguard_direct_entry_ready" in sb.calls
    assert not any(call[0] == "ensure_flash_mode" for call in sb.calls if isinstance(call, tuple))
    assert ("enter_staged", "low", "5a") in sb.calls


def test_custom_agent_auto_entry_uses_0x2a_before_0x5a(monkeypatch):
    class CustomSB(_RecordingSB):
        def calguard_direct_entry_ready(self):
            raise AssertionError(
                "custom auto entry must not probe the CalGuard recovery route")

    sb = CustomSB()
    _install_fakes(monkeypatch, sb)

    d, _session = softbsl_service._open_session(
        "COM1",
        lambda *_args: None,
        entry_mode="auto",
        agent_payload=b"\x01\x02\x03",
    )
    d.close()

    assert sb.calls == [
        ("ensure_flash_mode", {"poll_ready": True}),
        ("enter_retry", "5a"),
    ]


def test_forced_direct_5a_bypasses_detection_and_0x2a(monkeypatch):
    class ForcedSB(_RecordingSB):
        def calguard_direct_entry_ready(self):
            raise AssertionError("forced mode must bypass CalGuard detection")
        def enter_staged(self, _agent, tier, trigger):
            self.calls.append(("enter_staged", tier, trigger))

    sb = ForcedSB()
    _install_fakes(monkeypatch, sb)

    d, _session = softbsl_service._open_session(
        "COM1", lambda *_args: None, chip_family="amd",
        baud_tier="high", entry_mode="direct")
    d.close()

    assert not any(call[0] == "ensure_flash_mode" for call in sb.calls if isinstance(call, tuple))
    assert ("enter_staged", "high", "5a") in sb.calls


def test_calguard_boot_mode_prearms_before_staged_5a(monkeypatch):
    class BootSB(_RecordingSB):
        def calguard_direct_entry_ready(self):
            raise AssertionError("boot mode must bypass live DS2 detection")
        def prearm_calguard_boot(self, timeout=8.0):
            self.calls.append(("prearm_calguard_boot", timeout))
        def enter_staged(self, _agent, tier, trigger):
            self.calls.append(("enter_staged", tier, trigger))

    sb = BootSB()
    _install_fakes(monkeypatch, sb)

    d, _session = softbsl_service._open_session(
        "COM1", lambda *_args: None, chip_family="intel",
        baud_tier="low", entry_mode="boot")
    d.close()

    assert sb.calls[:2] == [
        ("prearm_calguard_boot", 8.0),
        ("enter_staged", "low", "5a"),
    ]
    assert not any(
        call[0] == "ensure_flash_mode"
        for call in sb.calls if isinstance(call, tuple))


def test_custom_boot_service_skips_flash_family_detection(monkeypatch):
    payload = b"\x01\x02\x03"
    logs = []

    class BootSB(_RecordingSB):
        def prearm_calguard_boot(self, timeout=8.0):
            self.calls.append(("prearm_calguard_boot", timeout))

        def enter_staged(self, agent, tier, trigger):
            self.calls.append(("enter_staged", bytes(agent), tier, trigger))

    sb = BootSB()
    _install_fakes(monkeypatch, sb, driver_signature=b"not used")

    d, _session = softbsl_service._open_session(
        "COM1",
        logs.append,
        baud_tier="low",
        entry_mode="boot",
        agent_payload=payload,
    )
    d.close()

    assert sb.calls == [
        ("prearm_calguard_boot", 8.0),
        ("enter_staged", payload, "low", "5a"),
    ]
    assert logs == [
        "CalGuard recovery acknowledged for custom RAM service; "
        "flash-family detection is not required."
    ]


def test_boot_recovery_session_stays_open_for_read_then_closes_safely(monkeypatch):
    class BootSB(_RecordingSB):
        def prearm_calguard_boot(self, timeout=8.0):
            self.calls.append(("prearm_calguard_boot", timeout))
        def enter_staged(self, _agent, tier, trigger):
            self.calls.append(("enter_staged", tier, trigger))

    sb = BootSB()
    _install_fakes(monkeypatch, sb)

    session = softbsl_service.open_boot_recovery(
        "COM1", lambda *_args: None, timeout=15.0)
    data = softbsl_service.read_boot_recovery(
        session, "tune", None, lambda *_args: None)
    sparse = softbsl_service.read_boot_recovery_range(session, 0x1CF4, 3)

    assert len(data) == 24 * 1024
    assert sparse == b"\x11" * 3
    assert session.is_open
    assert session.chip_family == "intel"
    assert session.driver_signature == bytes.fromhex("e6f45000b84c6fe0")
    assert ("prearm_calguard_boot", 15.0) in sb.calls
    assert ("enter_staged", "high", "5a") in sb.calls
    assert ("read_range", 0x1CF4, 3, False) in sb.calls
    assert not any(
        isinstance(call, tuple) and call[0] == "finalize_marker0"
        for call in sb.calls)

    assert softbsl_service.close_boot_recovery(
        session, lambda *_args: None) is True
    assert not session.is_open
    assert ("finalize_marker0", False) in sb.calls


def test_boot_recovery_selects_amd_agent_from_preserved_driver(monkeypatch):
    class BootSB(_RecordingSB):
        def prearm_calguard_boot(self, timeout=8.0): pass
        def enter_staged(self, _agent, tier, trigger): pass

    sb = BootSB()
    _install_fakes(
        monkeypatch,
        sb,
        driver_signature=bytes.fromhex("e00e0d58f04ec084"),
    )
    loaded = []
    monkeypatch.setattr(
        softbsl_service._sb,
        "load_agent",
        lambda path: loaded.append(path) or b"\x00",
    )

    session = softbsl_service.open_boot_recovery(
        "COM1", lambda *_args: None)

    assert session.chip_family == "amd"
    assert session.driver_signature == bytes.fromhex("e00e0d58f04ec084")
    assert loaded == ["agent.hex"]
    assert softbsl_service.close_boot_recovery(
        session, lambda *_args: None) is True


def test_retained_boot_tune_write_never_reopens_or_falls_back(monkeypatch):
    class BootSB(_RecordingSB):
        def prearm_calguard_boot(self, timeout=8.0): pass
        def enter_staged(self, _agent, tier, trigger): pass

    sb = BootSB()
    _install_fakes(monkeypatch, sb)
    session = softbsl_service.open_boot_recovery(
        "COM1", lambda *_args: None)

    softbsl_service.write_tune_boot_recovery(
        session, TUNE_24K, lambda *_args: None, do_verify=True)

    assert ("write_tune_partial", len(TUNE_24K), True) in sb.calls
    assert ("finalize_marker0", False) in sb.calls
    assert not session.is_open


def test_retained_boot_write_keeps_same_agent_after_erase_failure(monkeypatch):
    class BootSB(_RecordingSB):
        def prearm_calguard_boot(self, timeout=8.0): pass
        def enter_staged(self, _agent, tier, trigger): pass
        def write_tune_partial(self, partial, *, do_verify=True, progress_cb=None):
            progress_cb(0, len(partial), "erase")
            raise RuntimeError("injected program failure")

    sb = BootSB()
    _install_fakes(monkeypatch, sb)
    session = softbsl_service.open_boot_recovery(
        "COM1", lambda *_args: None)

    with pytest.raises(
            softbsl_service.SoftBSLWriteRecoveryRequired) as caught:
        softbsl_service.write_tune_boot_recovery(
            session, TUNE_24K, lambda *_args: None)

    assert caught.value.recovery.ds2 is session.ds2
    assert caught.value.recovery.agent is session.agent
    assert caught.value.recovery.is_open


@pytest.mark.parametrize("echo,replies", [
    (True, [b"", b"\x5a\x9c\x9c\x06"]),
    (True, [b"\x1a\xfa", b"\x5a\x9c\x9c\x06"]),
    (True, [b"\x5a\x9c\x9c", b"\x06"]),
    (True, [b"\x5a", b"\x9c", b"\x9c\x06"]),
    (True, [b"\x1a\xfa\x06", b"\x5a\x9c\x9c\x06"]),
    (False, [b"", b"\x06"]),
])
def test_calguard_boot_prearm_retains_partial_and_late_replies(monkeypatch, echo, replies):
    sleeps = []
    monkeypatch.setattr(softbsl_host.time, "sleep", sleeps.append)

    class FakeSerial:
        timeout = 1.5
        def __init__(self):
            self.writes = []
            self.reads = iter(replies)
            self.purges = 0
        def reset_input_buffer(self):
            self.purges += 1
            assert self.purges == 1, "a later purge would discard the late ACK"
        def write(self, data):
            self.writes.append(bytes(data))
            return len(data)
        def flush(self): pass
        def read(self, size):
            assert self.timeout == 0.005
            assert size == (4 if echo else 1)
            return next(self.reads)

    ds2 = app_ds2.DS2Interface("FAKE", baud=9600, echo=echo)
    ds2._ser = FakeSerial()
    softbsl_host.SoftBSL(ds2, log=lambda *_args: None).prearm_calguard_boot()

    assert ds2._ser.writes == [b"\x5a\x9c\x9c"] * len(replies)
    assert sleeps == [0.00375] * len(replies) + [0.05]
    assert ds2._ser.timeout == 1.5


@pytest.mark.parametrize("failure", ["no_ack", "short_write", "read_error", "cancel"])
def test_calguard_boot_prearm_failures_restore_timeout(monkeypatch, failure):
    clock = [0.0]
    monkeypatch.setattr(softbsl_host.time, "perf_counter", lambda: clock[0])
    monkeypatch.setattr(softbsl_host.time, "sleep", lambda delay: clock.__setitem__(0, clock[0] + delay))

    class FakeSerial:
        timeout = 1.5
        pending = b"\x5a\x9c\x9c\x06"  # stale input must never satisfy entry
        def reset_input_buffer(self): self.pending = b""
        def write(self, data): return 2 if failure == "short_write" else len(data)
        def flush(self): pass
        def read(self, size):
            if failure == "read_error": raise OSError("read failed")
            if failure == "cancel": ds2.operation_check = lambda: (_ for _ in ()).throw(RuntimeError("cancelled"))
            clock[0] += self.timeout
            return self.pending or b"\x5a\x9c\x9c"

    ds2 = app_ds2.DS2Interface("FAKE", baud=9600, echo=True)
    ds2._ser = FakeSerial()
    with pytest.raises((softbsl_host.SoftBSLError, OSError, RuntimeError)):
        softbsl_host.SoftBSL(ds2, log=lambda *_args: None).prearm_calguard_boot(timeout=0.03)
    assert ds2._ser.timeout == 1.5


def test_calguard_boot_prearm_retries_partial_echo_within_same_window(monkeypatch):
    # Replay the captured partial-read stall against a FIXED synthetic window;
    # this is not a measurement of the ECU's physical polling duration.
    clock = [0.0]
    monkeypatch.setattr(softbsl_host.time, "perf_counter", lambda: clock[0])
    monkeypatch.setattr(softbsl_host.time, "sleep", lambda delay: clock.__setitem__(0, clock[0] + delay))

    class PowerUpSerial:
        timeout = 1.5
        writes = 0
        reads = 0
        caught = False
        def reset_input_buffer(self): pass
        def flush(self): pass
        def write(self, data):
            self.writes += 1
            self.caught = self.writes > 1 and clock[0] + 0.00375 <= 0.024
            return len(data)
        def read(self, size):
            self.reads += 1
            if self.reads == 1:
                clock[0] += 0.013
                return b"\x1a\xfa"
            if self.writes == 1:  # old exact-echo completion read loses the window
                clock[0] += 0.015
                return b""
            clock[0] += 0.005
            return b"\x5a\x9c\x9c" + (b"\x06" if self.caught else b"")

    ds2 = app_ds2.DS2Interface("FAKE", baud=9600, echo=True)
    ds2._ser = PowerUpSerial()
    softbsl_host.SoftBSL(ds2, log=lambda *_args: None).prearm_calguard_boot(timeout=0.1)
    assert ds2._ser.writes == 2 and ds2._ser.reads == 2
    assert ds2._ser.caught and ds2._ser.timeout == 1.5


@pytest.mark.parametrize("echo", [True, False])
def test_calguard_boot_prearm_polls_queued_bytes_without_empty_reads(monkeypatch, echo):
    clock = [0.0]
    sleeps = []
    def sleep(delay):
        clock[0] += delay
        sleeps.append(delay)
    monkeypatch.setattr(softbsl_host.time, "perf_counter", lambda: clock[0])
    monkeypatch.setattr(softbsl_host.time, "sleep", sleep)

    class QueuedSerial:
        timeout = 1.5
        purges = 0
        ready = float("inf")
        pending = b"\x06"
        starts = []
        def reset_input_buffer(self):
            self.purges += 1
            assert self.purges == 1
            self.pending = b""
        def flush(self): pass
        def write(self, data):
            self.starts.append(clock[0])
            self.ready = clock[0] + 0.006  # token, ACK serialization and USB delivery
            self.pending = (data if echo else b"") + b"\x06" if len(self.starts) == 2 else b""
            return len(data)
        @property
        def in_waiting(self): return len(self.pending) if clock[0] >= self.ready else 0
        def read(self, size):
            assert 0 < size <= self.in_waiting, "empty reads have a coarse driver timeout"
            reply, self.pending = self.pending[:size], self.pending[size:]
            return reply

    ds2 = app_ds2.DS2Interface("FAKE", baud=9600, echo=echo)
    ds2._ser = QueuedSerial()
    softbsl_host.SoftBSL(ds2, log=lambda *_args: None).prearm_calguard_boot(timeout=0.1)
    assert len(ds2._ser.starts) == 2
    assert 0.006 <= ds2._ser.starts[1] - ds2._ser.starts[0] <= 0.008
    assert ds2._ser.timeout == 1.5 and sleeps[-1] == 0.05


def test_forced_direct_requires_a_known_flash_family(monkeypatch):
    class ForcedSB(_RecordingSB):
        def enter_staged(self, _agent, tier, trigger):
            self.calls.append(("enter_staged", tier, trigger))

    sb = ForcedSB()
    closed = []
    _install_fakes(monkeypatch, sb, close_rec=closed)

    try:
        softbsl_service._open_session(
            "COM1", lambda *_args: None, chip_family=None,
            baud_tier="low", entry_mode="direct")
        assert False, "forced direct entry guessed a flash agent"
    except softbsl_service.SoftBSLError as error:
        assert "known Intel/AMD" in str(error)

    assert closed == []
    assert not any(call[0] == "ensure_flash_mode" for call in sb.calls if isinstance(call, tuple))
    assert not any(call[0] == "enter_staged" for call in sb.calls if isinstance(call, tuple))


def test_open_session_recovers_and_closes_when_entry_fails_after_the_door(monkeypatch):
    # ensure_flash_mode fires the 0x2A door (commits E740=1) BEFORE enter_retry; if enter_retry then
    # misses the 5a window, the ECU is stranded in flash-listen. _open_session must walk it back to
    # marker 0 (via _recover_marker0) AND close the port, then re-raise.
    events = []
    sb = _RecordingSB()
    def boom(agent, trigger="5a"):
        sb.calls.append(("enter_retry", trigger))
        raise RuntimeError("trigger rejected (phase/magic/auth) - got 0x12, want ACK 0x06")
    sb.enter_retry = boom
    _install_fakes(monkeypatch, sb, close_rec=events)

    try:
        softbsl_service.run_flash(
            "COM1", VALID_IMAGE, "tune", prompt=lambda m: "", log=lambda *a: None,
            chip_family="intel")
        assert False, "expected the entry failure to propagate"
    except RuntimeError:
        pass

    assert "reset" in sb.calls                    # running agent finalizes marker 0 when available
    assert events == [True]                        # port closed, not leaked


def test_staged_entry_failure_uses_same_handle_to_restore_and_prove_marker0(monkeypatch):
    events = []

    class FakeDS2:
        native_fast_capable = True
        transport_name = "test"

        def __init__(self):
            self.markers = iter((b"\x01", b"\x00"))

        def open(self): events.append("open")
        def close(self): events.append("close")
        def read_mem(self, address, length):
            assert (address, length) == (0xE740, 1)
            events.append("marker")
            return next(self.markers)
        def verify_program_region(self, log_fn=None):
            events.append("verify")
            return True, 0x01

    class FakeSoftBSL:
        def __init__(self, _ds2, log=None): pass
        def ensure_flash_mode(self, poll_ready=True): events.append("door")
        def enter_staged(self, _agent, tier, trigger):
            events.append(("enter", tier, trigger))
            raise softbsl_service.SoftBSLError("trigger ACK timeout")

    ds2 = FakeDS2()
    monkeypatch.setattr(
        softbsl_service, "_sbds2",
        type("M", (), {"DS2Interface": lambda *_args, **_kwargs: ds2}),
    )
    monkeypatch.setattr(
        softbsl_service, "_sb",
        type("M", (), {"SoftBSL": FakeSoftBSL}),
    )

    with pytest.raises(softbsl_service.SoftBSLError, match="trigger ACK timeout"):
        softbsl_service._open_session(
            "COM1", lambda *_args: None, baud_tier="high",
            agent_payload=b"agent",
        )

    assert events == [
        "open", "door", ("enter", "high", "5a"),
        "marker", "verify", "marker", "close",
    ]


def test_unproven_staged_recovery_blocks_the_baud_fallback():
    attempts = []

    def attempt(tier):
        attempts.append(tier)
        raise softbsl_service.SoftBSLRecoveryStateError("marker 0 not proven")

    with pytest.raises(
        softbsl_service.SoftBSLRecoveryStateError,
        match="marker 0 not proven",
    ):
        softbsl_service._with_baud_fallback(
            attempt, "high", lambda *_args: None, "Fast read")

    assert attempts == ["high"]


def test_open_session_selects_the_intel_agent_for_a_28f200(monkeypatch):
    loaded = []
    sb = _RecordingSB()
    class FakeDS2:
        def open(self): pass
        def close(self): pass
    monkeypatch.setattr(softbsl_service, "_sbds2",
                        type("M", (), {"DS2Interface": lambda *a, **k: FakeDS2()}))
    monkeypatch.setattr(softbsl_service, "_sb", type("M", (), {
        "SoftBSL": lambda *a, **k: sb,
        "load_agent": lambda p: loaded.append(p) or b"\x00",
        "agent_path_for_family": lambda fam: "agent_28f.hex" if fam == "intel" else "agent.hex",
        "IMAGE_SIZE": 0x40000,
    }))

    # a 28F200 (Intel) tune write must load the Intel agent, not the AMD default
    softbsl_service.write_tune("COM1", TUNE_24K, log=lambda *a: None, chip_family="intel")
    assert loaded == ["agent_28f.hex"]

    loaded.clear()
    softbsl_service.read_image("COM1", "tune", "low", lambda d, t: None, log=lambda *a: None,
                               chip_family="amd")
    assert loaded == ["agent.hex"]


# ── baud fall-back ────────────────────────────────────────────────────────────


def test_baud_tiers_from_builds_the_descending_ladder():
    assert softbsl_service._baud_tiers_from("high") == ["high", "mid", "low"]
    assert softbsl_service._baud_tiers_from("mid") == ["mid", "low"]
    assert softbsl_service._baud_tiers_from("low") == ["low"]        # no fall-back from the safe rate
    assert softbsl_service._baud_tiers_from("weird") == ["weird"]    # unknown tier used alone


def test_read_image_falls_back_to_a_lower_baud_on_a_noisy_link(monkeypatch):
    sb = _RecordingSB()
    real_read = sb.read_range

    def flaky_read(lo, length, **kw):
        # fail the fast tiers (high, mid), succeed at low — as a marginal cable would behave
        tiers = [c for c in sb.calls if isinstance(c, tuple) and c[0] == "set_baud"]
        if len(tiers) < 2:                       # high attempt (1 set_baud) or mid attempt (2)
            raise softbsl_host.SoftBSLError("crc_read exhausted retries at this rate")
        return real_read(lo, length, **kw)
    sb.read_range = flaky_read
    _install_fakes(monkeypatch, sb)

    data = softbsl_service.read_image("COM1", "tune", "high", lambda d, t: None, log=lambda *a: None)

    assert len(data) == 24 * 1024                                   # eventually succeeded
    assert ("set_baud", "high") in sb.calls and ("set_baud", "mid") in sb.calls
    assert "reset" in sb.calls                                      # every attempt still finalized


def test_read_image_reraises_when_even_low_baud_fails(monkeypatch):
    sb = _RecordingSB()
    def always_fail(*a, **k): raise softbsl_host.SoftBSLError("link dead at every rate")
    sb.read_range = always_fail
    _install_fakes(monkeypatch, sb)

    try:
        softbsl_service.read_image("COM1", "full", "high", lambda d, t: None, log=lambda *a: None)
        assert False, "expected SoftBSLError to propagate after the low-baud attempt"
    except softbsl_service.SoftBSLFallbackExhausted as error:
        assert "Force DS2 (slow)" in str(error)
    # tried all three tiers: two set_baud (high, mid); low skips set_baud
    assert ("set_baud", "high") in sb.calls and ("set_baud", "mid") in sb.calls


def test_low_baud_read_makes_no_fallback_attempts(monkeypatch):
    sb = _RecordingSB()
    calls = {"n": 0}
    def once(lo, length, **kw):
        calls["n"] += 1
        raise softbsl_host.SoftBSLError("fail")
    sb.read_range = once
    _install_fakes(monkeypatch, sb)

    try:
        softbsl_service.read_image("COM1", "tune", "low", lambda d, t: None, log=lambda *a: None)
        assert False
    except softbsl_host.SoftBSLError:
        pass
    assert calls["n"] == 1                        # no ladder below 'low' — a single attempt


def test_run_flash_bootloader_write_can_fall_back_while_erase_is_untouched(monkeypatch):
    sb = _RecordingSB()
    attempts = {"n": 0}
    def boom_flash(image, **kw):
        attempts["n"] += 1
        sb.calls.append(("flash_image", kw))
        raise softbsl_host.SoftBSLError("boot write failed at high")
    sb.flash_image = boom_flash
    _install_fakes(monkeypatch, sb)

    try:
        softbsl_service.run_flash(
            "COM1", INTEL_IMAGE, "full", prompt=lambda m: "", log=lambda *a: None,
            baud="high", write_bootloader=True, chip_family="intel")
        assert False, "expected SoftBSLError after all pre-erase baud tiers failed"
    except softbsl_host.SoftBSLError:
        pass
    assert attempts["n"] == 3
    assert sb.calls.count("reset") >= 3


def test_run_flash_full_program_write_falls_back_when_not_bootloader(monkeypatch):
    sb = _RecordingSB()
    attempts = {"n": 0}
    def flaky_flash(image, **kw):
        attempts["n"] += 1
        sb.calls.append(("flash_image", kw))
        if attempts["n"] < 2:                        # fail the high attempt, succeed at mid
            raise softbsl_host.SoftBSLError("noisy at high")
    sb.flash_image = flaky_flash
    _install_fakes(monkeypatch, sb)

    softbsl_service.run_flash("COM1", VALID_IMAGE, "full", prompt=lambda m: "", log=lambda *a: None,
                              baud="high", write_bootloader=False, chip_family="intel")
    assert attempts["n"] == 2                        # program write (no boot) DID fall back


def test_write_tune_falls_back_on_a_noisy_link(monkeypatch):
    sb = _RecordingSB()
    failed = {"once": False}
    real_crc_read = sb.crc_read

    def flaky_preflight(addr, length):
        if not failed["once"]:
            failed["once"] = True
            raise softbsl_host.SoftBSLError("high-rate CRC probe failed")
        return real_crc_read(addr, length)

    sb.crc_read = flaky_preflight
    _install_fakes(monkeypatch, sb)

    softbsl_service.write_tune("COM1", TUNE_24K, log=lambda *a: None, baud="high")

    assert ("set_baud", "high") in sb.calls
    assert ("set_baud", "mid") in sb.calls
    assert ("write_tune_partial", 24 * 1024, True) in sb.calls
    assert "reset" in sb.calls


def test_tune_failure_after_erase_retains_intel_agent_and_stops_fallback(monkeypatch):
    sb = _RecordingSB()
    closed = []
    attempts = {"count": 0}

    def fail_after_erase(partial, *, do_verify=True, progress_cb=None):
        attempts["count"] += 1
        progress_cb(0, len(partial), "erase")
        progress_cb(0, len(partial), "program")
        raise softbsl_host.SoftBSLError("program chunk failed after erase")

    sb.write_tune_partial = fail_after_erase
    _install_fakes(monkeypatch, sb, close_rec=closed)

    caught = None
    try:
        softbsl_service.write_tune(
            "COM1", TUNE_24K, log=lambda *_args: None, baud="high",
            do_verify=True, chip_family="intel")
    except softbsl_service.SoftBSLWriteRecoveryRequired as error:
        caught = error

    assert caught is not None
    assert attempts["count"] == 1
    assert caught.recovery.operation == "tune"
    assert caught.recovery.chip_family == "intel"
    assert caught.recovery.do_verify is True
    assert caught.recovery.is_open is True
    assert closed == []
    assert "reset" not in sb.calls
    assert ("set_baud", "mid") not in sb.calls


def test_full_verify_failure_after_erase_retains_amd_agent_and_stops_fallback(monkeypatch):
    sb = _RecordingSB()
    closed = []
    attempts = {"count": 0}

    def fail_during_verify(image, **kw):
        attempts["count"] += 1
        kw["progress_cb"](0, len(image), "erase")
        kw["progress_cb"](len(image), len(image), "program")
        kw["progress_cb"](0, len(image), "verify")
        raise softbsl_host.SoftBSLError("read-back verify failed")

    sb.flash_image = fail_during_verify
    _install_fakes(monkeypatch, sb, close_rec=closed)

    caught = None
    try:
        softbsl_service.run_flash(
            "COM1", AMD_IMAGE, "full", prompt=lambda _message: "",
            log=lambda *_args: None, baud="high", do_verify=True,
            write_bootloader=False, chip_family="amd")
    except softbsl_service.SoftBSLWriteRecoveryRequired as error:
        caught = error

    assert caught is not None
    assert attempts["count"] == 1
    assert caught.recovery.operation == "image"
    assert caught.recovery.scope == "full"
    assert caught.recovery.chip_family == "amd"
    assert caught.recovery.do_verify is True
    assert caught.recovery.is_open is True
    assert closed == []
    assert "reset" not in sb.calls
    assert ("set_baud", "mid") not in sb.calls


def test_retained_tune_recovery_reuses_same_session_and_respects_verify_off(monkeypatch):
    sb = _RecordingSB()
    closed = []

    def first_failure(partial, *, do_verify=True, progress_cb=None):
        progress_cb(0, len(partial), "erase")
        raise softbsl_host.SoftBSLError("injected program failure")

    sb.write_tune_partial = first_failure
    _install_fakes(monkeypatch, sb, close_rec=closed)

    try:
        softbsl_service.write_tune(
            "COM1", TUNE_24K, log=lambda *_args: None, baud="high",
            do_verify=False, chip_family="intel")
        assert False, "expected a retained recovery"
    except softbsl_service.SoftBSLWriteRecoveryRequired as error:
        recovery = error.recovery

    resumed = []

    def successful_retry(partial, *, do_verify=True, progress_cb=None, _sector_replay=False):
        assert _sector_replay
        resumed.append((bytes(partial), do_verify))
        progress_cb(0, len(partial), "erase")
        progress_cb(len(partial), len(partial), "program")

    sb.write_tune_partial = successful_retry
    assert softbsl_service.resume_write_recovery(
        recovery, progress_cb=lambda *_args: None, log=lambda *_args: None) is True

    assert resumed == [(TUNE_24K, False)]
    assert recovery.is_open is False
    assert closed == [True]
    assert sb.calls.count(("set_baud", "high")) == 1
    assert ("finalize_marker0", False) in sb.calls


def test_retained_full_recovery_reuses_same_session_and_respects_verify_on(monkeypatch):
    sb = _RecordingSB()
    closed = []

    def first_failure(image, **kw):
        kw["progress_cb"](0, len(image), "erase")
        raise softbsl_host.SoftBSLError("injected full-program failure")

    sb.flash_image = first_failure
    _install_fakes(monkeypatch, sb, close_rec=closed)

    try:
        softbsl_service.run_flash(
            "COM1", AMD_IMAGE, "full", prompt=lambda _message: "",
            log=lambda *_args: None, baud="high", do_verify=True,
            chip_family="amd")
        assert False, "expected a retained recovery"
    except softbsl_service.SoftBSLWriteRecoveryRequired as error:
        recovery = error.recovery

    resumed = []

    def successful_retry(image, **kw):
        resumed.append((bytes(image), kw["do_verify"], kw["baud_is_set"]))
        kw["progress_cb"](0, len(image), "erase")
        kw["progress_cb"](len(image), len(image), "program")
        kw["progress_cb"](len(image), len(image), "verify")
        sb.reset()  # production flash_image resets internally after a clean verify

    sb.flash_image = successful_retry
    assert softbsl_service.resume_write_recovery(
        recovery, progress_cb=lambda *_args: None, log=lambda *_args: None) is True

    assert resumed == [(AMD_IMAGE, True, True)]
    assert recovery.is_open is False
    assert closed == [True]
    assert sb.calls.count(("set_baud", "high")) == 1
    assert ("finalize_marker0", True) in sb.calls
