"""Static installation and exact-image V26 / Launch V23 emulator controls."""

import json
import os
from pathlib import Path

import pytest

import checksum
import patch_service
from engines.patcher import build_v26, patch_ms41, verify_limiter_v25, verify_limiter_v26


@pytest.fixture(scope="module", params=tuple(reversed(build_v26.LAYOUTS)))
def installed(request):
    if not all(os.environ.get(k) and Path(os.environ[k]).is_dir()
               for k in ("MS41EMU_ROOT", "MS41_TEST_DATA_ROOT")):
        pytest.skip("Exact private images and canonical emulator required")
    from engines.patcher import verify_ms412_emulator as gate

    family = request.param
    raw = gate._cut_reference(family)
    cut, launch = build_v26.descriptors(family, raw)
    for patch in (cut, launch):
        name = Path(patch_ms41.PATCH_DIR) / (patch["id"] + ".json")
        assert json.loads(name.read_text()) == patch
    # Loading the catalog also binds the retired native hook anchors.
    cut, launch = [gate.PATCHES[p["id"]] for p in (cut, launch)]
    image = patch_ms41.build(raw, [cut["id"], launch["id"]], allow_deprecated=True)[0]
    assert all(checksum.checksum_status(image)[key] for key in ("boot", "program", "cal"))
    yield gate, family, raw, gate._bind_image(image, gate._bound_variant(raw)), cut, launch
    gate._ADMISSION_EMULATORS.clear()


def test_program_delta(installed):
    gate, family, raw, image, cut, launch = installed
    v25, v22 = [gate.PATCHES[p["supersedes"][-1]] for p in (cut, launch)]
    assert v25["deprecated"] and v22["deprecated"]
    assert launch["requires"] == [cut["id"]]
    assert all(patch_ms41.is_applied(image, p) for p in (cut, launch))
    assert not any(patch_ms41.is_applied(image, p) for p in (v25, v22))
    for previous, new in ((v25, cut), (v22, launch)):
        assert previous["cave"]["cals"] == new["cave"]["cals"]
        assert previous["cave"]["splices"] == new["cave"]["splices"]

    # Only the shared fuel calculation and the Launch revision word change.
    layout = build_v26.operands(family)
    start = layout["base"] ^ 0x4000
    timing = layout["timing"] ^ 0x4000
    prior = patch_ms41.build(raw, [v25["id"], v22["id"]], allow_deprecated=True)[0]
    assert image[timing:timing + 190] == prior[timing:timing + 190]
    old_code, new_code = [
        {e["off"]: bytes.fromhex(e["data"]) for p in pair for e in p["edits"]}
        for pair in ((v25, v22), (cut, launch))
    ]
    assert old_code.keys() == new_code.keys()
    assert len(old_code[start]) == 672 and len(new_code[start]) == 690
    assert layout["timing"] - layout["base"] - len(new_code[start]) == 14
    marker, = [a for a in old_code if a != start and old_code[a] != new_code[a]]
    assert old_code[marker][-2:] == bytes.fromhex("2216")
    assert new_code[marker] == old_code[marker][:-2] + bytes.fromhex("2317")

    _verify_retired_splices(gate, image, cut)


def _verify_retired_splices(gate, image, cut):
    # V24 is the last release that owned the 19 scheduler splices.
    suffix = cut["id"].removeprefix(cut["family_id"])
    v24 = gate.PATCHES["ignition_cut_v24" + suffix]
    retired = {s["off"] for s in v24["cave"]["splices"]} - {s["off"] for s in cut["cave"]["splices"]}
    assert len(retired) == 19
    for edit in v24["edits"]:
        offset = edit["off"]
        if offset in retired:
            fragment = bytes.fromhex(edit["data"])
            assert image[offset:offset + len(fragment)] == bytes.fromhex(edit["expect"])
            mixed = bytearray(image)
            mixed[offset:offset + len(fragment)] = fragment
            assert not patch_ms41.is_applied(mixed, cut)


def test_native_injection(installed):
    verify_limiter_v26.verify_native_injection(installed)


def test_launch_priority(installed):
    verify_limiter_v26.verify_launch_priority(installed)


def test_both_timing_events(installed):
    verify_limiter_v25.verify_both_timing_events(installed)


@pytest.mark.parametrize("paired", [False, True], ids=["standalone", "launch"])
def test_knock_windows(installed, paired):
    _verify_knock_windows(installed, paired, historical=True)


def _verify_knock_windows(installed, paired, *, historical=False):
    from engines.patcher import verify_v20_knock as knock

    gate, family, raw, image, cut, launch = installed
    if not paired:
        if historical:
            standalone = patch_ms41.build(raw, [cut["id"]], allow_deprecated=True)[0]
        else:
            standalone = patch_service.build_image(raw, [cut["id"]])[0]
        image = gate._bind_image(standalone, gate._bound_variant(raw))
    assert patch_ms41.is_applied(image, cut)
    assert patch_ms41.is_applied(image, launch) == paired
    layout = cut["cave"]["knock_layout"]
    suffix = cut["id"].removeprefix(cut["family_id"])
    # Call the vector probes directly. The historical dispatcher selects
    # CC6 collisions only on V21 and looks for the older Launch companion.
    knock._publication_abi(gate, family, image, raw, layout)
    old_ids = [cut["supersedes"][-1]]
    if paired:
        # Launch can advance independently of its shared engine.
        old_ids.append(next(pid for pid in reversed(launch["supersedes"])
                            if old_ids[0] in gate.PATCHES[pid].get("requires", ())))
    previous = patch_ms41.build(raw, old_ids, allow_deprecated=True)[0]
    previous = gate._bind_image(previous, gate._bound_variant(raw))
    baseline = knock._cc6_windows(gate, family, previous, raw, layout, suffix, paired)
    current = knock._cc6_windows(gate, family, image, raw, layout, suffix, paired)
    histories = {}
    for (case, observed, stock), (control, before, _) in zip(current, baseline, strict=True):
        assert case == control
        # V30 changes only the coincident edge. Pin each measured
        # path in CPU states, keeping the other edge and both samples exact.
        if cut["version"] == "V30":
            delay = 0 if case[3] else 4 if case[0] == "CC6 permitted" and case[4] else -4
            (at, level), *rest = before.window
            before = before._replace(window=[(at + delay, level), *rest])
        knock._match_window(family, case, observed, before)
        assert [level for _, level in observed.window] == [level for _, level in stock.window]
        assert (observed.vectors, observed.raw, observed.snapshot) == (stock.vectors, stock.raw, stock.snapshot)
        key = case[1], case[3]  # RPM, actual charge omission asserted by _capture
        histories[key] = histories.get(key, 0) + 1
    assert histories == {(rpm, omitted): 6 for rpm in (4000, 6816) for omitted in (False, True)}
    gate._collect_executed_opcodes()
