"""Directed wheel replays. The shorter limiter group covers individual fuel calculations."""

import os
from pathlib import Path

import pytest

from engines.patcher.verify_limiter_waveform import replay


@pytest.fixture(name="gate")
def waveform_gate():
    if not all(os.environ.get(k) and Path(os.environ[k]).is_dir()
               for k in ("MS41EMU_ROOT", "MS41_TEST_DATA_ROOT")):
        pytest.skip("Exact private images and canonical emulator required")
    from engines.patcher import verify_ms412_emulator

    yield verify_ms412_emulator
    verify_ms412_emulator._ADMISSION_EMULATORS.clear()


@pytest.mark.parametrize("launch", [False, True])
def test_ss1v2_entry_and_release(gate, launch):
    before = replay(gate, revision=25, launch=launch)
    assert before["rewrites"] > 0 and before["gap"] < 0 and before["longest_ms"] > 50
    after = replay(gate, revision=26, launch=launch)
    assert after["sources"] == [2 if launch else 1, 0]
    assert after["rewrites"] == 0 and after["gap"] > 0 and after["longest_ms"] < 17


def test_ss1v2_catch_up(gate):
    demand = dict(rpm=4384, width=2247, latency=200, trim=160, pct=80, fast=True)
    before = replay(gate, revision=25, **demand)
    assert before["rewrites"] > 0 and before["gap"] < 0 and before["longest_ms"] > 48
    after = replay(gate, revision=26, **demand)
    assert after["rewrites"] == 0 and after["gap"] > 0 and after["longest_ms"] < 21.34


@pytest.mark.parametrize("rpm, width, latency, trim, max_ms", [
    (4768, 2247, 200, 160, 20.4),
    (5504, 2157, 104, 128, 17.8),
    (6304, 1670, 104, 128, 15.5),
])
def test_1437806_catch_up(gate, rpm, width, latency, trim, max_ms):
    # This ROM's native phase table can move a compare into the preceding segment.
    result = replay(gate, "MS41.1", revision=26, rpm=rpm, width=width, latency=latency,
                    trim=trim, pct=80, fast=True)
    assert result["rewrites"] == 0 and result["gap"] > 0 and result["longest_ms"] < max_ms
