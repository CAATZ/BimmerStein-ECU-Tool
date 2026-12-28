"""Shared 1406464 / SHINDE1 Door Magic V4, retaining V3's hooks and RAM."""
from .door_magic_v3 import BODY, PENDING, STUB, _assemble


def assemble():
    # Stock 026CA4 / 026CA8 save the active list (0090..0119) first.
    # The auxiliary OBD writer consumes its slot map and snapshots F547
    # and the freeze-frame state into the checked record at 0146..01B3.
    return _assemble(fault_writers=(0x0266B8, 0x02691A))
