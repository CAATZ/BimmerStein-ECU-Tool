import os
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import engines.bsl.bsl_unbrick as bu
import bsl_service
from types import SimpleNamespace


def test_bsl_package_imports_cleanly():
    assert bu.MS41ECU is not None
    assert bu.cks is not None


def test_bsl_dtr_reset_drives_the_direct_tap_reset_line():
    bsl = object.__new__(bu.BSL)
    bsl.reset_line = "dtr"
    bsl.reset_invert = False
    bsl.ser = SimpleNamespace(dtr=None)

    bsl._drive_reset(True)
    assert bsl.ser.dtr is True
    bsl._drive_reset(False)
    assert bsl.ser.dtr is False


def test_bsl_uses_canonical_app_rom_and_checksum_modules():
    assert bu.MS41ECU.__module__ == "ms41"
    assert bu.cks.__name__ == "checksum"


def test_flash_profile_regions_present():
    assert set(bu.FLASH_REGIONS) == {"boot", "program-low", "program-mid", "tune", "program-high"}
    assert set(bu.FLASH_REGIONS_AMD) == {"low", "tune", "program-high"}
    amd, regions, label = bu._flash_profile("29f400", half="upper")
    assert amd is True
    assert "tune" in regions and "program-high" in regions
    assert "29F400" in label or "29f400" in label.lower()


def test_whole_chip_flash_order_keeps_boot_last():
    assert bu._ordered_regions(bu.FLASH_REGIONS) == [
        "tune", "program-high", "program-mid", "program-low", "boot"]
    assert bu._ordered_regions(bu.FLASH_REGIONS_AMD) == ["tune", "program-high", "low"]


def test_exact_read_synthesizes_only_known_ghost_window():
    class Fake:
        def mon_read(self, addr, size, progress=None):
            if progress:
                progress(size, size)
            return bytes([addr // 0x10000 + 1]) * size

    data = bu._read_mapped_span(Fake(), 0x8000, 0x20000, hole=bu.BSL_HOLE)
    assert data[:0x4000] == b"\x01" * 0x4000
    assert data[0x4000:0x8000] == b"\xFF" * 0x4000
    assert data[0x8000:] == b"\x02" * 0x10000


def test_exact_read_fails_closed_on_unexpected_short_read():
    class Fake:
        def mon_read(self, _addr, size, progress=None):
            return b"\xFF" * (size - 1)

    try:
        bu._read_mapped_span(Fake(), 0x10000, 0x16000)
    except bu.BSLError as error:
        assert "short flash read" in str(error)
    else:
        raise AssertionError("short read was accepted")


def test_dump_outputs_standard_full_and_tune_file_formats(tmp_path, monkeypatch):
    block = 0x4000

    class Fake:
        def mon_read(self, addr, size):
            # Make the direct low address plausibly flash so cmd_dump does not use the alias.
            return bytes([0x31 if addr == 0 else 0x42]) * size

        def mon_dump(self, start, end, alias_low=False, fill_hole=True, progress=None):
            assert alias_low is False
            if (start, end) == (0x10000, 0x16000):
                assert fill_hole is False
                return bytes((i & 0xFF) for i in range(end - start))
            assert (start, end) == (0, 0x40000)
            assert fill_hole is True
            chunks = []
            for index in range(16):
                value = 0xFF if index == 3 else index
                chunks.append(bytes([value]) * block)
            return b"".join(chunks)

    monkeypatch.setattr(bu, "_monitor", lambda _args: Fake())

    full_path = tmp_path / "full.bin"
    full_args = SimpleNamespace(
        file=str(full_path), partial=False, range=None, no_alias=False,
        raw_hole=False, cpu_order=False, file_order=True, baud=38400,
        progress_cb=None)
    assert bu.cmd_dump(full_args) == 0
    full = full_path.read_bytes()
    assert len(full) == 0x40000
    # CPU blocks are pair-swapped into standard file order. The CPU ghost block 3
    # therefore becomes file block 2 and remains synthesized as FF.
    assert [full[i * block] for i in range(6)] == [1, 0, 0xFF, 2, 5, 4]

    tune_path = tmp_path / "tune.bin"
    tune_args = SimpleNamespace(
        file=str(tune_path), partial=True, range=None, no_alias=False,
        raw_hole=False, cpu_order=False, file_order=True, baud=38400,
        progress_cb=None)
    assert bu.cmd_dump(tune_args) == 0
    tune = tune_path.read_bytes()
    assert len(tune) == bu.CAL_PARTIAL_SIZE
    assert tune == bytes((i & 0xFF) for i in range(bu.CAL_PARTIAL_SIZE))


def test_short_preerase_backup_aborts_before_erase(tmp_path):
    destructive = []

    class Fake:
        def __init__(self):
            self.erases = 0

        def mon_read(self, _addr, size, progress=None):
            return b"\xFF" * (size - 1)

        def mon_erase(self, _addr):
            self.erases += 1
            return 0x80

    args = SimpleNamespace(
        no_backup=False, backup_dir=str(tmp_path), chip="28f200", half="upper",
        progress_cb=None, baud=9600, ref="ref.bin",
        destructive_cb=lambda: destructive.append(True))
    plan = bu._region_plan(args, "tune", b"\xFF" * 0x40000, bu.FLASH_REGIONS)
    fake = Fake()
    assert bu._flash_region(fake, args, "tune", plan, amd=False) == 1
    assert fake.erases == 0
    assert destructive == []


def test_backup_callback_precedes_destructive_callback_and_first_erase(tmp_path):
    events = []

    class Fake:
        def mon_read(self, _addr, size, progress=None):
            return b"\xFF" * size

        def mon_erase(self, addr):
            events.append(("erase", addr))
            return 0x80

    args = SimpleNamespace(
        no_backup=False, backup_dir=str(tmp_path), chip="29f400", half="upper",
        progress_cb=None, baud=9600, ref="ref.bin",
        backup_cb=lambda path: events.append(("backup", path)),
        destructive_cb=lambda: events.append("destructive"))
    plan = bu._region_plan(
        args, "program-high", b"\xFF" * 0x40000,
        bu.FLASH_REGIONS_AMD)

    assert bu._flash_region(
        Fake(), args, "program-high", plan, amd=True) == 0
    assert events[0][0] == "backup"
    assert events[0][1].endswith(".bin")
    assert events[1:] == [
        "destructive", ("erase", 0x20000), ("erase", 0x30000)]


def test_backup_callback_failure_aborts_before_destructive_boundary(tmp_path):
    events = []

    class Fake:
        def mon_read(self, _addr, size, progress=None):
            return b"\xFF" * size

        def mon_erase(self, _addr):
            events.append("erase")
            return 0x80

    def reject_backup(_path):
        events.append("backup")
        raise RuntimeError("catalog unavailable")

    args = SimpleNamespace(
        no_backup=False, backup_dir=str(tmp_path), chip="28f200", half="upper",
        progress_cb=None, baud=9600, ref="ref.bin",
        backup_cb=reject_backup,
        destructive_cb=lambda: events.append("destructive"))
    plan = bu._region_plan(
        args, "tune", b"\xFF" * 0x40000, bu.FLASH_REGIONS)

    assert bu._flash_region(Fake(), args, "tune", plan, amd=False) == 1
    assert events == ["backup"]


def test_monitor_and_variant_failures_stay_pre_destructive(monkeypatch):
    destructive = []
    args = SimpleNamespace(
        ref="ref.bin", ref_bytes=b"\xFF" * 0x40000,
        chip="28f200", half="upper", region="tune",
        fix_checksums=False, force=True, arm=True,
        progress_cb=None, baud=9600,
        destructive_cb=lambda: destructive.append(True))

    class Fake:
        def __init__(self, starts):
            self.starts = starts

        def start_monitor(self, flash=False, amd=False):
            return self.starts

    monkeypatch.setattr(bu, "_bsl", lambda _args: Fake(False))
    assert bu.cmd_flash(args) == 1
    assert destructive == []

    monkeypatch.setattr(bu, "_bsl", lambda _args: Fake(True))
    monkeypatch.setattr(bu, "_variant_guard", lambda *_args: 1)
    assert bu.cmd_flash(args) == 1
    assert destructive == []


def test_variant_guard_refuses_incomplete_live_evidence():
    class Fake:
        def mon_read(self, _addr, _size, progress=None):
            return b"\xFF"

    args = SimpleNamespace(force=False)
    assert bu._variant_guard(Fake(), args, b"\xFF" * 24576, ["tune"]) == 1


def test_variant_guard_refuses_same_broad_variant_with_different_compatibility_id():
    live_cal = bytearray(b"\xFF" * 24576)
    live_cal[0x0C:0x10] = b"0641"
    live_cal[0x0E:0x16] = b"41000000"
    ref = bytearray(live_cal)
    for address in (0x0C, 0x16, 0x26, 0x36):
        ref[address:address + 4] = b"0659"
    ref[0x0E:0x16] = b"59000000"

    header = bytearray(b"\xFF" * 44)
    for offset in (7, 0x13, 0x1F):
        header[offset:offset + 4] = b"0641"
    header[0x25:0x2C] = b"1429861"

    class Fake:
        def mon_read(self, address, size, progress=None):
            values = {
                0x10000: bytes(live_cal),
                0x3DA9A: b"\xFF" * 4,
                bu.BSL_ALIAS + 0x2000: bytes(header),
            }
            return values[address][:size]

    assert bu._variant_guard(
        Fake(), SimpleNamespace(force=False), bytes(ref), ["tune"]
    ) == 1


def _valid_image():
    data = bytearray(b"\xFF" * 0x40000)
    data[0x4000] = 0x55
    data[0x6025:0x602C] = b"1437806"
    data[0x1400E:0x14016] = b"60011110"
    for offset in (0x6007, 0x6013, 0x601F, 0x1400C):
        data[offset:offset + 4] = b"0960"
    data[0x605C] = 0x30
    struct.pack_into("<III", data, 0x634E, 0x3FF0, 0x5F00, 0x3F123)
    data[0x14000:0x14004] = b"\x4E\x00\xFF\xFF"
    data[0x14007] = 0
    data[0x24000], data[0] = 44, 99
    image = bytes(bu.cks.correct_checksums(data)[0])
    assert bu.cks.verify_checksum(image)[0]
    return image


class _Monitor:
    def __init__(self, image, spec):
        self.memory = bytearray(bu._swap_block_order(image))
        self.spec = spec
        self.erased = []

    def start_monitor(self, **kwargs):
        return True

    def mon_read(self, address, size, progress=None):
        start = address % bu.BSL_ALIAS
        return bytes(self.memory[start:start + size])

    def mon_erase(self, address):
        self.erased.append(address)
        lo, hi = self.spec["span"]
        self.memory[lo:hi] = b"\xFF" * (hi - lo)
        return 0x80

    def mon_program(self, address, data, progress=None):
        start = address % bu.BSL_ALIAS
        self.memory[start:start + len(data)] = data
        return True


@pytest.mark.parametrize("chip,half,region", [
    (chip, half, region)
    for chip, half in (("28f200", "upper"), ("29f200", "upper"),
                       ("29f400", "upper"), ("29f400", "lower"))
    for region in bu._flash_profile(chip, half)[1]
])
def test_region_backup_round_trip_preserves_scope(monkeypatch, tmp_path, chip, half, region):
    image = _valid_image()
    spec = bu._flash_profile(chip, half)[1][region]
    monitor = _Monitor(image, spec)
    monkeypatch.setattr(bu, "_bsl", lambda _args: monitor)
    path = tmp_path / "source.bin"
    path.write_bytes(image)
    plan = bsl_service.create_flash_plan("fake", region, path, chip, half)
    backups = []
    log = []
    assert bsl_service.flash_arm(plan, log.append, backup_dir=tmp_path, backup_cb=backups.append) == 0, log
    assert len(backups) == 1
    backup = Path(backups[0])
    assert backup.stat().st_size == len(image)
    with pytest.raises(ValueError, match="original geometry"):
        bsl_service.create_flash_plan("fake", "all", backup, chip, half)
    restore = bsl_service.create_flash_plan("fake", region, backup, chip, half)
    assert bsl_service.flash_dry_run(restore, log.append) == 0, log
    monitor.memory[spec["span"][0]] ^= 1
    assert bsl_service.flash_arm(restore, log.append, backup_dir=tmp_path) == 0, log
    assert monitor.memory == bu._swap_block_order(image)


def test_region_backup_checks_original_compatibility_before_erase(monkeypatch, tmp_path):
    image = _valid_image()
    monitor = _Monitor(image, bu.FLASH_REGIONS["program-mid"])
    monkeypatch.setattr(bu, "_bsl", lambda _args: monitor)
    path = tmp_path / "source.bin"
    path.write_bytes(image)
    backups = []
    plan = bsl_service.create_flash_plan("fake", "program-mid", path, "28f200", "upper")
    assert bsl_service.flash_arm(plan, print, backup_dir=tmp_path, backup_cb=backups.append) == 0
    for offset in (0x2007, 0x2013, 0x201F, 0x1000C):
        monitor.memory[offset:offset + 4] = b"0660"
    restore = bsl_service.create_flash_plan("fake", "program-mid", backups[0], "28f200", "upper")
    monitor.erased.clear()
    assert bsl_service.flash_arm(restore, print, backup_dir=tmp_path) == 1
    assert monitor.erased == []


@pytest.mark.parametrize("region", ["tune", "program-low", "program-mid"])
def test_legacy_backup_requires_its_own_identity(monkeypatch, tmp_path, region):
    image = _valid_image()
    spec = bu.FLASH_REGIONS[region]
    monitor = _Monitor(image, spec)
    monkeypatch.setattr(bu, "_bsl", lambda _args: monitor)
    lo, hi = spec["span"]
    padded = bytearray(b"\xFF" * len(image))
    padded[lo:hi] = monitor.memory[lo:hi]
    path = tmp_path / "old.bin"
    path.write_bytes(bu._swap_block_order(padded))
    if region == "program-mid":
        with pytest.raises(ValueError, match="matching full image"):
            bsl_service.create_flash_plan("fake", region, path, "28f200", "upper")
        return
    plan = bsl_service.create_flash_plan("fake", region, path, "28f200", "upper")
    assert bsl_service.flash_dry_run(plan, print) == 0
    assert bsl_service.flash_arm(plan, print, backup_dir=tmp_path) == 0
    assert monitor.memory == bu._swap_block_order(image)


def test_partial_program_respects_retained_disabled_switch(monkeypatch, tmp_path):
    donor = _valid_image()
    monitor = _Monitor(donor, bu.FLASH_REGIONS["program-high"])
    monitor.memory[0x205C] = 0xFF
    monitor.memory[0x2050] ^= 1
    monkeypatch.setattr(bu, "_bsl", lambda _args: monitor)
    path = tmp_path / "source.bin"
    path.write_bytes(donor)
    plan = bsl_service.create_flash_plan("fake", "program-high", path, "28f200", "upper")
    assert bsl_service.flash_arm(plan, print, backup_dir=tmp_path) == 0
    assert monitor.erased == [0x20000]
    assert monitor.memory[0x205C] == 0xFF


@pytest.mark.parametrize("region,change", [("program-high", 0x24000), ("program-mid", 0)])
def test_valid_donor_cannot_leave_stale_program_crc(monkeypatch, tmp_path, region, change):
    image = _valid_image()
    monitor = _Monitor(image, bu.FLASH_REGIONS[region])
    monkeypatch.setattr(bu, "_bsl", lambda _args: monitor)
    donor = bytearray(image)
    donor[change] ^= 1
    path = tmp_path / "source.bin"
    path.write_bytes(bu.cks.correct_checksums(donor)[0])
    plan = bsl_service.create_flash_plan("fake", region, path, "28f200", "upper", fix_checksums=True)
    log = []
    assert bsl_service.flash_arm(plan, log.append, backup_dir=tmp_path) == 1
    assert any("outside the selected region" in message for message in log)
    assert monitor.erased == []


def test_program_low_correction_uses_retained_bytes_and_only_writes_its_sector(monkeypatch, tmp_path):
    donor = _valid_image()
    monitor = _Monitor(donor, bu.FLASH_REGIONS["program-low"])
    monitor.memory[0x20000] ^= 1
    expected = bu.cks.correct_checksums(bu._swap_block_order(monitor.memory))[0]
    monkeypatch.setattr(bu, "_bsl", lambda _args: monitor)
    path = tmp_path / "source.bin"
    path.write_bytes(donor)
    plan = bsl_service.create_flash_plan("fake", "program-low", path, "28f200", "upper", fix_checksums=True)
    assert bsl_service.flash_arm(plan, print, backup_dir=tmp_path) == 0
    assert monitor.erased == [0x2000]
    assert monitor.memory == bu._swap_block_order(expected)


@pytest.mark.parametrize("region,offset", [
    ("all", 0x6350), ("program-low", 0x6350), ("tune", 0x14000), ("boot", 0x4000)])
def test_unavailable_or_invalid_enabled_checksum_blocks_preview(tmp_path, region, offset):
    bad = bytearray(_valid_image())
    bad[offset] ^= 1
    path = tmp_path / "source.bin"
    path.write_bytes(bad)
    plan = bsl_service.create_flash_plan("fake", region, path, "28f200", "upper")
    assert bsl_service.flash_dry_run(plan, print) == 1
    forced = bsl_service.create_flash_plan("fake", region, path, "28f200", "upper", force=True)
    assert bsl_service.flash_dry_run(forced, print) == 0
