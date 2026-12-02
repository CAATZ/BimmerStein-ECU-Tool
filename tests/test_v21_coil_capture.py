"""The CC7 bookkeeping must preserve the native capture bank as well as the foreground."""
import os
from pathlib import Path

import pytest


@pytest.mark.parametrize("family", ("MS41.0", "MS41.1", "MS41.2", "MS41.3"))
def test_v21_cc7_preserves_capture_bank(family):
    if not all(Path(os.environ.get(key, "__missing__")).is_dir()
               for key in ("MS41EMU_ROOT", "MS41_TEST_DATA_ROOT")):
        pytest.skip("canonical emulator and exact private reference images required")
    from engines.patcher import v21_coil, verify_ms412_emulator as gate

    stock = gate._cut_reference(family)
    variant = gate._bound_variant(stock)
    suffix = "" if family == "MS41.3" else "_ms41" + family[-1]
    raw, _ = gate.patch_ms41.build(stock, ["ignition_cut_v21" + suffix], allow_deprecated=True)
    current = gate._bind_image(raw, variant)
    hook = v21_coil.LAYOUT[family][2]
    record = v21_coil.LAYOUT[family][5]
    service = gate._WATCHDOG_LAYOUTS[variant][4]

    for phase in range(6):
        for prior_omission in (False, True):
            outputs = []
            for image in (stock, current):
                emu = gate._emu(image, dpp0=4)
                emu.reg.dpp[:] = [4, 5, 0, 3]
                emu.reg.sp = 0xFBF0
                emu.reg.psw.unpack(0x0800)
                emu.interrupts.enabled = True
                emu.write_byte(0xFA80, phase)
                emu.write_byte(0xFA5E, 0x95 if phase % 2 == 0 else 0x6A)
                emu.write(record + 24, 0xAB)
                emu.write(0xFD02, 0)
                emu.write(0xFE40, 5000)
                address = record + 4 * ((phase - 1) % 6)
                emu.write(0xD836, address + 2)
                emu.write(0xD834, 0x0100 if prior_omission else 0)
                bank = []
                def capture(pc, _):
                    if pc == hook:
                        bank.append(emu.reg.cp)
                emu.cpu.set_trace(capture)
                emu.write(0xFF86, 0x70)
                emu.interrupts.schedule_irq("CC7", after=1)
                result = emu.run_from(service, stop_at=service + 4, max_steps=350)
                assert result.exit_reason == "stop_at" and len(bank) == 1
                assert emu.read(address) == 5000 and emu.read(0xFE40) == 0
                assert emu.reg.sp == 0xFBF0 and not emu.reset_count
                outputs.append(tuple(emu.read(bank[0] + 2*i) for i in range(3)))
                if image is current:
                    assert emu.read_byte(0xD838) == ((1 << ((phase - 1) % 6)) if prior_omission else 0)
            assert outputs[0] == outputs[1], (family, phase, prior_omission, outputs)
