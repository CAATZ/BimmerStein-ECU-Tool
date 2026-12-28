"""Uncapped fuel regression on V33/V30 with explicit V27/V28 and Launch V25 controls."""

import json
import os
from pathlib import Path

import pytest

import checksum
import patch_service
from engines.patcher import (
    build_launch_v25, build_v27, build_v28, build_v29, build_v30, build_v31, build_v32, build_v33, patch_ms41,
    verify_limiter_v25, verify_limiter_v26, verify_limiter_v27,
)
from tests.test_limiter_v26 import _verify_knock_windows, _verify_retired_splices


@pytest.fixture(scope="module", params=tuple(reversed(build_v27.LAYOUTS)))
def installed(request):
    if not all(os.environ.get(k) and Path(os.environ[k]).is_dir()
               for k in ("MS41EMU_ROOT", "MS41_TEST_DATA_ROOT")):
        pytest.skip("Exact private images and canonical emulator required")
    from engines.patcher import verify_ms412_emulator as gate

    family = request.param
    raw = gate._cut_reference(family)
    cut, prior = build_v27.descriptors(family, raw)
    previous, current = build_launch_v25.descriptors(family, raw)
    assert previous == prior and prior["deprecated"]
    if family == "MS41.3":
        cut, = build_v28.descriptors(family, raw)
    interim = build_v29.descriptors(family, raw)
    prior_current = build_v30.descriptors(family, raw)
    guarded = build_v31.descriptors(family, raw)
    validated = build_v32.descriptors(family, raw)
    new, launch = build_v33.descriptors(family, raw)
    for patch in (cut, current, *interim, *prior_current, *guarded, *validated, new, launch):
        path = Path(patch_ms41.PATCH_DIR) / (patch["id"] + ".json")
        assert json.loads(path.read_text(encoding="utf-8")) == patch
        if not patch.get("deprecated"):
            assert gate.ADMISSION_REGISTRY[patch["id"]] == "limiter-v33"
    cut = gate.PATCHES[new["id"]]
    launch = gate.PATCHES[launch["id"]]
    image = patch_service.build_image(raw, [cut["id"], launch["id"]])[0]
    assert all(checksum.checksum_status(image)[key] for key in ("boot", "program", "cal"))
    yield gate, family, raw, gate._bind_image(image, gate._bound_variant(raw)), cut, launch
    gate._ADMISSION_EMULATORS.clear()


def test_program_delta(installed):
    gate, family, raw, image, cut, launch = installed
    assert (cut["version"], launch["version"]) == ("V33", "V30")
    assert launch["requires"] == [cut["id"]]
    for patch in (cut, launch):
        assert patch_ms41.is_applied(image, patch)
        expected = list(gate.PATCHES[patch["supersedes"][-1]]["cave"]["splices"])
        if patch is cut:
            guard = patch["cave"]["coolant_guard"]
            expected.append(dict(off=guard["hook"] ^ 0x4000, base=guard["sample"] ^ 0x4000, op="calls"))
        assert patch["cave"]["splices"] == expected
    cut, launch = (gate.PATCHES[pid] for pid in build_v29.predecessors(family))
    image = patch_ms41.build(raw, [cut["id"], launch["id"]], allow_deprecated=True)[0]
    if cut["version"] == "V28":
        assert launch["requires"] == [cut["id"]]
        cut = gate.PATCHES["ignition_cut_v27"]  # Preserve the V26→V27 delta check.
    current = launch
    launch = gate.PATCHES[current["supersedes"][-1]]
    assert launch["superseded_by"] == current["id"]
    assert current["cave"]["splices"] == launch["cave"]["splices"]
    assert current["cave"]["cals"] == {**launch["cave"]["cals"], "LC_RELEASE": launch["cave"]["cals"]["LC_FUEL_REL"] + 1}
    assert patch_ms41.is_applied(image, current)
    image = gate._bind_image(patch_ms41.build(raw, [cut["id"], launch["id"]], allow_deprecated=True)[0],
                             gate._bound_variant(raw))
    previous = [gate.PATCHES[p["supersedes"][-1]] for p in (cut, launch)]
    assert [p["version"] for p in previous] == ["V26", "V23"]
    assert launch["requires"] == [cut["id"]]
    for old, new in zip(previous, (cut, launch)):
        assert old["deprecated"] and old["superseded_by"] == new["id"]
        assert old["cave"]["cals"] == new["cave"]["cals"]
        assert old["cave"]["splices"] == new["cave"]["splices"]
        assert patch_ms41.is_applied(image, new) and not patch_ms41.is_applied(image, old)
    layout = build_v27.operands(family)
    start, timing = (layout[k] ^ 0x4000 for k in ("base", "timing"))
    old_code, new_code = [
        {e["off"]: bytes.fromhex(e["data"]) for p in pair for e in p["edits"]}
        for pair in (previous, (cut, launch))
    ]
    assert old_code.keys() == new_code.keys()
    assert len(old_code[start]) == 690 and len(new_code[start]) == 558
    assert image[start + 558:timing] == b"\xff" * 146
    marker, = [a for a in old_code if a != start and old_code[a] != new_code[a]]
    assert old_code[marker][-2:] == bytes.fromhex("2317")
    assert new_code[marker] == old_code[marker][:-2] + bytes.fromhex("2418")
    _verify_retired_splices(gate, image, cut)


def test_standalone(installed):
    gate, family, raw, _, cut, _ = installed
    image = patch_service.build_image(raw, [cut["id"]])[0]
    image = gate._bind_image(image, gate._bound_variant(raw))
    verify_limiter_v27.verify_standalone((gate, family, raw, image, cut, None))


def test_native_injection(installed):
    verify_limiter_v27.verify_native_injection(installed)


def test_launch_priority(installed):
    verify_limiter_v26.verify_launch_priority(installed)


def test_both_timing_events(installed):
    verify_limiter_v25.verify_both_timing_events(installed)


@pytest.mark.parametrize("paired", [False, True], ids=["standalone", "launch"])
def test_knock_windows(installed, paired):
    _verify_knock_windows(installed, paired)


@pytest.mark.parametrize("paired", [False, True], ids=["standalone", "launch"])
def test_crank_capture_and_recovery(installed, paired):
    from tests.test_fixed_ipw_firmware import _cam_crank_trace, _check_reacquisition, _capture_pair

    gate, family, raw, image, cut, _ = installed
    stock = gate._bind_image(raw, gate._bound_variant(raw))
    if not paired:
        image = gate._bind_image(patch_service.build_image(raw, [cut["id"]])[0], gate._bound_variant(raw))
    # Both installed variants use the original primary injector path.
    primary = 0x41B6 if family == "MS41.0" else 0x4238
    # Adversarial spacing of just one T1 tick can overwrite even stock's
    # capture register. Compare that case separately from a running wheel.
    assert _capture_pair(gate, family, image, primary) == _capture_pair(gate, family, stock, primary)
    for candidate in (stock, image):
        assert _capture_pair(gate, family, candidate) == ([0, 1], 20)
        _check_reacquisition(gate, family, candidate)
    for width, phase in ((1696, 0), (520, 0), (520, 63)):
        assert _cam_crank_trace(gate, image, family, width, phase) == _cam_crank_trace(
            gate, stock, family, width, phase)


@pytest.mark.parametrize("switch_release", [False, True], ids=["throttle", "switch"])
def test_launch_spark_handoff(installed, switch_release):
    from engines.patcher import verify_limiter_waveform as wave, verify_launch_v20 as launch

    gate, family, raw, _, cut, lc = installed
    image = bytearray(wave._image(gate, family, int(cut["version"][1:]), True, 4000, 20))
    assert patch_ms41.is_applied(image, cut) and patch_ms41.is_applied(image, lc)
    if switch_release:
        settings = lc["cave"]["cals"]
        image[settings["LC_SW"]] = 1
        image[settings["LC_CLUTCHPOL"]] = 1  # active low, starts asserted
        image[settings["LC_RELEASE"]] = 0
    cals = cut["cave"]["cals"]
    image[cals["CUTSW"]] = 0
    image[cals["CUTRPM"]] = 128
    image[cals["CUT_FUEL_PCT"]:cals["CUT_FUEL_PCT"] + 2] = (3277).to_bytes(2, "little")
    image = gate._bind_image(checksum.correct_checksums(image, correct_program=True)[0], gate._bound_variant(raw))
    e = wave._warm(gate, image, family, 4000, 500, 100, 128, True)
    p = wave.fuel.LAYOUTS[family]
    # +20% Launch (Q12 rounds down here), -20% standalone, native release.
    for rpm_bin, source, width in ((125, 2, 599), (130, 1, 400), (125, 0, 500)):
        if source == 1:
            if switch_release:
                e.write(0xFD50 if family == "MS41.0" else 0xFD60, 0x200)
            else:
                e.write_byte(0xE8D0, 0)
            gate._call_native(e, gate._NATIVE_FUEL_LAYOUTS[gate._bound_variant(image)][2])
            assert not e.read_byte(gate._launch_latch(image)) & 64
            assert e.read_byte(0xD80C) == 0xA1
        assert launch._charge(gate, family, e, image, rpm_bin) == bool(source)
        assert e.read_byte(0xD801) & 3 == source
        e.write(p["flags"], 0x1004)
        for addr in p["banks"]:
            e.write(addr, 500)
        wave.fuel._run(e, p["hook"], p["end"])
        assert [e.read(addr) for addr in p["timers"]] == [width + 100] * 2
        assert e.read_byte(0xD80C) == (0xA1 if source else 0xA0)
