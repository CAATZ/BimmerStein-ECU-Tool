"""Runtime bounds for imported progressive settings, through native CC6."""

from . import patch_ms41, verify_launch_v20, verify_launch_v25, verify_patch_ram


# width, maximum, stored curve count, distance below hard limit, omissions/17.
# The scalar settings may arrive from a checksum-valid imported tune.
CASES = (
    (1, 6, 6, 1, 6),
    (0, 6, 6, 1, 0),
    (1, 6, 6, 2, 0),
    (17, 6, 6, 1, 0),
    (255, 6, 6, 1, 0),
    (1, 0, 6, 1, 0),
    (1, 17, 6, 1, 0),
    (1, 255, 6, 1, 0),
    (1, 1, 6, 1, 0),
    (1, 16, 17, 1, 0),
    (1, 16, 255, 1, 0),
    (1, 1, 1, 1, 1),
    (16, 16, 1, 16, 1),
    (16, 16, 16, 1, 16),
    (1, 6, 0, 1, 0),
)


def configured(gate, image, cut, launch, width, maximum, stored, distance):
    owner, prefix = (launch, "LC") if launch else (cut, "CUT")
    values = dict(CUTSW=255 if launch else 0, CUTRPM=125, CUT_HYST=0,
                  LC_SW=0, LC_CUTTYPE=1, LC_MAXRPM=125, LC_HYST=0,
                  LC_ARMSPEED=5, LC_MAXSPEED=30, LC_MINTPS=128,
                  **{prefix + "_PROGRESSIVE_RANGE": width, prefix + "_PROGRESSIVE_MAX": maximum})
    data = bytearray(image)
    for patch in (cut, launch) if launch else (cut,):
        for key, address in patch["cave"]["cals"].items():
            if key in values:
                data[address] = values[key]
    start = owner["cave"]["progressive_curve"]
    data[start:start + 16] = bytes(16)
    data[start + distance - 1] = stored
    candidate = gate._bind_image(gate.checksum.correct_checksums(data)[0], gate._bound_variant(image))
    e, _ = gate._native_fuel_fixture(lambda _: candidate, {})
    e.write_byte(0xD801, 255)
    verify_patch_ram._control(gate, e, cut["target"])
    if launch:
        verify_launch_v25._speed(gate, e, gate._bound_variant(candidate), 0, 192)
    e.interrupts.enabled = True
    assert e.read(0xD82E) == 0
    return candidate, e


def verify(gate, family, image, cut, launch):
    assert cut["version"] in ("V31", "V32", "V33")
    assert launch is None or launch["version"] == f"V{int(cut['version'][1:]) - 3}"
    assert all(patch_ms41.is_applied(image, p) for p in (cut, launch) if p)
    for width, maximum, stored, distance, expected in CASES:
        tuned, e = configured(gate, image, cut, launch, width, maximum, stored, distance)
        counts = [0] * 6
        for i in range(17):
            phase = i % 6
            omitted = verify_launch_v20._charge(gate, family, e, tuned, 125 - distance, phase)
            counts[phase] += omitted
            assert bool(e.read_byte(0xD802) & 32) == omitted
            assert bool(e.read_byte(0xD82F) & (1 << phase)) == omitted
        assert sum(counts) == expected, (family, bool(launch), width, maximum, stored, distance, counts)
        assert e.read_byte(0xD82E) == 0
        # Invalid partial settings never disable hard cut or its release.
        assert verify_launch_v20._charge(gate, family, e, tuned, 125, 0)
        assert e.read_byte(0xD801) & 3 == (2 if launch else 1)
        assert not verify_launch_v20._charge(gate, family, e, tuned, 100, 0)
        assert e.read_byte(0xD801) & 3 == 0
    print(f"[PASS] {family} {cut['version']} {'paired' if launch else 'standalone'} runtime progressive bounds ({len(CASES)} cases)")
