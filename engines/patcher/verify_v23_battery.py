"""Exercise the native battery average with a terminal ADC or ADC-error interrupt."""
import argparse
from hashlib import sha256
from pathlib import Path


# ADC startup, T3 ADD of AN5, foreground publication, published byte, ready-bit ack.
LAYOUTS = {
    "1429861": (0x2634E, 0x2FC18, 0x30650, 0xFB47, 0x322F2),
    "1437806": (0x2891E, 0x3E706, 0x3C596, 0xFC9D, 0x3EFB2),
    "1406464": (0x286A8, 0x3CBA4, 0x3AA9E, 0xFC9D, 0x3D46A),
    "SS1v2":   (0x286A8, 0x3CBA4, 0x3AA9E, 0xFC9D, 0x3D46A),
}


def _sample_windows(gate, image, variant, raw_samples, requests):
    startup, add, publish, voltage, acknowledge = LAYOUTS[variant]
    emu = gate._emu(image, dpp0=4)
    emu.reg.cp = 0xFA20
    emu.write_byte(0xFAB6, 1)
    emu.write(0xE000, 0x00CC)  # Foreground NOP for interrupt delivery and return.
    gate._call_native(emu, startup)
    assert emu.read_byte(0xFAB6) == 8
    assert (emu.read(0xFF62), emu.read(0xFF98), emu.read(0xFF9A)) == (0x5F, 0x7F, 0x66)
    emu.reg.psw.unpack(0x0800)
    emu.interrupts.enabled = True
    emu.write_byte(0xFAB5, 137)  # Previously completed average in a running ECU.
    emu.write_byte(voltage, 137)
    completed = []

    for sample_number, sample in enumerate(raw_samples, 1):
        # Supply a tagged AN5 sample in the native scan buffer. This test
        # controls the onset of recovery; it does not model its physical cause.
        emu.write(0xFA9C, 0x5000 | sample)
        event = requests.get(sample_number)
        entries = len(emu.interrupts.entries)
        if event:
            source, instruction_offset = event

            def inject_after(pc, _op):
                if pc == add + instruction_offset:
                    if source == "ADC":
                        emu.write(0xFECE, 0x0200)  # Exhausted PEC7 selects CPU service.
                    emu.interrupts.request(source)

            emu.cpu.set_trace(inject_after)
        emu.interrupts.request("T3")
        result = emu.run_from(0xE000, stop_at=0xE002, max_steps=500)
        emu.cpu.set_trace(None)
        assert result.exit_reason == "stop_at" and emu.reg.sp == 0xFC00 and emu.reg.cp == 0xFA20
        assert [row[1] for row in emu.interrupts.entries[entries:]] == (
            ["T3", source] if event else ["T3"])
        if event:
            assert (emu.read(0xFECE), emu.read(0xFDFE)) == (0x020B, 0xFA94)
        result = emu.run_from(publish, stop_at=publish + 8, max_steps=3)
        assert result.exit_reason == "stop_at" and emu.read_byte(voltage) == emu.read_byte(0xFAB5)
        if emu.read(0xFD00) & 8:
            completed.append((sample_number, emu.read_byte(voltage)))
            result = emu.run_from(acknowledge, stop_at=acknowledge + 4, max_steps=2)
            assert result.exit_reason == "stop_at" and not emu.read(0xFD00) & 8
        else:
            assert emu.read_byte(voltage) == (completed[-1][1] if completed else 137)
    return completed


def verify_v23_battery(gate, image, variant, *, corrected=True):
    """Compare normal publication, recovery at the eighth add, and a real voltage step."""
    # Normal 8-sample averages are identical on V22 and V23.
    assert _sample_windows(gate, image, variant, [545] * 8 + [557] * 8, {}) == [
        (8, 136), (16, 139)]
    for source in ("ADC", "ADE"):
        for raw, ordinary, erroneous in ((545, 136, 255), (557, 139, 5)):
            rows = _sample_windows(gate, image, variant, [raw] * 16, {8: (source, 0)})
            expected = [(8, ordinary), (16, ordinary)] if corrected else [(15, erroneous)]
            assert rows == expected, (variant, source, raw, rows, expected)
    if corrected:
        # Two recoveries within one window, then interruptions after the final
        # shift but before publication. R3 and FAB6 still belong to Timer 3.
        events = {2: ("ADE", 0), 5: ("ADC", 0), 8: ("ADC", 8), 16: ("ADE", 8)}
        rows = _sample_windows(gate, image, variant, [548] * 7 + [448] * 9, events)
        assert rows == [(8, 133), (16, 112)], (variant, rows)


if __name__ == "__main__":
    from engines.patcher import verify_ms412_emulator as gate

    parser = argparse.ArgumentParser(description="Verify staged MS41.3 V23 files in the emulator")
    parser.add_argument("images", nargs="+", type=Path)
    for path in parser.parse_args().images:
        image = gate._bind_image(path.read_bytes(), "SS1v2")
        assert gate.patch_ms41.is_applied(image, gate.PATCHES["ignition_cut_v23"])
        verify_v23_battery(gate, image, "SS1v2")
        print(f"[PASS] {path.name} {sha256(image).hexdigest()} V23 battery averaging")
