"""V33/V30 calibration, migration and installed CC6 arbitration."""

import pytest

import checksum
import cut_runtime
import patch_service as service
from engines.patcher import build_v29, patch_ms41 as pm, verify_launch_v20, verify_launch_v25
from ms41 import MS41ECU
from tests.conftest import ref
from tests.test_limiter_v27_interrupts import gate as gate


FAMILIES = ("MS41.0", "MS41.1", "MS41.2", "MS41.3")


def _ids(family):
    suffix = "" if family == "MS41.3" else "_ms41" + family[-1]
    return "ignition_cut_v33" + suffix, "launch_control_v30" + suffix


def test_all_progressive_settings_and_start_positions():
    ranks = [0, 6, 14, 1, 7, 12, 2, 8, 15, 3, 9, 13, 4, 10, 11, 5, 16]
    assert list(build_v29.RANKS) == ranks
    for k in range(1, 17):
        for width in range(17):
            expected = [max(1, int(k * j / width + 0.5)) for j in range(width, 0, -1)]
            assert pm.progressive_curve(width, k) == bytes(expected + [0] * (16 - width))
        for start in range(17):
            events = [ranks[(start + i + 1) % 17] < k for i in range(102)]
            assert [sum(events[p::6]) for p in range(6)] == [k] * 6
    for width, peak in ((17, 1), (0, 0), (1, 17)):
        with pytest.raises(pm.PatchError):
            pm.progressive_curve(width, peak)


@pytest.mark.parametrize("family", FAMILIES)
def test_linked_upgrade_and_runtime_identity(family):
    stock = ref(family)
    cut, launch = _ids(family)
    patches = pm.load_patches()
    old_cut, old_launch = build_v29.predecessors(family)
    old = bytearray(pm.build(stock, [old_cut, old_launch], allow_deprecated=True)[0])
    old[patches[old_launch]["cave"]["cals"]["LC_RELEASE"]] = 0
    for pid, key, q12 in ((old_cut, "CUT", 819), (old_launch, "LC", 7373)):
        addr = patches[pid]["cave"]["cals"][key + "_FUEL_PCT"]
        old[addr:addr + 2] = q12.to_bytes(2, "little")
    old = bytes(checksum.correct_verified_checksums(old)[0])
    preview = {row["patch_id"]: row for row in service.editable_parameters(old)}
    current = service.build_image(old, [cut])[0]
    assert current == service.build_image(old, [launch, cut])[0]
    assert current == service.build_image(current, [cut, launch])[0]
    assert all(checksum.checksum_status(current)[k] for k in ("boot", "program", "cal"))
    for pid in (cut, launch):
        assert pm.is_applied(current, patches[pid])
        assert not preview[pid].get("fuel_upgrade_notice") and not preview[pid].get("previous_ipw")
        for key, addr in patches[pid]["cave"]["cals"].items():
            if "_PROGRESSIVE_" not in key:
                width = 2 if key.endswith("_FUEL_PCT") else 1
                assert current[addr:addr+width] == old[addr:addr+width]
        offset, curve = pm.progressive_payload(current, patches[pid])
        assert not any(curve) and current[offset:offset + len(curve)] == curve
    ecu = ("1429861", "1437806", "1406464", "SHINDE1")[FAMILIES.index(family)]

    class Image:
        def read_mem(self, address, length):
            return bytes(current[(address + i) ^ 0x4000] for i in range(length))

    assert cut_runtime.detect_cut_runtime(Image(), ecu) == "V33"
    assert cut_runtime.detect_launch_runtime(Image(), ecu) == "V33"
    # Live probes identify the program. A good calibration cannot rescue a
    # damaged rank permutation or a partial Launch marker.
    good = current
    rank = build_v29.layout(family)[2] ^ 0x4000
    current = bytearray(good)
    current[rank + 16] ^= 1
    assert cut_runtime.detect_cut_runtime(Image(), ecu) is None
    assert not pm.is_applied(current, patches[cut])
    marker, signature = dict(cut_runtime.launch_runtime_probes(ecu))["V30"][-1]
    assert signature == bytes.fromhex("301e")
    current = bytearray(good)
    current[marker ^ 0x4000] ^= 1
    assert cut_runtime.detect_launch_runtime(Image(), ecu) is None
    assert not pm.is_applied(current, patches[launch])
    current = good
    with pytest.raises(pm.PatchError):
        service.revert_patch(current, cut)
    current = service.revert_patch(current, launch)
    assert current[0x11A60] == 0 and pm.is_applied(current, patches[cut])
    assert cut_runtime.detect_launch_runtime(Image(), ecu) is None
    assert pm.is_absent(service.revert_patch(current, cut), patches[cut])
    with pytest.raises(pm.PatchError):
        pm.build(stock, [old_cut, launch], allow_deprecated=True)


@pytest.mark.parametrize("family", FAMILIES)
def test_independent_curve_round_trip(family):
    cut, launch = _ids(family)
    patches = pm.load_patches()
    source = pm.build(ref(family), [cut, launch])[0]
    for pid, key, addr, limit in ((cut, "CUT", 0x11A50, "CUTRPM"), (launch, "LC", 0x11A61, "LC_MAXRPM")):
        width, peak = key + "_PROGRESSIVE_RANGE", key + "_PROGRESSIVE_MAX"
        other = 0x11A61 if key == "CUT" else 0x11A50
        changes = {width: "192", peak: "11", limit: "4000"}
        if key == "LC":
            changes["LC_CUTTYPE"] = "ignition"
        result = service.apply_parameter_changes(source, pid, changes)[0]
        assert result[addr:addr + 16] == bytes([11, 9, 7, 6, 4, 2]) + bytes(10)
        assert result[other:other + 16] == source[other:other + 16]
        assert result[0x11A60] == 0 and pm.is_applied(result, patches[pid])
        assert pm.build(result, [pid])[0] == result
        tune = MS41ECU.tune_from_full(result)
        assert tune[0x5A50:0x5A75] == result[0x11A50:0x11A75]
        assert MS41ECU.tune_into_full(source, tune) == result
        off = service.apply_parameter_changes(result, pid, {width: "0"})[0]
        assert not any(off[addr:addr + 16]) and off[patches[pid]["cave"]["cals"][peak]] == 11
        assert service.apply_parameter_changes(off, pid, {width: "192"})[0] == result
        with pytest.raises(pm.PatchError):
            service.apply_parameter_changes(result, pid, {peak: "17"})
        source = result


def test_unknown_curve_space_and_explicit_repair():
    cut = "ignition_cut_v33"
    stock = bytearray(ref("MS41.3"))
    stock[0x11A55] = 7
    with pytest.raises(pm.PatchError, match="already in use"):
        pm.build(stock, [cut])
    damaged = bytearray(pm.build(ref("MS41.3"), [cut])[0])
    damaged[0x11A55] = 7
    damaged = bytes(checksum.correct_verified_checksums(damaged)[0])
    group = next(g for g in service.editable_parameters(damaged) if g["patch_id"] == cut)
    assert any("Curve mismatch" in p["description"] for p in group["parameters"])
    assert "Curve mismatch" in service.parameter_feedback(group["parameters"])["CUT_PROGRESSIVE_RANGE"]
    other = service.apply_parameter_changes(damaged, cut, {"CUTRPM": "4000"})[0]
    assert other[0x11A55] == 7
    repaired, report = service.apply_parameter_changes(other, cut, {"CUT_PROGRESSIVE_RANGE": "0"})
    assert repaired[0x11A50:0x11A61] == bytes(17)
    assert [row["label"] for row in report["changes"]] == ["Progressive cut curve"]
    with pytest.raises(pm.PatchError, match="already set"):
        service.apply_parameter_changes(repaired, cut, {"CUT_PROGRESSIVE_RANGE": "0"})
    fixed = service.apply_parameter_changes(other, cut, {"CUT_PROGRESSIVE_RANGE": "32"})[0]
    assert fixed[0x11A50:0x11A60] == bytes([6]) + bytes(15)


@pytest.mark.parametrize("family", FAMILIES)
def test_import_pre_progressive_tune_and_edit_one_owner(family):
    raw = ref(family)
    cut, lc = _ids(family)
    current = pm.build(raw, [cut, lc])[0]
    old = bytearray(pm.build(raw, build_v29.predecessors(family), allow_deprecated=True)[0])
    patches = pm.load_patches()
    for pid, prefix, limit in ((cut, "CUT", "CUTRPM"), (lc, "LC", "LC_MAXRPM")):
        cals = patches[pid]["cave"]["cals"]
        old[cals[limit]] = 213 if pid == cut else 125
        old[cals["CUTSW" if pid == cut else "LC_SW"]] = 0
        if pid == lc:
            for key, val in dict(LC_CUTTYPE=1, LC_ARMSPEED=5, LC_MAXSPEED=30).items():
                old[cals[key]] = val
    tune = MS41ECU.tune_from_full(checksum.correct_verified_checksums(old)[0])
    image = bytes(checksum.correct_verified_checksums(MS41ECU.tune_into_full(current, tune))[0])
    assert image[0x11A50:0x11A75] == b"\xff" * 37
    groups = {g["patch_id"]: g for g in service.editable_parameters(image)}
    for pid, prefix, limit in ((cut, "CUT", "CUTRPM"), (lc, "LC", "LC_MAXRPM")):
        width, peak = prefix + "_PROGRESSIVE_RANGE", prefix + "_PROGRESSIVE_MAX"
        specs = {p["id"]: p for p in groups[pid]["parameters"]}
        assert [specs[k]["current"] for k in (width, peak)] == ["0", "6"]
        assert not specs[width].get("curve_mismatch")
        unrelated = service.apply_parameter_changes(image, pid, {limit: "6912"})[0]
        assert unrelated[0x11A50:0x11A75] == image[0x11A50:0x11A75]
        for edit, expected in (({width: "32"}, (1, 6)), ({peak: "12"}, (0, 12))):
            changed = service.apply_parameter_changes(unrelated, pid, edit)[0]
            cals = patches[pid]["cave"]["cals"]
            assert tuple(changed[cals[k]] for k in (width, peak)) == expected
            start, curve = pm.progressive_payload(changed, patches[pid])
            assert changed[start:start+len(curve)] == curve
            assert pm.progressive_erased(changed, patches[lc if pid == cut else cut])
            assert checksum.verify_checksum(bytearray(changed))[0]


@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize("revision", (29, 30, 31, 32))
def test_progressive_predecessor_migrates_without_resetting_either_curve(family, revision):
    raw = ref(family)
    cut, lc = _ids(family)
    patches = pm.load_patches()
    suffix = "" if family == "MS41.3" else "_ms41" + family[-1]
    prior = [f"ignition_cut_v{revision}{suffix}", f"launch_control_v{revision - 3}{suffix}"]
    old = bytearray(pm.build(raw, prior, allow_deprecated=True)[0])
    for pid, prefix, width, peak in ((prior[0], "CUT", 7, 3), (prior[1], "LC", 13, 11)):
        cals = patches[pid]["cave"]["cals"]
        old[cals[prefix + "_PROGRESSIVE_RANGE"]] = width
        old[cals[prefix + "_PROGRESSIVE_MAX"]] = peak
        start, curve = pm.progressive_payload(old, patches[pid])
        old[start:start + len(curve)] = curve
    old = bytes(checksum.correct_verified_checksums(old)[0])
    new = service.build_image(old, [cut])[0]
    assert all(pm.is_applied(new, patches[pid]) for pid in (cut, lc))
    assert MS41ECU.tune_from_full(new) == MS41ECU.tune_from_full(old)
    ecu = ("1429861", "1437806", "1406464", "SHINDE1")[FAMILIES.index(family)]

    class Image:
        def read_mem(self, address, length):
            return bytes(old[(address + i) ^ 0x4000] for i in range(length))

    assert cut_runtime.detect_cut_runtime(Image(), ecu) == f"V{revision}"
    assert cut_runtime.detect_launch_runtime(Image(), ecu) == f"V{revision}"


def test_inactive_progressive_range_cannot_block_disabling_spark():
    cut, lc = _ids("MS41.3")
    source = pm.build(ref("MS41.3"), [cut, lc])[0]
    for pid, switch, threshold, width in (
        (cut, "CUTSW", "CUTRPM", "CUT_PROGRESSIVE_RANGE"),
        (lc, "LC_SW", "LC_MAXRPM", "LC_PROGRESSIVE_RANGE"),
    ):
        settings = {switch: "off", threshold: "512", width: "512"}
        if pid == lc:
            settings.update(LC_CUTTYPE="ignition", LC_ARMSPEED="5", LC_MAXSPEED="30")
        disabled = service.apply_parameter_changes(source, pid, settings)[0]
        with pytest.raises(pm.PatchError, match=width):
            service.apply_parameter_changes(disabled, pid, {switch: "always"})
        enabled = service.apply_parameter_changes(disabled, pid, {switch: "always", threshold: "4000"})[0]
        assert pm.is_applied(enabled, pm.load_patches()[pid])


@pytest.mark.parametrize("family", FAMILIES)
def test_lower_spark_limit_wins_and_cursor_survives_exits(gate, family):
    raw = gate._cut_reference(family)
    variant = gate._bound_variant(raw)
    cut, lc = (gate.PATCHES[k] for k in _ids(family))
    base = pm.build(raw, [cut["id"], lc["id"]])[0]
    for solo, launch, width, peak in ((125, 125, 1, 1), (130, 125, 1, 16),
                                      (125, 130, 0, 0), (125, 130, 1, 1)):
        data = bytearray(base)
        values = dict(CUTSW=0, CUTRPM=solo, CUT_HYST=0, LC_SW=0, LC_CUTTYPE=1,
                      LC_MAXRPM=launch, LC_HYST=0, LC_ARMSPEED=5, LC_MAXSPEED=30, LC_MINTPS=128,
                      CUT_PROGRESSIVE_RANGE=width, CUT_PROGRESSIVE_MAX=1,
                      LC_PROGRESSIVE_RANGE=16, LC_PROGRESSIVE_MAX=16)
        for patch in (cut, lc):
            for name, addr in patch["cave"]["cals"].items():
                if name in values:
                    data[addr] = values[name]
            start, curve = pm.progressive_payload(data, patch)
            data[start:start + len(curve)] = curve
        image = gate._bind_image(checksum.correct_checksums(data)[0], variant)
        e, _ = gate._native_fuel_fixture(lambda _: image, {})
        verify_launch_v25._speed(gate, e, variant, 0, 192)
        assert e.read_byte(0xD802) & 64
        e.interrupts.enabled = True
        cursor = 0
        e.write(0xD82E, 0xFF00)
        for i, rpm in enumerate([124, 100, 124, 125, 100] + [124] * 17):
            if rpm == 124 and peak:
                cursor = (cursor + 1) % 17
            want = rpm == 125 or (rpm == 124 and build_v29.RANKS[cursor] < peak)
            assert verify_launch_v20._charge(gate, family, e, image, rpm, i % 6) == want
            assert e.read_byte(0xD82E) == cursor
            assert bool(e.read_byte(0xD801) & 3) == (rpm == 125)
            assert bool(e.read_byte(0xD82F) & (1 << (i % 6))) == (want and rpm < 125)
        gate._collect_executed_opcodes()
