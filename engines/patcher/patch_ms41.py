#!/usr/bin/env python3
"""patch_ms41.py - compose MS41 firmware patches onto a stock base, collision-safe.

A patch library lives in patchlib/patches/*.json. Each patch declares byte `edits`
(offset + `expect` stock bytes + `data`), a `target` base version, `recompute` flags,
and optional `cave` usage. This tool stacks any subset onto a stock bin and GUARANTEES
no two patches overlap; checksums are recomputed from the final image.

  python patchlib/patch_ms41.py list
  python patchlib/patch_ms41.py show alphan_failsafe
  python patchlib/patch_ms41.py apply --base stock.bin --out built.bin \
        --patch amd_flash --patch softbsl_loader --patch alphan_failsafe [--dry-run]

Add a patch = drop a new <id>.json into patchlib/patches/. A descriptor may use
``targets`` when the exact same edits support multiple firmware versions, plus
``recompute_by_target`` for checksum gates that differ between those versions.
"""
import argparse
from bisect import bisect_left
import glob
import json
import os
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
# The repository root is two levels above this vendored patch engine.
FLASHER = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, FLASHER)
import checksum  # noqa: E402  (boot-CRC + cal recompute)
from ms41 import MS41ECU  # noqa: E402

PATCH_DIR = os.path.join(HERE, "patches")
FULL = 262144
AIF_FILE_RANGE = (0x5D07, 0x5F8B)

# base fingerprints: coarse "is this the right version" gate (edits' `expect` do the fine check)
FINGERPRINTS = {
    # MS41.3 has one program-side signature and two calibration-side markers. check_base handles
    # its (program AND (SS1 OR ABHISHEK)) rule explicitly below; requiring both calibration strings
    # would reject a valid custom tune that overwrote one of them.
    "MS41.3": [(0x39A9A, bytes.fromhex("9a116390"))],
    # MS41.0 = factory part 1429861. The part-number digit-runs live at 0x6025 (6 aligned copies);
    # MS41.3/.2 carry "1406464" at that same offset, so this cleanly discriminates the version.
    "MS41.0": [(0x6025, b"1429861")],
    # Factory MS41.1 reference (ECU-ID 1437806 / CAL-ID 60). Both markers are required so
    # alternate or hybrid .1 images remain fail-closed until their hook bytes are verified.
    "MS41.1": [(0x6025, b"1437806"), (0x1400E, b"60")],
    # Factory S52 firmware.  check_base additionally rejects the SS1v2 program/cal markers so
    # the common 1406464 part number cannot make an MS41.3 or hybrid image look like MS41.2.
    "MS41.2": [(0x6025, b"1406464"), (0x1400E, b"12")],
}


def patch_targets(patch):
    """Firmware versions accepted by a descriptor (legacy ``target`` remains supported)."""
    return tuple(patch.get("targets") or (patch["target"],))


def supports_target(patch, target):
    return target in patch_targets(patch)


def recompute_flags(patch, target):
    """Checksum work requested globally and specifically for the selected firmware target."""
    flags = set(patch.get("recompute", []))
    flags.update(patch.get("recompute_by_target", {}).get(target, []))
    if target == "MS41.3":
        flags.add("program")
    return flags


def load_patches():
    out = {}
    for p in sorted(glob.glob(os.path.join(PATCH_DIR, "*.json"))):
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        out[d["id"]] = d
    # AlphaN revisions moved several native hooks. An exact old cave must not
    # hide an additional live hook from another revision (including V2's late jump).
    alphan = [p for p in out.values() if p["id"].startswith("alphan_failsafe")]
    anchors = {(e["off"], e["expect"]) for p in alphan for e in p["edits"]
               if bytes.fromhex(e["expect"]).strip(b"\xff")}
    for p in alphan:
        owned = {e["off"] + i: b for e in p["edits"]
                 for i, b in enumerate(bytes.fromhex(e["data"]))}
        guards = []
        for offset, original_hex in sorted(anchors):
            original = bytes.fromhex(original_hex)
            if not all(offset + i in owned for i in range(len(original))):
                expected = bytes(owned.get(offset + i, b) for i, b in enumerate(original))
                guards.append({"off": offset, "expect": original_hex, "data": expected.hex()})
        if guards:
            p["match_anchors"] = guards
    _add_v21_hook_anchors(out)
    return out


def _unowned_native_bytes(native, patch):
    """Keep native code bytes outside this revision's edit ranges."""
    addresses = sorted(native)
    remaining = native.copy()
    for lo, hi in _ranges(patch):
        for address in addresses[bisect_left(addresses, lo):bisect_left(addresses, hi)]:
            remaining.pop(address, None)
    return remaining


def _add_v21_hook_anchors(patches):
    for target in FINGERPRINTS:
        cuts = [p for pid, p in patches.items()
                if pid.startswith("ignition_cut") and p["target"] == target]
        # Incorporate every archived V21 as well as today's build. Unowned
        # native hooks must still be stock even if an older cave matches.
        native = {}
        for patch in cuts:
            if patch["version"] not in ("V21", "V22", "V23", "V24", "V25", "V26", "V27", "V28", "V29", "V30", "V31", "V32", "V33"):
                continue
            for edit in patch["edits"]:
                original = bytes.fromhex(edit["expect"])
                if edit["data"] != edit["expect"] and original.strip(b"\xff"):
                    native.update(enumerate(original, edit["off"]))
        companions = [p for pid, p in patches.items()
                      if pid.startswith("launch_control") and p["target"] == target]
        for patch in cuts:
            remaining = _unowned_native_bytes(native, patch)
            # Historical Launch V12/V13 owned native timing hooks later moved
            # into Ignition Cut. A clean installation can have either feature set.
            for launch in companions:
                if patch["id"] in launch.get("requires", ()):
                    remaining = _unowned_native_bytes(remaining, launch)
            for start in sorted(a for a in remaining if a - 1 not in remaining):
                end = start + 1
                while end in remaining:
                    end += 1
                value = bytes(remaining[a] for a in range(start, end)).hex()
                patch.setdefault("match_anchors", []).append(
                    {"off": start, "expect": value, "data": value})


def _ranges(patch):
    """byte intervals (start, end_exclusive) a patch writes."""
    return [(e["off"], e["off"] + len(bytes.fromhex(e["data"]))) for e in patch["edits"]]


def _overlap(a, b):
    return not (a[1] <= b[0] or b[1] <= a[0])


def restore_exact_deprecated_aif_payloads(data, patches=None, patch_ids=None):
    """Restore exact deprecated patch bytes that occupy BMW's AIF array.

    Old Soft-BSL and CalGuard revisions used erased AIF space for code.  An
    identity graft can copy those exact bodies without their activation hooks.
    Match every candidate against the immutable input, then restore only the
    overlapping descriptor ``expect`` bytes.  Arbitrary AIF data is untouched.
    """
    library = load_patches() if patches is None else patches
    candidates = tuple(library) if patch_ids is None else tuple(patch_ids)
    original = bytes(data)
    replacements = {}
    replacement_owners = {}
    matched = []
    aif_lo, aif_hi = AIF_FILE_RANGE

    for patch_id in candidates:
        patch = library.get(patch_id)
        if patch is None:
            raise PatchError(f"no such patch: {patch_id}")
        if not patch.get("deprecated"):
            continue
        patch_matched = False
        for edit in patch.get("edits", ()):
            offset = int(edit["off"])
            expected = bytes.fromhex(edit["expect"])
            applied = bytes.fromhex(edit["data"])
            if len(expected) != len(applied):
                raise PatchError(
                    f"'{patch_id}' edit @0x{offset:05X} changes byte length")
            lo = max(offset, aif_lo)
            hi = min(offset + len(applied), aif_hi)
            if lo >= hi:
                continue
            rel_lo, rel_hi = lo - offset, hi - offset
            expected_slice = expected[rel_lo:rel_hi]
            applied_slice = applied[rel_lo:rel_hi]
            if applied_slice == expected_slice or original[lo:hi] != applied_slice:
                continue
            patch_matched = True
            for address, value in zip(range(lo, hi), expected_slice):
                prior = replacements.get(address)
                if prior is not None and prior != value:
                    owners = ", ".join((*replacement_owners[address], patch_id))
                    raise PatchError(
                        f"conflicting deprecated AIF preimages @0x{address:05X}: {owners}")
                replacements[address] = value
                replacement_owners.setdefault(address, []).append(patch_id)
        if patch_matched:
            matched.append(patch_id)

    out = bytearray(original)
    for address, value in replacements.items():
        out[address] = value
    return bytes(out), tuple(dict.fromkeys(matched))


def deprecated_aif_patch_state(data, patch):
    """Return applied/inactive/partial using stock-code hooks as activation owners.

    Erased cave preimages are not ownership anchors because current patches can
    legitimately reuse those bytes.  When every stock-code hook is unchanged,
    arbitrary AIF bytes are programming history rather than a partial patch.
    """
    if is_applied(data, patch):
        return "applied"

    aif_lo, aif_hi = AIF_FILE_RANGE
    owner_seen = False
    for edit in patch.get("edits", ()):
        offset = int(edit["off"])
        expected = bytes.fromhex(edit["expect"])
        applied = bytes.fromhex(edit["data"])
        if len(expected) != len(applied):
            return "partial"
        edit_hi = offset + len(applied)
        outside = ((offset, min(edit_hi, aif_lo)),
                   (max(offset, aif_hi), edit_hi))
        for lo, hi in outside:
            if lo >= hi:
                continue
            rel_lo, rel_hi = lo - offset, hi - offset
            expected_slice = expected[rel_lo:rel_hi]
            applied_slice = applied[rel_lo:rel_hi]
            if (expected_slice == applied_slice
                    or all(value == 0xFF for value in expected_slice)):
                continue
            owner_seen = True
            if bytes(data[lo:hi]) != expected_slice:
                return "partial"
    return "inactive" if owner_seen else "partial"


def _xfer(data, i=0):
    """decode an inter-segment transfer at data[i]: FA jmps / DA calls -> (op, CPU target)."""
    if i + 4 <= len(data) and data[i] in (0xFA, 0xDA):
        return data[i], (data[i + 1] << 16) | (data[i + 3] << 8) | data[i + 2]
    return None, None


def validate_splices(patch):
    """Precisely validate every declared splice against its cave entry point.

    Legacy descriptors declare one ``splice_off``/``base`` pair. Multi-hook patches such
    as Launch Control V3/V4 use ``cave.splices`` so every hook is checked rather than silently
    validating only the first one.
    """
    errs = []
    cave = patch.get("cave")
    if not cave:
        return errs
    specs = cave.get("splices") or [
        {"off": cave["splice_off"], "base": cave["base"]}
    ]
    for spec in specs:
        splice_off = int(spec["off"])
        cave_base = int(spec["base"])
        spl = next((e for e in patch["edits"] if e["off"] == splice_off), None)
        if not spl:
            errs.append(f"{patch['id']}: cave splice 0x{splice_off:05X} has no matching edit")
            continue
        sdata = bytes.fromhex(spl["data"])
        op, cpu = _xfer(sdata)
        if op is None:
            # INTRA-segment splice: jmpa (EA) / calla (CA) keeps the splice segment.
            if len(sdata) >= 4 and sdata[0] in (0xEA, 0xCA):
                seg = (splice_off ^ 0x4000) >> 16
                cpu = (seg << 16) | (sdata[3] << 8) | sdata[2]
            else:
                errs.append(
                    f"{patch['id']}: splice @0x{splice_off:05X} is not a jmps/calls/jmpa/calla")
                continue
        f = cpu ^ 0x4000
        if f != cave_base:
            errs.append(f"{patch['id']}: splice @0x{splice_off:05X} -> file 0x{f:05X}, "
                        f"but cave entry is 0x{cave_base:05X}  (A14-XOR / addressing bug!)")
    return errs


def scan_cave_intraseg(patch):
    """WARN: intra-segment absolute transfers (jmpa=EA / calla=CA) inside a cave payload.
    A cave lives in some code segment; an intra-seg jump keeps that segment, so if it targets
    code in ANOTHER segment (e.g. the dispatcher epilogue), it lands in the wrong place. Caves
    that return cross-segment must use jmps/calls (inter-seg) or jmpr (relative). This is the
    door_magic bug (a verbatim-copied jmpa in a seg-3 cave targeting a seg-2 epilogue)."""
    warns = []
    cave = patch.get("cave")
    if not cave:
        return warns
    caveseg = (cave["base"] ^ 0x4000) >> 16
    for e in patch["edits"]:
        if e["off"] != cave["base"]:
            continue
        data = bytes.fromhex(e["data"])
        for i in range(max(0, len(data) - 3)):
            if data[i] in (0xEA, 0xCA):
                off16 = (data[i + 3] << 8) | data[i + 2]
                opn = "jmpa" if data[i] == 0xEA else "calla"
                warns.append(f"{patch['id']} @0x{e['off']+i:05X}: {opn} 0x{off16:04X} INTRA-seg "
                             f"(stays in seg {caveseg}; if the real target is in another segment, "
                             f"use jmps/calls). Verify - or a data byte.")
    return warns


def _matches_loader_bank_marker(patch, offset, declared, actual):
    return (patch.get("id", "").startswith("softbsl_loader") and offset == 0x5FFC
            and declared in (b"\xa5\x5a\x42\xbd", b"\xa5\x5a\x54\xab")
            and actual in (b"\xa5\x5a\x42\xbd", b"\xa5\x5a\x54\xab"))


def is_applied(data, patch):
    """Match installed bytes, allowing either valid bank ID for a Soft-BSL loader."""
    for e in (*patch["edits"], *patch.get("match_anchors", ())):
        off = e["off"]; dat = bytes.fromhex(e["data"])
        actual = bytes(data[off:off + len(dat)])
        # Bank identity is metadata, not a loader revision. Check all four bytes;
        # missing/corrupt markers and every executable edit still fail closed.
        if _matches_loader_bank_marker(patch, off, dat, actual):
            continue
        if actual != dat:
            return False
    return True


def is_absent(data, patch):
    """True if every edit still contains the descriptor's pre-patch bytes."""
    return all(
        bytes(data[e["off"]:e["off"] + len(bytes.fromhex(e["expect"]))])
        == bytes.fromhex(e["expect"])
        for e in (*patch["edits"], *patch.get("match_anchors", ()))
    )


def _restore_edit_bytes(data, patch):
    restored = bytearray(data)
    for edit in patch["edits"]:
        start = edit["off"]
        original = bytes.fromhex(edit["expect"])
        restored[start:start + len(original)] = original
    return restored


def progressive_curve(width, peak):
    """Nearest seventeenth, ties up. Index zero is one bin below hard cut."""
    if not 0 <= width <= 16 or not 1 <= peak <= 16:
        raise PatchError("Invalid progressive cut range or maximum")
    return bytes(max(1, (2 * peak * j + width) // (2 * width))
                 for j in range(width, 0, -1)).ljust(16, bytes(1))


def progressive_erased(data, patch):
    """A pre-progressive tune has no settings or curve for this owner."""
    cave = patch.get("cave") or {}
    start = cave.get("progressive_curve")
    return (start is not None and data[start:start + 16] == b"\xff" * 16
            and all(data[a] == 255 for k, a in cave["cals"].items() if "_PROGRESSIVE_" in k))


def progressive_payload(data, patch):
    cave = patch["cave"]
    prefix = "CUT" if "CUTRPM" in cave["cals"] else "LC"
    width, peak = (data[cave["cals"][prefix + "_PROGRESSIVE_" + key]]
                   for key in ("RANGE", "MAX"))
    # Preserve V29 calibration layout. V30 bypasses index 17 in code.
    curve = progressive_curve(width, peak) + (bytes(1) if prefix == "CUT" else b"")
    return cave["progressive_curve"], curve


def _retained_progressive(data, patch):
    """Recognize complete curve/settings left after removing this feature."""
    try:
        start, curve = progressive_payload(data, patch)
    except PatchError:
        return False
    return data[start:start + len(curve)] == curve


def direct_upgrade_error(image, current, patches):
    """Accept a clean install, an intact current revision, or an exact migration."""
    release = (current.get("cave") or {}).get("cals", {}).get("LC_RELEASE")
    if release is not None and image[release] not in (0, 255) and not is_applied(image, current):
        return f"Launch release calibration space at 0x{release:05X} is already in use."
    cave = current.get("cave") or {}
    if "progressive_curve" in cave and not is_applied(image, current):
        start = cave["progressive_curve"]
        size = 17 if "CUTRPM" in cave["cals"] else 16
        fields = [image[a] for k, a in cave["cals"].items() if "_PROGRESSIVE_" in k]
        # An installed progressive predecessor already owns these bytes.
        # Let the editor diagnose or repair its curve after migration.
        owned = any((patches[pid].get("cave") or {}).get("progressive_curve") == start
                    and is_applied(image, patches[pid]) for pid in current["supersedes"])
        if not owned and any(x != 255 for x in [*image[start:start + size], *fields]):
            try:
                _, expected = progressive_payload(image, current)
            except PatchError:
                expected = None
            if image[start:start + size] != expected:
                return f"Progressive cut calibration space at 0x{start:05X} is already in use."
    if is_absent(image, current) or is_applied(image, current):
        return None
    for old_id in current["supersedes"]:
        old = patches[old_id]
        if is_applied(image, old):
            restored = _restore_edit_bytes(image, old)
            # Earlier Launch versions owned timing hooks now used by Ignition.
            # The composer also restores these exact dependents on upgrade.
            if not is_absent(restored, current):
                for dependent in patches.values():
                    if old_id in dependent.get("requires", ()) and is_applied(image, dependent):
                        restored = _restore_edit_bytes(restored, dependent)
            if is_absent(restored, current):
                return None
            return f"{current['title']} {current['version']} needs program space already in use."
    return f"Partial or unknown {current['title']} installation. Restore a known-good BIN."


def alphan_install_state(image, patches):
    """Return the fully matched revision ID, absent, or partial."""
    current = patches["alphan_failsafe"]
    for pid in (current["id"], *current["supersedes"]):
        if is_applied(image, patches[pid]):
            return pid
    return "absent" if is_absent(image, current) else "partial"


def alphan_upgrade_error(image, patches):
    current = patches["alphan_failsafe"]
    state = alphan_install_state(image, patches)
    if state == "partial":
        return "Partial or unknown AlphaN installation. Restore a complete BIN before upgrading."
    if state in current["supersedes"] and not is_absent(revert(image, patches[state]), current):
        return "AlphaN V4 needs additional program space that is already occupied."
    return None


def restore_missing_calguard_v5_body(data, patches):
    """Normalize only intact V5 boot + V11 with its exactly absent program body."""
    guard = patches.get("cal_guard_v5")
    loader = patches.get("softbsl_loader_v11")
    if not guard or not loader or not is_applied(data, loader):
        return bytes(data)
    boot = {**guard, "edits": [e for e in guard["edits"] if 0x4000 <= e["off"] < 0x6000]}
    program = {**guard, "edits": [e for e in guard["edits"] if e["off"] >= 0x6000]}
    if not boot["edits"] or not program["edits"]:
        return bytes(data)
    if not is_applied(data, boot) or not is_absent(data, program):
        return bytes(data)
    restored = bytearray(data)
    for edit in program["edits"]:
        payload = bytes.fromhex(edit["data"])
        restored[edit["off"]:edit["off"] + len(payload)] = payload
    return bytes(restored)


# File range of the SA1 / boot region (== DS2 addr 0x0000-0x1FFF via the XOR-0x4000 block
# swap; == PARAM1_FILE in the soft-BSL host). DS2 and the default soft-BSL flash leave it
# intact — it is written only by the hardware BSL or by soft-BSL with bootloader writes armed.
BOOT_FILE_LO = 0x4000
BOOT_FILE_HI = 0x6000


def needs_boot_write(patch):
    """True if any of the patch's edits land in the boot/SA1 region (file 0x4000-0x5FFF).
    Such a patch cannot be flashed by DS2 or by an un-armed soft-BSL write."""
    for e in patch["edits"]:
        lo = e["off"]; hi = lo + len(bytes.fromhex(e["data"]))
        if lo < BOOT_FILE_HI and hi > BOOT_FILE_LO:
            return True
    return False


def _correct_patch_checksums(data, flags):
    try:
        return checksum.correct_verified_checksums(data, correct_program="program" in flags)
    except ValueError as exc:
        raise PatchError(f"Patched ROM checksum verification failed: {exc}") from exc


def revert(data, patch):
    """Undo a single already-applied patch: restore each edit's pre-patch `expect` bytes.
    Raises PatchError if the patch isn't currently applied (nothing to safely undo — the
    `expect` bytes are only guaranteed correct as the patch's own immediate predecessor state).
    Recomputes the checksum classes declared by the descriptor. This matters on MS41.2, whose
    program checksum is enabled, and for SA1 hooks that change the always-on boot CRC."""
    if not is_applied(data, patch):
        raise PatchError(f"'{patch['id']}' is not currently applied to this base — nothing to remove")
    out = _restore_edit_bytes(data, patch)
    matches = [version for version in FINGERPRINTS if check_base(out, version) is None]
    target = matches[0] if len(matches) == 1 else (patch_targets(patch)[0]
                                                   if len(patch_targets(patch)) == 1 else None)
    flags = recompute_flags(patch, target) if target else set()
    if flags:
        out, _details = _correct_patch_checksums(out, flags)
    return bytes(out)


def check_base(data, target):
    if len(data) != FULL:
        return f"base is {len(data)} B, expected {FULL}"
    if target not in FINGERPRINTS:
        return f"unsupported patch target {target!r}"
    if target == "MS41.3":
        program_ok = bytes(data[0x39A9A:0x39A9E]) == bytes.fromhex("9a116390")
        cal_ok = (bytes(data[0x173BB:0x173BE]) == b"SS1"
                  or bytes(data[0x11F60:0x11F68]) == b"ABHISHEK")
        if not program_ok:
            return "exact MS41.3 program signature missing at 0x39A9A"
        if not cal_ok:
            return "neither MS41.3 calibration marker is present (SS1 @0x173BB / ABHISHEK @0x11F60)"
        return None
    for off, sig in FINGERPRINTS[target]:
        if data[off:off + len(sig)] != sig:
            return f"base fingerprint FAIL: {sig!r} not at 0x{off:05X} (not a {target} image?)"
    if target == "MS41.2":
        if bytes(data[0x39A9A:0x39A9E]) == bytes.fromhex("9a116390"):
            return "MS41.3 program signature is present; not a factory MS41.2 program"
        if (bytes(data[0x173BB:0x173BE]) == b"SS1"
                or bytes(data[0x11F60:0x11F68]) == b"ABHISHEK"):
            return "MS41.3 calibration marker is present; not a factory MS41.2 calibration"
    return None


def base_version(data):
    """Use the same complete program/calibration identity for browsing and composition."""
    if MS41ECU.check_hybrid(data):
        return None
    matches = [version for version in FINGERPRINTS if check_base(data, version) is None]
    return matches[0] if len(matches) == 1 else None


def cmd_list(patches, args):
    print(f"MS41 patch library ({len(patches)} patches):\n")
    for pid, p in patches.items():
        tot = sum(len(bytes.fromhex(e["data"])) for e in p["edits"])
        cave = f"  cave@0x{p['cave']['base']:05X}" if p.get("cave") else ""
        rc = ",".join(p.get("recompute", [])) or "none"
        target_text = "/".join(patch_targets(p))
        retired = "  DEPRECATED - removal only" if p.get("deprecated") else ""
        print(f"  {pid:18} [{target_text}]  {len(p['edits'])} edits/{tot}B  "
              f"recompute={rc}{cave}{retired}")
        print(f"       {p['title']} - {p['description'][:96]}")
    # pairwise collisions across the WHOLE library (informational)
    ids = list(patches)
    clashes = []
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            ra, rb = _ranges(patches[ids[i]]), _ranges(patches[ids[j]])
            if any(_overlap(a, b) for a in ra for b in rb):
                clashes.append((ids[i], ids[j]))
    print("\ncollisions (cannot be stacked together):")
    if clashes:
        for a, b in clashes:
            print(f"  [!] {a}  X  {b}")
    else:
        print("  none")


def cmd_show(patches, args):
    p = patches.get(args.id)
    if not p:
        sys.exit(f"no such patch: {args.id}")
    print(json.dumps({k: v for k, v in p.items() if k != "edits"}, indent=2))
    print("edits:")
    for e in p["edits"]:
        n = len(bytes.fromhex(e["data"]))
        print(f"  0x{e['off']:05X}  {n:4} B   expect {e['expect'][:16]}{'..' if len(e['expect'])>16 else ''}"
              f"  ->  {e['data'][:16]}{'..' if len(e['data'])>16 else ''}")


def cmd_validate(patches, args):
    sel = args.patch or [
        pid for pid, patch in patches.items() if not patch.get("deprecated")
    ]
    print("jump-target validation (precise splice->cave check):")
    errs = []
    for pid in sel:
        p = patches.get(pid)
        if not p:
            sys.exit(f"no such patch: {pid}")
        e = validate_splices(p)
        errs += e
        cave = p.get("cave")
        if not cave:
            print(f"  -- {pid:18} (no cave / no splice to check)")
        elif e:
            for x in e:
                print(f"  X  {x}")
        else:
            print(f"  OK {pid:18} splice @0x{cave['splice_off']:05X} -> cave 0x{cave['base']:05X}")
    iwarns = []
    for pid in sel:
        iwarns += scan_cave_intraseg(patches[pid])
    if iwarns:
        print("\nintra-segment transfer warnings (verify - jmpa/calla in a cave):")
        for w in iwarns:
            print(f"  ! {w}")
    print("\n" + ("FAIL - addressing bug(s) above" if errs else "all splices resolve correctly"))
    sys.exit(1 if errs else 0)


class PatchError(Exception):
    """A patch selection could not be composed (bad base, collision, expect mismatch, etc.)."""


def startup_wait_definition(patches):
    """Return CalGuard's shared startup component, outside the catalog."""
    return patches.get("cal_guard", {}).get("startup_wait")


def installed_calguard(data, patches):
    """Return the exact installed guard, preferring the current revision."""
    ids = ["cal_guard", *(pid for pid in patches if pid.startswith("cal_guard_v"))]
    return next((pid for pid in ids
                 if patches.get(pid) and is_applied(data, patches[pid])), None)


def startup_driver(data, patches):
    """Bind startup edits to a known Intel or AMD flash-driver signature."""
    driver = next(e for e in patches["amd_flash"]["edits"] if e["off"] == 0x423C)
    signature = bytes(data[0x423C:0x4244])
    if signature == bytes.fromhex(driver["expect"])[:8]:
        return "Intel"
    for patch_id in ("amd_flash", *patches["amd_flash"].get("supersedes", [])):
        prior = next(e for e in patches[patch_id]["edits"] if e["off"] == 0x423C)
        if signature == bytes.fromhex(prior["data"])[:8]:
            return "AMD"
    raise PatchError("unknown/unrecognized flash driver for CalGuard startup wait")


def with_startup_wait(data, patch_ids, patches):
    """Preserve installed CalGuard and resolve the flash driver on updates."""
    selected = list(patch_ids)
    if "cal_guard" not in selected and any(
            pid in selected for pid in ("softbsl_loader", "amd_flash")):
        normalized = restore_missing_calguard_v5_body(data, patches)
        if (is_applied(normalized, patches["cal_guard"])
                or ("softbsl_loader" in selected and patches.get("cal_guard_v5")
                    and is_applied(normalized, patches["cal_guard_v5"]))):
            selected.append("cal_guard")
    if not any(pid in selected for pid in ("softbsl_loader", "cal_guard", "amd_flash")):
        return selected
    if (startup_driver(data, patches) == "AMD" and "amd_flash" not in selected
            and not is_applied(data, patches["amd_flash"])):
        selected.append("amd_flash")
    return selected


_TIMING_ANGLES = {"CUT_MODE": "CUT_IGN_ANGLE", "LC_MODE": "LC_CUT_IGN_ANGLE",
                  "LC_FUEL_MODE": "LC_IGN_ANGLE"}


def _retained_timing(source, cals):
    """Recognize the separate V25/V22 timing controls left after code removal."""
    for mode, angle in _TIMING_ANGLES.items():
        if mode not in cals:
            continue
        if (source[cals[mode]] not in (0, 1, 255) or source[cals[angle]] > 127
                or not 1 <= source[cals[mode.replace("_MODE", "_REL")]] <= 64):
            return False
    return all(source[addr] in (0, 1) for name, addr in cals.items() if name.endswith("_TRANSITION"))


def initialize_calibration_defaults(data, patch, source, patches):
    defaults = patch.get("cal_defaults")
    if not defaults:
        return False
    prior_ids = patch.get("supersedes", ())
    if isinstance(prior_ids, str):
        prior_ids = (prior_ids,)
    prior_cals = [patches[pid].get("cave", {}).get("cals", {}) for pid in prior_ids
                  if pid in patches and is_applied(source, patches[pid])]
    changed = False
    current = patch.get("family_id") in ("ignition_cut_v26", "launch_control_v23",
                                          "ignition_cut_v27", "ignition_cut_v28", "ignition_cut_v29", "ignition_cut_v30", "ignition_cut_v31", "ignition_cut_v32", "ignition_cut_v33",
                                          "launch_control_v24", "launch_control_v25", "launch_control_v26", "launch_control_v27", "launch_control_v28", "launch_control_v29", "launch_control_v30")
    if current:
        cals = patch["cave"]["cals"]
        if cals in prior_cals:
            return False
        # Only a live installation owns these opt-in bytes. A detached
        # calibration or predecessor must never enable protection implicitly.
        legacy = dict(cals)
        for name in ("CUT_MAX_ECT", "LC_MAX_ECT"):
            if name in legacy:
                address = legacy.pop(name)
                changed |= data[address] != defaults[name]
                data[address] = defaults[name]
        if legacy in prior_cals:
            return changed
        previous = {k: a for k, a in legacy.items() if "_PROGRESSIVE_" not in k}
        if ("progressive_curve" in patch["cave"]
                and not (not prior_cals and _retained_progressive(source, patch))):
            for key in legacy.keys() - previous.keys():
                data[cals[key]] = defaults[key]
            start, curve = progressive_payload(data, patch)
            data[start:start + len(curve)] = curve
            changed = True
        if "LC_RELEASE" in previous and previous not in prior_cals:
            address = previous.pop("LC_RELEASE")
            if prior_cals or source[address] not in (0, 255):
                changed |= data[address] != defaults["LC_RELEASE"]
                data[address] = defaults["LC_RELEASE"]
        if previous in prior_cals:
            return changed
        if not prior_cals and _retained_timing(source, cals):
            # A fixed width can look like a Q12 percentage. Require both the separate
            # timing block and an exact 1% encoding before keeping a detached word.
            pct = next(key for key in defaults if key.endswith("_FUEL_PCT"))
            address = cals[pct]
            word = int.from_bytes(source[address:address + 2], "little")
            if any(word == (factor * 4096 + 50) // 100 for factor in range(20, 181)):
                return changed
            data[address:address + 2] = defaults[pct].to_bytes(2, "little")
            return True
    if current or patch.get("family_id") in ("ignition_cut_v25", "launch_control_v22"):
        # Only called for a new revision. A legacy zero is an enabled 0 ms
        # override. Neither it nor FFFF encodes a valid percentage.
        cals = patch["cave"]["cals"]
        for name, value in defaults.items():
            address = cals[name]
            if name.endswith("_FUEL_PCT"):
                data[address:address+2] = value.to_bytes(2, "little")
            elif name.endswith(("_MODE", "_TRANSITION")):
                mode = name.replace("_TRANSITION", "_MODE")
                angle = _TIMING_ANGLES[mode]
                old = next((cal[angle] for cal in prior_cals if angle in cal), None)
                enabled = old is not None and source[old] <= 63
                data[address] = 0 if enabled else value
                if name == mode:
                    data[cals[angle]] = source[old] if enabled else 63
            elif name.endswith("_REL"):
                data[address] = value
            elif current and not prior_cals and name.endswith("_RETARD_RANGE") and source[address] != 255:
                continue  # The range uses the same units before and after removal.
            elif not any(old.get(name) == address for old in prior_cals):
                data[address] = value
        return True
    for name, value in defaults.items():
        address = patch["cave"]["cals"][name]
        if data[address] == 0xFF and not any(cals.get(name) == address for cals in prior_cals):
            data[address] = value
            changed = True
    return changed


def retains_launch_settings(successor, old):
    """The builder and upgrade preview must agree on implicit Launch retention."""
    cals = successor["cave"]["cals"]
    return all(cals.get("LC_FUEL_PCT" if name == "LC_IPW" and "LC_FUEL_PCT" in cals else name)
               == address for name, address in old["cave"]["cals"].items())


def compatible_requirements(patch, required_id):
    """Exact alternative IDs explicitly verified for this dependency."""
    return patch.get("compatible_requires", {}).get(required_id, ())


def installable_requirements(patch, required_id, patches):
    """Return the default dependency and any currently installable alternatives."""
    return (required_id, *(pid for pid in compatible_requirements(patch, required_id)
                           if pid in patches and not patches[pid].get("deprecated")))


def build(base_data, patch_ids, patches=None, marker=None, *, allow_deprecated=False):
    """Compose the selected patches onto base_data (bytes); return (out_bytes, log_lines).

    Pure: no file I/O, no printing, no sys.exit. Raises PatchError on any rejection
    (unknown patch, unsupported target, bad base, unmet requires, conflict, byte collision,
    unresolved cave splice, or an expect-byte mismatch). Deprecated definitions are
    detection/removal fixtures and are rejected unless an internal test explicitly passes
    ``allow_deprecated=True``; that fixture-only escape also permits a deprecated
    descriptor whose historical defect is an invalid splice. marker (None/'B'/'T')
    sets the bank-ID byte @0x5FFC. Checksums are recomputed from the final image.
    """
    if patches is None:
        patches = load_patches()
    log = []

    for pid in patch_ids:
        if pid not in patches:
            raise PatchError(f"no such patch: {pid}")
    chosen = [patches[pid] for pid in patch_ids]
    deprecated = [p["id"] for p in chosen if p.get("deprecated")]
    if deprecated and not allow_deprecated:
        raise PatchError(
            "deprecated patch(es) are detection/removal-only and cannot be installed: "
            + ", ".join(deprecated))

    data = bytearray(base_data)
    if not chosen and marker is None:
        raise PatchError("no patches selected")
    # Identify the actual base first. Shared descriptors can then support .2 and .3 without
    # duplicating IDs, while a version-specific patch still fails closed on the wrong firmware.
    target = base_version(data)
    if target is None:
        reason = MS41ECU.check_hybrid(data) or "could not identify exactly one supported firmware version"
        raise PatchError(f"BASE REJECTED: {reason}")
    resolved = list(patch_ids)
    # Updating the shared ignition engine must retain an already installed
    # launch feature. Migrate only exact predecessors with identical existing
    # calibration addresses; relocated historical controls need explicit review.
    for successor in patches.values():
        if (successor.get("family_id") not in ("launch_control_v12", "launch_control_v14", "launch_control_v15", "launch_control_v16", "launch_control_v17", "launch_control_v18", "launch_control_v19", "launch_control_v20", "launch_control_v21", "launch_control_v22", "launch_control_v23", "launch_control_v24", "launch_control_v25", "launch_control_v26", "launch_control_v27", "launch_control_v28", "launch_control_v29", "launch_control_v30")
                or (successor.get("deprecated") and not allow_deprecated)
                or successor["id"] in resolved
                or not supports_target(successor, target)
                or not any(pid in resolved for req in successor.get("requires", ())
                           for pid in installable_requirements(successor, req, patches))):
            continue
        # V27 accepts two Launch revisions. Retain an installed V24 when
        # reapplying V27 alone. An engine upgrade selects only its current companion.
        if successor.get("family_id") == "launch_control_v25" and (
                is_applied(data, patches[successor["requires"][0]])
                or successor["supersedes"][-1] in resolved):
            continue
        if successor.get("family_id") == "launch_control_v24" and successor.get("deprecated"):
            continue
        if is_applied(data, successor):
            resolved.append(successor["id"])
            continue
        for old_id in successor.get("supersedes", []):
            old = patches[old_id]
            if is_applied(data, old) and retains_launch_settings(successor, old):
                resolved.append(successor["id"])
                break
    resolved = with_startup_wait(data, resolved, patches)
    for pid in resolved:
        if pid not in patch_ids:
            chosen.append(patches[pid])
            purpose = "installed launch successor" if pid.startswith("launch_control_") else "recovery dependency"
            log.append(f"selected {purpose}: {pid}")
    patch_ids = resolved
    delay = startup_wait_definition(patches)
    if delay and any(pid in patch_ids for pid in ("softbsl_loader", "cal_guard", "amd_flash")):
        if ("cal_guard" in patch_ids
                or (installed_calguard(data, patches) and is_applied(data, delay))):
            chosen.append(delay)
            log.append("selected CalGuard startup wait component")
        elif is_applied(data, delay):
            # Earlier local builds coupled the wait to AMD or standalone Soft-BSL.
            data[:] = revert(data, delay)
            log.append("removed startup wait without CalGuard")
        elif not is_absent(data, delay):
            raise PatchError(
                "PARTIAL/unknown CalGuard startup wait; restore both startup anchors "
                "from a known-good image before migration")
    unsupported = [p["id"] for p in chosen if not supports_target(p, target)]
    if unsupported:
        raise PatchError(
            f"BASE REJECTED: {target} is not supported by patch(es): {', '.join(unsupported)}")
    if (target == "MS41.3"
            and any(p["id"] == "cal_guard" for p in chosen)
            and bytes(data[0x173BB:0x173C0]) != b"SS1v2"):
        raise PatchError(
            "BASE REJECTED: CalGuard requires the strict SS1v2 calibration "
            "marker used by its runtime decision")

    err = check_base(data, target)
    if err:
        raise PatchError(f"BASE REJECTED: {err}")
    log.append(f"base OK: {target}, {len(data)} B")

    if "alphan_failsafe" in patch_ids:
        problem = alphan_upgrade_error(data, patches)
        if problem:
            raise PatchError(problem)

    for patch in chosen:
        if patch.get("allow_direct_upgrade"):
            problem = direct_upgrade_error(data, patch, patches)
            if problem:
                raise PatchError(problem)

    # Supersession may restore a loader's FF marker preimage. Preserve the
    # verified source bank through that migration unless explicitly overridden.
    if marker is None and any(p["id"] == "softbsl_loader" for p in chosen):
        marker = {b"\xa5\x5a\x42\xbd": "B", b"\xa5\x5a\x54\xab": "T"}.get(
            bytes(data[0x5FFC:0x6000]))
    if any(p["id"] in ("softbsl_loader", "cal_guard") for p in chosen):
        data[:] = restore_missing_calguard_v5_body(data, patches)

    _all = patches
    # Geometry-changing successors cannot use an in-place upgrade_expect. If
    # an exact predecessor is present, restore its declared stock bytes first;
    # partial predecessors still fail closed in the normal expect checks.
    for patch in chosen:
        if not patch.get("revert_superseded"):
            continue
        supersedes = patch.get("supersedes", [])
        if isinstance(supersedes, str):
            supersedes = [supersedes]
        for old_id in supersedes:
            old = _all.get(old_id)
            if old and old_id not in patch_ids and is_applied(data, old):
                dependents = [dependent for dependent in _all.values()
                              if (dependent["id"] not in patch_ids or dependent["id"].startswith("launch_control_"))
                              and supports_target(dependent, target)
                              and any(req == old_id or old_id in compatible_requirements(dependent, req)
                                      for req in dependent.get("requires", []))]
                # Restore even a retained Launch before checking older revisions
                # with shared hooks. The selection reapplies it with its original tune.
                installed_dependents = [dependent for dependent in dependents
                                        if is_applied(data, dependent)]
                for dependent in installed_dependents:
                    data[:] = revert(data, dependent)
                    log.append(f"removed exact dependent {dependent['id']}")
                for dependent in dependents:
                    if not is_absent(data, dependent):
                        raise PatchError(
                            f"PARTIAL predecessor dependency '{dependent['id']}' must be "
                            "restored from a known-good backup before migration")
                data[:] = revert(data, old)
                log.append(f"removed exact predecessor {old_id}")

    for p in chosen:
        for req in p.get("requires", []):
            # satisfied if the dependency is in this selection OR already applied on the base
            reqp = _all.get(req)
            installed = reqp and is_applied(data, reqp)
            if not installed:
                alternatives = (compatible_requirements(p, req) if allow_deprecated or is_applied(data, p)
                                else installable_requirements(p, req, _all)[1:])
                installed = any(old_id in patch_ids or is_applied(data, _all[old_id])
                                for old_id in alternatives if old_id in _all)
            if req == "amd_flash" and reqp and not installed:
                # TOP protection also belongs to an exact prior AMD driver;
                # startup settling is not a requirement of the TOP policy.
                installed = any(
                    old_id in _all and is_applied(data, _all[old_id])
                    for old_id in reqp.get("supersedes", []))
            if req not in patch_ids and not installed:
                raise PatchError(f"'{p['id']}' requires '{req}' (add it to the selection, or install it first)")
        for con in p.get("conflicts", []):
            if con in patch_ids:
                raise PatchError(f"'{p['id']}' conflicts with '{con}'")

    # COLLISION GUARD (the core safety): no two selected patches may write the same byte
    for i in range(len(chosen)):
        for j in range(i + 1, len(chosen)):
            for a in _ranges(chosen[i]):
                for b in _ranges(chosen[j]):
                    if _overlap(a, b):
                        lo, hi = max(a[0], b[0]), min(a[1], b[1])
                        raise PatchError(
                            f"COLLISION {chosen[i]['id']} X {chosen[j]['id']}: "
                            f"overlap 0x{lo:05X}-0x{hi - 1:05X}")
    log.append("collision check: OK - no overlapping bytes")

    # JUMP-TARGET CHECK (precise A14-XOR splice->cave resolution)
    xerr = []
    for p in chosen:
        errors = validate_splices(p)
        if errors and allow_deprecated and p.get("deprecated"):
            log.extend("fixture warning: " + error for error in errors)
        else:
            xerr += errors
    if xerr:
        raise PatchError("JUMP-TARGET ERROR: " + "; ".join(xerr))
    log.append("jump-target check: OK - all cave splices resolve")
    for p in chosen:
        for w in scan_cave_intraseg(p):
            log.append("warn: " + w)

    # Verify every expect, then apply. An unchanged edit may already match its
    # current payload while another edit is upgraded. A descriptor may also
    # carry a precise ``upgrade_expect`` for a superseded revision. This is not a
    # broad bypass: only an exact listed prior payload may be replaced in place.
    recompute = {"program"} if target == "MS41.3" else set()
    for p in chosen:
        newly_installed = not is_applied(base_data, p)
        if p is delay:
            startup = [e for e in p["edits"] if e["off"] in (0x4460, 0x4484)]
            if startup and not any(
                    all(bytes(data[e["off"]:e["off"] + len(bytes.fromhex(e[key]))])
                        == bytes.fromhex(e[key]) for e in startup)
                    for key in ("expect", "data")):
                raise PatchError(
                    "PARTIAL/unknown CalGuard startup wait; restore both startup anchors "
                    "from a known-good image before migration")
        for e in p["edits"]:
            off = e["off"]
            exp = bytes.fromhex(e["expect"])
            cur = bytes(data[off:off + len(exp)])
            dat = bytes.fromhex(e["data"])
            if _matches_loader_bank_marker(p, off, dat, cur):
                continue
            if cur not in (exp, dat):
                upgrades = e.get("upgrade_expect", [])
                if isinstance(upgrades, str):
                    upgrades = [upgrades]
                upgrades = [bytes.fromhex(value) for value in upgrades]
                if cur not in upgrades:
                    raise PatchError(
                        f"{p['id']} @0x{off:05X}: expect {exp.hex()} but base has {cur.hex()} "
                        f"(wrong base, or already patched)")
                log.append(
                    f"{p['id']} @0x{off:05X}: exact prior revision detected; upgrading")
        for e in p["edits"]:
            off = e["off"]; dat = bytes.fromhex(e["data"])
            if _matches_loader_bank_marker(p, off, dat, bytes(data[off:off + len(dat)])):
                continue  # Preserve existing bank metadata; an explicit override follows below.
            data[off:off + len(dat)] = dat
        # Defaults initialize only newly introduced controls in an erased tune.
        # They are not revision signatures and never reset an installed setting.
        if newly_installed and initialize_calibration_defaults(data, p, base_data, patches):
            recompute.add("cal")
        recompute |= recompute_flags(p, target)
        log.append(f"applied {p['id']}: {len(p['edits'])} edits")

    if marker:
        half = 0x42 if marker == "B" else 0x54       # 'B' / 'T'
        data[0x5FFC:0x6000] = bytes([0xA5, 0x5A, half, half ^ 0xFF])
        recompute.add("boot_crc")
        log.append(f"set bank marker @0x5FFC -> {marker}")

    top_guard = patches.get("top_ds2_guard")
    if (top_guard and is_applied(data, top_guard)
            and data[0x5FFC:0x6000] != b"\xA5\x5A\x54\xAB"):
        raise PatchError("TOP DS2 protection requires a TOP bank image")

    if recompute:
        corrected, details = _correct_patch_checksums(data, recompute)
        data[:] = corrected                       # correct_checksums returns a COPY
        log.append(f"recomputed checksums: {','.join(sorted(recompute))}")
        log.extend("  " + d.replace("→", "->") for d in details)

    if base_version(data) != target:
        raise PatchError("The patched image no longer matches the base firmware version.")
    missing = [p["id"] for p in chosen if not is_applied(data, p)]
    if missing:
        raise PatchError("Patch verification failed after composition: " + ", ".join(missing))
    return bytes(data), log


def cmd_apply(patches, args):
    base_data = Path(args.base).read_bytes()
    try:
        out, log = build(base_data, args.patch, patches, marker=getattr(args, "marker", None))
    except PatchError as e:
        sys.exit(str(e))
    for line in log:
        print(line)
    if args.dry_run:
        print("\n[dry-run] no file written. Selection verified + collision-free + checksums OK.")
        return
    open(args.out, "wb").write(out)
    print(f"\nwrote {args.out} ({len(out)} B)")
    print(f"  patches: {', '.join(args.patch)}")


def main():
    ap = argparse.ArgumentParser(description="compose MS41 firmware patches, collision-safe")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    sp = sub.add_parser("show"); sp.add_argument("id")
    vp = sub.add_parser("validate"); vp.add_argument("--patch", action="append", default=[])
    ap_ = sub.add_parser("apply")
    ap_.add_argument("--base", required=True)
    ap_.add_argument("--out", default="patched.bin")
    ap_.add_argument("--patch", action="append", default=[], required=True)
    ap_.add_argument("--marker", choices=["B", "T"],
                     help="set the bank-ID marker @0x5FFC: B=bottom (default in the loader patch), "
                          "T=top/golden (for softbsl_host `flash --cross-bank`). Forces a boot-CRC recompute.")
    ap_.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    patches = load_patches()
    {"list": cmd_list, "show": cmd_show, "validate": cmd_validate,
     "apply": cmd_apply}[args.cmd](patches, args)


if __name__ == "__main__":
    main()
