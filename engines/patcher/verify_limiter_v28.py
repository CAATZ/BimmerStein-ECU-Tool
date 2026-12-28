"""Clocked SS1v2 MAP sampling across CC7, including the actual release vector."""

from .verify_knock_guard import _run


def map_image(gate, image):
    # Test configuration. Rear O2 bank 1 as a 0–200 kPa MAP input.
    data = bytearray(image)
    data[0x173E0] = 2
    data[0x173EE:0x173F0] = (0xFA96).to_bytes(2, "little")
    data[0x173F8:0x173FC] = bytes(2) + (20000).to_bytes(2, "little")
    tuned = gate.checksum.correct_checksums(data, correct_program=True)[0]
    return gate._bind_image(tuned, "SS1v2")


def sample(gate, image, delay, *, adc=512, phase=0, prior=0):
    """Offset the T1 compare by delay CPU states from the T3 underflow."""
    e = gate._emu(image, dpp0=4)
    e.reg.dpp[:] = [4, 5, 0, 3]
    e.reg.cp, e.reg.sp, e.reg.r[0] = 0xFC00, 0xFBF0, 0xFA34
    e.interrupts.enabled = False
    _run(e, 0x206C8, 0x206E8)
    assert e.read(0xFD22) & 0x2600 == 0x2200
    record = 0xFC82 + 4 * ((phase - 1) % 6)
    mask = 0x6A if phase % 2 else 0x95
    e.write_byte(0xFA80, phase)
    e.write_byte(0xFA5E, mask)
    e.write_byte(0xD801, 0xA0)
    for address, value in (
        (0xFF04, 0), (0xFD02, 1), (0xFAA0, 0x5300), (0xFFC4, 0x80),
        (0xFE40, 5000), (0xD836, record + 2), (0xD834, prior),
        (0xFA96, adc), (0xFF86, 0x72), (0xFF62, 0x5F),
    ):
        e.write(address, value)
    e.interrupts.enabled = True
    e.reg.psw.unpack(0x0800)
    e.cpu.csp, e.cpu.ip = 0, 0xE000
    # One T3 tick takes eight states, one T1 tick takes 64.
    e.write(0xFE52, 0)
    e.write(0xFE8E, (delay + 8 + 63) // 64)
    e.write(0xFF54, 0xC000)
    e.write(0xFF50, 0x4340)
    e.cpu._advance_state_times((-delay - 8) % 64)
    e.write(0xFE42, 0)
    e.write(0xFF42, 0xC0)
    e.cpu._advance_state_times(8)
    assert e.interrupts.service_pending()
    for _ in range(500):
        if e.cpu.pc == 0xE000:
            break
        e.cpu.step()
    assert not e.reset_count and e.cpu.pc == 0xE000
    assert (e.reg.cp, e.reg.sp, e.reg.r[0]) == (0xFC00, 0xFBF0, 0xFA34)
    assert [row[1] for row in e.interrupts.entries] == ["T3", "CC7"]
    assert e.read(record) == 5000 and e.read(0xFE40) == 0
    assert e.read_byte(0xFF04) == mask and e.read_byte(0xFAAE) == 1
    assert e.read(0xFAAA) == e.read(0xE806)
    return e


def verify(gate, image):
    tuned = map_image(gate, image)
    # Before the lookup, inside each live R5 window and after interpolation.
    for delay in (80, 96, 98, 172, 176, 240):
        for prior in (0, 0x100):
            e = sample(gate, tuned, delay, prior=prior)
            assert e.read(0xE806) == 10009, (delay, prior, e.read(0xE806))
            assert e.read_byte(0xD838) == (32 if prior else 0)
