"""Route a proven clean charge through the native CC6 port and timing operations."""

from . import v20_launch


BASE = 0x7C00
ENABLE = {"MS41.0": 0x2643C, "MS41.1": 0x28A0C, "MS41.2": 0x28796, "MS41.3": 0x28796}
RPM_PUBLISH = {
    "MS41.0": 0x2C5D4,
    "MS41.1": 0x36904,
    "MS41.2": 0x34E88,
    "MS41.3": 0x34E88,
}
MINIMUM_RPM = 0xD832


def full_charge_helper(family):
    """Private CC6 bank entry in the established charge code segment."""
    charge, old_gate = v20_launch.LAYOUT[family][:2]
    return old_gate + 4 if old_gate >> 16 == charge >> 16 else charge - 32


def apply(cut, launch, family, stock):
    def native(cpu, size):
        offset = cpu ^ 0x4000
        return stock[offset : offset + size]

    vec = native(0x2158, 4)
    assert vec[:2] == bytes.fromhex("fa03")
    start = vec[1] << 16 | int.from_bytes(vec[2:], "little")
    old = native(start, 0xBC)
    charge = cut["cave"]["charge_event"]
    charge_edit = v20_launch._edit(cut, charge)
    body = bytes.fromhex(charge_edit["data"])
    old_gate = v20_launch.LAYOUT[family][1]
    private_charge = full_charge_helper(family)
    call = b"\xda" + v20_launch._jump(private_charge)[1:]
    # The native standalone selector is immutable once installed. Cache a near
    # entry in the original charge code, including the real live pin tests.
    # Other callers can still enter the original helper with any CPU bank.
    restore = charge + body.index(bytes.fromhex("fc00fcf465f234d8"))
    assert body[:2] == bytes.fromhex("ecf4") and body[18] == 0x9D
    entry = body[:18] + bytes.fromhex("9d019c05") + v20_launch._jump(restore)
    if private_charge == old_gate + 4:
        # V20 retired the first entry, but other users still enter at +0x40.
        old_edit = v20_launch._edit(cut, old_gate)
        old_data = bytes.fromhex(old_edit["data"])
        assert old_data[:4] == v20_launch._jump(charge) and 4 + len(entry) <= 0x40
        old_edit["data"] = (old_data[:4] + entry + old_data[4 + len(entry) :]).hex()
    else:
        assert native(private_charge, len(entry)) == b"\xff" * len(entry)
        cut["edits"].append(
            dict(
                off=private_charge ^ 0x4000,
                expect=(b"\xff" * len(entry)).hex(),
                data=entry.hex(),
            )
        )
    clear_offset = body.index(bytes.fromhex("f3f802d89af4"))
    solo_offset = body.index(bytes.fromhex("f3f9"))
    bits = 0x28 if family == "MS41.0" else 0x30
    pin_offsets = {
        bit: next(
            i
            for i in range(0, solo_offset, 2)
            if body[i : i + 2] == bytes((0x9A, bits)) and body[i + 3] == bit << 4
        )
        for bit in (7, 8, 9)
    }
    assert old[0x28:0x2C] == old[0x8C:0x90] == bytes.fromhex("65f204ff")
    assert old[0xBA:] == bytes.fromhex("fb88")
    assert old[0x10] == old[0x14] == 0x8A and old[0x20] == 0x9A
    assert old[0x1C:0x1E] == old[0x24:0x26] == bytes.fromhex("f420")

    # The six-cylinder and acquisition-group masks have distinct native tables.
    # The old paired path fetched both and discarded the first result. Reverse
    # that conditional so each branch reads its own table exactly once.
    blob = bytearray()
    labels = {}
    branches = []

    def label(name):
        labels[name] = len(blob)

    def branch(opcode, target, displacement):
        branches.append((len(blob), len(opcode), displacement, target))
        blob.extend(opcode)

    def normal(name, table, instruction):
        label(name)
        blob.extend(old[table : table + 4] + instruction)
        # The time calculation's intra-block branches move with the original
        # instructions. Both native group exits point at their shared pops.
        # R2 in the private CC6 bank holds the native multiplier. Neither the
        # limiter helper nor the permitted P1 write touches MDL. Save MDL here
        # and use the displaced immediate-load slot before the native T3 read.
        assert old[0x32:0x38] == bytes.fromhex("e6f033b3 1b01")
        blob.extend(
            bytes.fromhex("ec07")
            + old[0x2C:0x32]
            + bytes.fromhex("1b21")
            + old[0x38:0x66]
        )
        branch(old[0x66:0x6A], "full_exit", 2)
        blob.extend(old[0x6A:0x74])
        branch(old[0x74:0x76], "full_exit", 1)

    latch = 0xFD80 if family == "MS41.0" else 0xFDB6
    latch_field = (latch - 0xFD00) // 2
    group = bytes((0x8A, old[0x21], 0, old[0x23]))
    normal("off_group", 0x24, old[0x28:0x2C])
    label("entry")
    saves = old[0x0C:0x10]
    assert saves == bytes.fromhex("ec06 ec07") and old[0xAE:0xB2] == bytes.fromhex(
        "fc07 fc06"
    )
    # T4 exclusively uses R0..R7 of its allocated 32-byte bank. Nested CC6
    # uses the upper eight words (FDC8..FDD7). Its R0/R1 are volatile and R4
    # is saved by the full charge helper. No foreground GPR changes banks.
    blob.extend(old[:4] + bytes.fromhex("c608c8fd") + old[8:0x0C])
    branch(old[0x10:0x14], "abort", 2)
    branch(old[0x14:0x18], "follow", 2)
    # CMPB RL7,[R3] is non-destructive. ZEROS always delivers; ONES always
    # takes the qualified helper. The other addresses are the actual live
    # native pin or Launch latch. Their threshold is initialized below.
    blob.extend(saves[:2] + old[0x18:0x1C] + bytes.fromhex("49eb"))
    branch(bytes.fromhex("8d00"), "configured", 1)
    branch(group, "off_group", 2)
    normal("off_single", 0x1C, old[0x28:0x2C])
    label("follow")
    # The alternate threshold may reject the event without any charge.
    # Its elapsed-time check and permitted follow-up do not use MDH/MDL.
    blob.extend(bytes.fromhex("49eb"))
    branch(bytes.fromhex("8d00"), "follow_full", 1)
    blob.extend(old[0x76:0x82])
    branch(old[0x82:0x84], "fast_abort", 1)
    blob.extend(old[0x84:0x8C])
    label("off_follow_transaction")
    blob.extend(old[0x8C:0xA8])
    branch(old[0xA8:0xAA], "off_follow_exit", 1)
    label("follow_full")
    blob.extend(old[0x76:0x82])
    assert old[0x82] == 0x9D and old[0xA8] == 0x0D
    branch(old[0x82:0x84], "abort", 1)
    blob.extend(bytes.fromhex("e6f31eff"))
    blob.extend(saves + old[0x84:0x8C])
    label("on_follow_transaction")
    blob.extend(call + old[0x90:0xA8])
    branch(old[0xA8:0xAA], "full_exit", 1)
    label("abort")
    blob.extend(saves + old[0xAA:0xAE])
    label("full_exit")
    blob.extend(old[0xAE:])
    label("fast_abort")
    blob.extend(old[0xAA:0xAE])
    label("off_follow_exit")
    blob.extend(v20_launch._jump(start + 0xB2))
    label("configured")
    blob.extend(bytes.fromhex("e6f31eff"))
    branch(group, "on_group", 2)
    normal("on_single", 0x1C, call)
    normal("on_group", 0x24, call)

    # The enable owner executes before CC6 is admitted, including the first
    # charge after reset. Revoke the live predicate before updating its bank.
    label("initialize")
    switches = (
        cut["cave"]["cals"]["CUTSW"] ^ 0x4000,
        launch["cave"]["cals"]["LC_SW"] ^ 0x4000,
    )
    blob.extend(bytes.fromhex("ec88 ecf4"))
    for page_register, address in enumerate(switches):
        blob.extend(bytes((0xC6, page_register)))  # SCXT DPPn,#calibration_page
        blob.extend((address >> 14).to_bytes(2, "little"))
    blob.extend(bytes((0xFE, latch_field)))  # BCLR latch.15; DPP pipeline separation
    blob.extend(
        bytes.fromhex("e6f41eff f6f4cefd f6f4d4fd e6f433b3 f6f4ccfd e6f47f00 f6f4d6fd")
    )
    blob.extend(bytes.fromhex("c2f4") + (switches[0] & 0x3FFF).to_bytes(2, "little"))
    blob.extend(bytes.fromhex("4844"))
    branch(bytes.fromhex("ed00"), "invalid_solo_mode", 1)
    # DPP2 must keep mapping the native crank and coil tables if an IRQ
    # preempts a warm re-enable. Only use the saved calibration DPP0 here.
    blob.extend(bytes.fromhex("c6000100 5c14 d444"))
    table_fixup = len(blob)
    blob.extend(b"\x00\x00" + bytes.fromhex("fc00"))
    branch(bytes.fromhex("0d00"), "store_solo_mode", 1)
    label("invalid_solo_mode")
    blob.extend(
        bytes.fromhex("e6f4") + ((charge + clear_offset) & 65535).to_bytes(2, "little")
    )
    label("store_solo_mode")
    blob.extend(bytes.fromhex("f6f4d2fd"))
    # No source can start below the smaller entry threshold. The RPM owner
    # uses this bound only with both source bits and all omission state clear.
    minimum = MINIMUM_RPM.to_bytes(2, "little")
    thresholds = (
        cut["cave"]["cals"]["CUTRPM"] ^ 0x4000,
        launch["cave"]["cals"]["LC_MAXRPM"] ^ 0x4000,
    )
    assert all(t >> 14 == s >> 14 for t, s in zip(thresholds, switches))
    launch_rpm = (0x4000 | (thresholds[1] & 0x3FFF)).to_bytes(2, "little")
    blob.extend(bytes.fromhex("c2f4") + (thresholds[0] & 0x3FFF).to_bytes(2, "little"))
    blob.extend(bytes.fromhex("43f8") + launch_rpm)
    branch(bytes.fromhex("fd00"), "minimum_ready", 1)
    blob.extend(bytes.fromhex("c2f4") + launch_rpm)
    label("minimum_ready")
    blob.extend(bytes.fromhex("f6f4") + minimum)
    solo_operand = (switches[0] & 0x3FFF).to_bytes(2, "little")
    launch_operand = (0x4000 | (switches[1] & 0x3FFF)).to_bytes(2, "little")
    blob.extend(bytes.fromhex("f3f8") + solo_operand + bytes.fromhex("47f8ff00"))
    branch(bytes.fromhex("2d00"), "only_launch", 1)
    blob.extend(bytes.fromhex("4984"))  # CUTSW must select the native bit 7.
    branch(bytes.fromhex("3d00"), "enable", 1)
    blob.extend(bytes.fromhex("f3f8") + launch_operand + bytes.fromhex("47f8ff00"))
    branch(bytes.fromhex("3d00"), "enable", 1)
    blob.extend(bytes.fromhex("f3f802d8"))
    branch(
        bytes.fromhex("8af40060"), "enable", 2
    )  # Never discard a pending Launch request.
    pins = 0xFD50 if family == "MS41.0" else 0xFD60
    blob.extend(bytes.fromhex("e6f4") + pins.to_bytes(2, "little"))
    branch(bytes.fromhex("0d00"), "live_source", 1)
    label("only_launch")
    blob.extend(bytes.fromhex("f3f8") + launch_operand + bytes.fromhex("47f8ff00"))
    branch(bytes.fromhex("2d00"), "stock_charge", 1)
    # A paired fuel-only Launch never publishes a spark request. Verify the
    # matching program hook before interpreting its optional calibration byte.
    cut_type = launch["cave"]["cals"]["LC_CUTTYPE"] ^ 0x4000
    assert cut_type == switches[1] + 1
    blob.extend(
        bytes.fromhex("f3f8") + (0x4000 | (cut_type & 0x3FFF)).to_bytes(2, "little")
    )
    branch(bytes.fromhex("3d00"), "live_launch", 1)
    hook_offset = launch["cave"]["splices"][0]["off"]
    hook_edit = next(edit for edit in launch["edits"] if edit["off"] == hook_offset)
    hook_cpu = hook_offset ^ 0x4000
    hook = bytes.fromhex(hook_edit["data"])
    assert len(hook) == 4 and hook[0] == 0xFA
    blob.extend(bytes.fromhex("e600") + (hook_cpu >> 14).to_bytes(2, "little"))
    for word in (0, 2):
        blob.extend(bytes.fromhex("e6f4") + hook[word : word + 2])
        blob.extend(
            bytes.fromhex("42f4") + ((hook_cpu & 0x3FFF) + word).to_bytes(2, "little")
        )
        branch(bytes.fromhex("3d00"), "live_launch", 1)
    # Clear stale spark requests and attribution before the first native charge.
    label("stock_charge")
    blob.extend(bytes.fromhex("e7f8fc00 65f801d8 e7f89f00 65f802d8 f78e34d8"))
    blob.extend(bytes.fromhex("e6f40001 f6f4") + minimum)
    blob.extend(bytes.fromhex("e6f41cff f6f4cefd"))
    blob.extend(bytes((0xFF, latch_field)))  # BSET latch.15
    branch(bytes.fromhex("0d00"), "enable", 1)
    label("live_launch")
    # Only bit 6 is published in this owned low byte. Include its retained
    # bit 7 in the threshold so all other retained bits remain independent.
    blob.extend(bytes.fromhex("f3f8") + latch.to_bytes(2, "little"))
    blob.extend(bytes.fromhex("67f88000 77f83f00 f7f8d6fd"))
    blob.extend(bytes.fromhex("e6f4") + latch.to_bytes(2, "little"))
    label("live_source")
    blob.extend(bytes.fromhex("f6f4d4fd"))
    # A warm native re-enable can interrupt this owner. Protect the short
    # cleanliness check and pointer publication with the PSW saved on entry.
    blob.extend(bytes.fromhex("be88 f3f801d8 67f80300"))
    branch(bytes.fromhex("3d00"), "enable", 1)
    blob.extend(bytes.fromhex("f3f802d8"))
    branch(bytes.fromhex("8af40050"), "enable", 2)
    blob.extend(bytes.fromhex("f3f834d8"))
    branch(bytes.fromhex("3d00"), "enable", 1)
    blob.extend(bytes.fromhex("f2f4d4fd f6f4cefd"))
    label("enable")
    owner = ENABLE[family]
    enable = native(owner, 4)
    assert enable == bytes.fromhex("0ac2ff71")
    blob.extend(bytes.fromhex("fc01 fc00 fcf4 fc88") + enable + bytes.fromhex("db00"))

    # RPM reset only lowers the published byte to zero. The other owner can
    # cross the entry threshold. Revoke the fast path before its native store
    # so even an intervening CC6 sees the correct (old or new) live RPM.
    rpm_site = RPM_PUBLISH[family]
    rpm_store = native(rpm_site, 4)
    assert rpm_store == bytes.fromhex("f7fa") + cut["cave"]["knock_layout"][
        "rpm"
    ].to_bytes(2, "little")
    assert stock.count(rpm_store) == 1
    label("publish_rpm")
    blob.extend(bytes.fromhex("ec88 ecf1 f2f1") + minimum)
    branch(bytes.fromhex("8af10080"), "static_rpm", 2)
    # Only a previously proven clean low-RPM pointer can be promoted before
    # the new RPM store. A preempting omitted charge always retains ONES.
    blob.extend(bytes.fromhex("f2f1cefd 46f11cff"))
    branch(bytes.fromhex("3d00"), "retain_source", 1)
    blob.extend(bytes.fromhex("f2f1d4fd f6f1cefd"))
    label("retain_source")
    blob.extend(bytes.fromhex("f2f1") + minimum)
    blob.extend(
        bytes((0xFE, latch_field)) + rpm_store + bytes.fromhex("41a2")
    )  # CMPB RL5,RL1
    branch(bytes.fromhex("9d00"), "rpm_done", 1)
    blob.extend(bytes.fromhex("f3f201d8 67f20300"))
    branch(bytes.fromhex("3d00"), "rpm_done", 1)
    blob.extend(bytes.fromhex("f3f202d8"))
    branch(bytes.fromhex("8af10050"), "rpm_done", 2)
    blob.extend(bytes.fromhex("f3f234d8"))
    branch(bytes.fromhex("3d00"), "rpm_done", 1)
    blob.extend(bytes((0xFF, latch_field)))
    blob.extend(bytes.fromhex("e6f11cff f6f1cefd"))
    label("rpm_done")
    # POP changes E/N/Z. Restore R1, then the caller's PSW and finally the
    # native MOVB flags from the published byte.
    blob.extend(bytes.fromhex("fcf1 fc88 f1aa") + v20_launch._jump(rpm_site + 4))
    label("static_rpm")
    blob.extend(rpm_store)
    branch(bytes.fromhex("0d00"), "rpm_done", 1)
    label("permitted")
    # Both native callers overwrite R1 following the coil charge. A full
    # permitted transaction may restore a live predicate only after its old
    # request, actual omission and physical coil mask have all cleared.
    blob.extend(bytes.fromhex("f3f201d8 67f20300"))
    branch(bytes.fromhex("3d00"), "return_charge", 1)
    blob.extend(bytes.fromhex("f3f202d8"))
    branch(bytes.fromhex("8af10050"), "return_charge", 2)
    blob.extend(bytes.fromhex("f3f234d8"))
    branch(bytes.fromhex("3d00"), "return_charge", 1)
    blob.extend(bytes.fromhex("f2f1d4fd f6f1cefd"))
    label("return_charge")
    blob.extend(bytes.fromhex("db00"))
    table = ((BASE + len(blob)) & 0x3FFF).to_bytes(2, "little")
    blob[table_fixup : table_fixup + 2] = table
    for offset in (
        solo_offset,
        pin_offsets[9],
        pin_offsets[8],
        clear_offset,
        pin_offsets[7],
    ):
        blob.extend(((charge + offset) & 65535).to_bytes(2, "little"))
    charge_body = bytes.fromhex(charge_edit["data"])
    assert charge_body[-6:] == bytes.fromhex("65f204ff db00")
    # JNB R6.9 enters recovery only for a live 0xFDxx source. The 0xFF1E
    # predicate for fully qualified mode returns immediately.
    assert not (pins | latch) & 0x0200 and 0xFF1E & 0x0200
    charge_body = (
        charge_body[:-2]
        + bytes.fromhex("9af60190 db00")
        + v20_launch._jump(BASE + labels["permitted"])
    )
    assert native(charge, len(charge_body)) == b"\xff" * len(charge_body)
    charge_edit.update(
        data=charge_body.hex(), expect=(b"\xff" * len(charge_body)).hex()
    )
    for site, size, displacement, target in branches:
        distance = labels[target] - site - size
        assert distance % 2 == 0 and -256 <= distance <= 254, (target, distance)
        blob[site + displacement] = (distance // 2) & 0xFF
    assert len(blob) <= 0x400 and native(BASE, len(blob)) == b"\xff" * len(blob)
    cut["edits"].append(
        dict(
            name="cc6_charge_dispatch",
            off=BASE ^ 0x4000,
            expect=(b"\xff" * len(blob)).hex(),
            data=blob.hex(),
        )
    )
    v20_launch._hook(cut, stock, 0x2158, BASE + labels["entry"], vec)
    target = BASE + labels["initialize"]
    cut["edits"].append(
        dict(
            off=owner ^ 0x4000,
            expect=enable.hex(),
            data=(b"\xda" + v20_launch._jump(target)[1:]).hex(),
        )
    )
    cut["cave"]["splices"].append(
        dict(off=owner ^ 0x4000, base=target ^ 0x4000, op="calls")
    )
    target = BASE + labels["publish_rpm"]
    v20_launch._hook(cut, stock, rpm_site, target, rpm_store)
    cut["cave"]["cc6_dispatch"] = dict(
        entry=BASE + labels["entry"],
        initialize_hook=owner,
        disabled_latch=latch,
        full_charge_helper=private_charge,
        register_bank=0xFDC8,
        persistent_registers={
            "multiplier": 0xFDCC,
            "predicate": 0xFDCE,
            "standalone_entry": 0xFDD2,
            "source": 0xFDD4,
            "threshold": 0xFDD6,
        },
        rpm_publication_hook=rpm_site,
        minimum_entry_rpm=MINIMUM_RPM,
        primary_transactions=[
            BASE + labels[key] + 4
            for key in ("off_group", "off_single", "on_single", "on_group")
        ],
        alternate_transactions=[
            BASE + labels[key]
            for key in ("off_follow_transaction", "on_follow_transaction")
        ],
    )
