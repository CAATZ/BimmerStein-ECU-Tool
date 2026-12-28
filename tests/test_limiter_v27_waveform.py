"""Check the installed limiter against native injection at equal demand."""

import pytest

from engines.patcher.verify_limiter_waveform import replay
from tests.test_limiter_v26_waveform import waveform_gate as waveform_gate


@pytest.mark.parametrize("family", ["MS41.0", "MS41.1", "MS41.2", "MS41.3"])
def test_uncapped_entry_release(gate, family):
    # This deliberately overdrives the injectors. Compare actual P2 activity
    # against the native program given the same sequence of fuel requests.
    result = replay(gate, family, revision=33, pct=50)
    assert result["sources"] == [1, 0]
    assert set(result["demand"]) == {2157, 3235}
    assert result["demand"][-1] == 2157
    native = replay(gate, family, native_demand=result["demand"])
    assert result["stores"] == native["stores"]
    assert 0 < result["rewrites"] <= native["rewrites"]
    assert result["longest_ms"] <= native["longest_ms"] + 0.01


def test_launch_entry_release(gate):
    result = replay(gate, revision=33, launch=True, width=1200, pct=20)
    assert result["sources"] == [2, 0]
    assert set(result["demand"]) == {1200, 1439}
    assert result["demand"][-1] == 1200
    assert result["rewrites"] == 0 and result["gap"] > 0
