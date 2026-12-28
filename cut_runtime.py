"""Installed cut-patch RAM ABI and AlphaN load-publication probes.

These probes select an address layout, not full-ROM integrity. Native RAM
contents, including an A0-looking byte at E847, are not patch identities.
"""

from functools import lru_cache

from engines.patcher.patch_ms41 import load_patches


# SS1v2 V28 retains the V27 fuel, charge and RAM ABI. The recorder checks
# exact CC7 operands separately. Keep the same live probes and Launch V25 ABI.
PERCENT_CUT_REVISIONS = ("V33", "V32", "V31", "V30", "V29", "V27", "V26", "V25")
_PERCENT_LAUNCH = {
    "V30": ("V33", b"\x30\x1e"),
    "V29": ("V32", b"\x29\x1d"),
    "V28": ("V31", b"\x28\x1c"),
    "V27": ("V30", b"\x27\x1b"),
    "V26": ("V29", b"\x26\x1a"),
    "V25": ("V27", b"\x25\x19"),
    "V24": ("V27", b"\x24\x18"),
    "V23": ("V26", b"\x23\x17"),
    "V22": ("V25", b"\x22\x16"),
}


def cut_state_address(revision):
    return 0xD801 if revision in ("V28", "V16", "V17", "V18", "V19", "V20", "V21", "V22", "V23", "V24", *PERCENT_CUT_REVISIONS) else 0xE847


def cut_program_state_probe(patch_id, *, length=16):
    """A short code window containing the descriptor's marker operand."""
    patch = load_patches().get(patch_id)
    if patch is None:
        return None
    cave = patch["cave"]
    base = cave["charge_event"] ^ 0x4000 if "charge_event" in cave else cave["base"]
    body = next(bytes.fromhex(edit["data"]) for edit in patch["edits"]
                if edit["off"] == base)
    index = body.index(cut_state_address(patch["version"]).to_bytes(2, "little"))
    start = max(0, index - 2)
    return (base + start) ^ 0x4000, body[start:start + length]


def _program_blocks(offset, body):
    """Split a descriptor edit at READ_MEM and CPU/file bank boundaries."""
    while body:
        size = min(len(body), 247, 0x4000 - (offset & 0x3FFF))
        yield offset ^ 0x4000, body[:size]
        offset += size
        body = body[size:]


def _code_prefix(edits, offset):
    # V20's common charge/fuel wrappers have several entry points in one edit.
    for start, data in edits.items():
        if start <= offset < start + len(data):
            index = offset - start
            return data[index:index + 16]
    raise ValueError(f"patch code entry {offset:#x} has no descriptor payload")


@lru_cache(maxsize=None)
def cut_runtime_probes(ecu_id):
    """Known revision profiles derived from the canonical patch descriptors."""
    suffix = {"1429861": "_ms410", "1437806": "_ms411",
              "1406464": "_ms412", "SHINDE1": ""}.get(ecu_id)
    if suffix is None:
        return ()
    patches = load_patches()
    profiles = []
    for revision in (*PERCENT_CUT_REVISIONS, "V24", "V23", "V22", "V21", "V20", "V19", "V18", "V17", "V16", "V15", "V14", "V13", "V12", "V11", "V10", "V9"):
        patch = patches.get("ignition_cut_" + revision.lower() + suffix)
        if patch is None:
            continue
        edits = {edit["off"]: bytes.fromhex(edit["data"])
                 for edit in patch["edits"]}
        cave = patch["cave"]
        splices = cave.get("splices") or [
            {"off": cave["splice_off"], "base": cave["base"]}]
        probes = []
        # Both charge hooks, the request owner, and their code prefixes. The
        # gate prefix includes the state-address operand, distinguishing V16.
        for splice in splices[:3]:
            probes.append((splice["off"] ^ 0x4000, edits[splice["off"]]))
            probes.append((splice["base"] ^ 0x4000, _code_prefix(edits, splice["base"])))
        if "charge_event" in cave:
            # Include the dispatch after the marker check so a damaged V29
            # rank table cannot fall back to the older charge ABI.
            probes.append(cut_program_state_probe(patch["id"], length=22))
        if revision in ("V29", "V30", "V31", "V32", "V33"):
            # These revisions share the charge entry. Include the inactive
            # branch of the extension to distinguish the corrected engine.
            soft, = (e for e in patch["edits"] if e.get("name", "").endswith("_progressive"))
            probes.append((soft["off"] ^ 0x4000, bytes.fromhex(soft["data"])[:28]))
            ranks, = (e for e in patch["edits"] if e.get("name", "").endswith("_ranks"))
            probes.append((ranks["off"] ^ 0x4000, bytes.fromhex(ranks["data"])))
            if revision in ("V31", "V32", "V33"):
                guard, = (e for e in patch["edits"] if e.get("name", "").endswith("_progressive_guard"))
                probes.append((guard["off"] ^ 0x4000, bytes.fromhex(guard["data"])))
                # The V31 and V32 charge code is identical. Check the timing
                # selector on both profiles to reject damaged or mixed code.
                offset = cave["retard_entries"]["state_body"]
                probes.extend(_program_blocks(offset, edits[offset]))
        if revision == "V33":
            guard = cave["coolant_guard"]
            probes.append((guard["hook"], edits[guard["hook"] ^ 0x4000]))
            for address in (guard["init"], cave["charge_event"]):
                offset = address ^ 0x4000
                probes.extend(_program_blocks(offset, edits[offset]))
        if revision in PERCENT_CUT_REVISIONS:
            hook = cave["fuel_correction"]["hook"]
            probes.append((hook, edits[hook ^ 0x4000]))
            # Check the source mask and Launch fuel branch as well as the shared hook.
            source = cave["fuel_correction"]["entry"] + 0x38
            probes.append((source, _code_prefix(edits, source ^ 0x4000)))
        profiles.append((revision, tuple(dict.fromkeys(probes))))
    return tuple(profiles)


def detect_cut_runtime(ds2, ecu_id):
    """Return V25 through V33 (percentage fuel, including V28 on the V27 ABI), V16 (D801 through V24), legacy, or None.

    Historical minor revisions can share these short prefixes. They are all
    labeled legacy rather than claiming an exact minor-revision identity.
    """
    return _cut_abi(_detect_runtime(ds2, cut_runtime_probes(str(ecu_id))))


def _cut_abi(revision):
    if revision in (None, *PERCENT_CUT_REVISIONS):
        return revision
    return "V16" if revision in ("V16", "V17", "V18", "V19", "V20", "V21", "V22", "V23", "V24") else "legacy"


@lru_cache(maxsize=None)
def launch_runtime_probes(ecu_id):
    """Launch activation hooks and code, independent of the shared cut owner.

    Checking the marker operand also separates relocated V16 state from the
    historical E847 layout. Calibration values and RAM contents are not proof
    that a Launch patch is installed.
    """
    suffix = {"1429861": "_ms410", "1437806": "_ms411",
              "1406464": "_ms412", "SHINDE1": ""}.get(ecu_id)
    if suffix is None:
        return ()
    patches = load_patches()
    profiles = []
    for revision in (*_PERCENT_LAUNCH, "V21", "V20", "V19", "V18", "V17", "V16", "V15", "V14", "V13", "V12", "V11", "V10", "V9", "V8", "V7"):
        patch_id = "launch_control_" + revision.lower() + suffix
        patch = patches.get(patch_id)
        if patch is None:
            continue
        edits = {edit["off"]: bytes.fromhex(edit["data"])
                 for edit in patch["edits"]}
        cave = patch["cave"]
        splices = cave.get("splices") or [
            {"off": cave["splice_off"], "base": cave["base"]}]
        probes = []
        for splice in splices:
            probes.append((splice["off"] ^ 0x4000, edits[splice["off"]]))
            probes.append((splice["base"] ^ 0x4000, _code_prefix(edits, splice["base"])))
        # V20 onward shares the same first 16 bytes. Include the first
        # differing initializer so a damaged V26 marker cannot match V20.
        width = 30 if revision in ("V20", "V21", *_PERCENT_LAUNCH) else 16
        probes.append(cut_program_state_probe(patch_id, length=width))
        if revision in _PERCENT_LAUNCH:
            if revision in ("V29", "V30"):
                probes.extend(_program_blocks(cave["base"], edits[cave["base"]]))
            # The Launch entry points are unchanged. Probe its new version word.
            marker = _PERCENT_LAUNCH[revision][1]
            address = next(off + len(data) - len(marker) for off, data in edits.items()
                           if data.endswith(marker))
            probes.append((address ^ 0x4000, marker))
        profiles.append((revision, tuple(dict.fromkeys(probes))))
    return tuple(profiles)


def detect_launch_runtime(ds2, ecu_id):
    """Return the compatible cut ABI for Launch, or None.

    Callers must compare this result with detect_cut_runtime before exposing
    shared Launch channels. Neither probe establishes complete-ROM integrity.
    """
    revision = _detect_runtime(ds2, launch_runtime_probes(str(ecu_id)))
    return _PERCENT_LAUNCH[revision][0] if revision in _PERCENT_LAUNCH else _cut_abi(revision)


@lru_cache(maxsize=1)
def _alphan_failsafe_probes():
    patches = load_patches()
    profiles = []
    for pid in ("alphan_failsafe", "alphan_failsafe_v3"):
        patch = patches[pid]
        probes = []
        # Try short, modified hooks first to avoid reading entire caves on
        # a stock ECU. Read every descriptor byte before admitting a revision.
        edits = sorted(patch["edits"], key=lambda e: (e["expect"] == e["data"], len(e["data"])))
        for edit in (*edits, *patch.get("match_anchors", ())):
            offset = edit["off"]
            payload = bytes.fromhex(edit["data"])
            probes.extend(_program_blocks(offset, payload))
        profiles.append((patch["version"], tuple(probes)))
    return tuple(profiles)


def detect_alphan_failsafe_runtime(ds2, ecu_id):
    """Return the complete V4 or V3 revision, or None for unknown/mixed code."""
    if str(ecu_id) != "SHINDE1":
        return None
    return _detect_runtime(ds2, _alphan_failsafe_probes())


def _detect_runtime(ds2, profiles):
    reads = {}
    for revision, probes in profiles:
        for address, expected in probes:
            key = address, len(expected)
            if key not in reads:
                raw = bytes(ds2.read_mem(*key))
                if len(raw) != len(expected):
                    raise ValueError(f"short patch-program read {len(raw)}/{len(expected)}")
                reads[key] = raw
            if reads[key] != expected:
                break
        else:
            return revision
    return None
