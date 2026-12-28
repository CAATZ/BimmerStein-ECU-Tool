"""Build Ignition Cut V33 / Launch V30 with independent coolant protection.

Assemble render(family, part) for charge, state and cave_a with AssembleC166.
The native sample hook and cold initialization share v33_coolant's guard.
"""

from hashlib import sha256
from pathlib import Path

from . import build_v20, build_v25, build_v29, build_v32, patch_ms41, v33_coolant
from .build_v32 import _install, _replace


def _init_pc(family):
    return v33_coolant.LAYOUT[family][0]


def _charge(family):
    # Use the 12 unused bytes between the V31 rank guard and CC6 for
    # restore_stock. Keep the native entry and both tail jumps fixed.
    main = build_v29.layout(family)[0]
    source, restore = build_v29.render(family, "charge").split("restore_stock:\n")
    source = _replace(source, f"base {hex(main)}\n",
                      f"base {hex(main - 12)}\nrestore_stock:\n{restore}")
    # Preserve V32's switch paths, including inactive pins. Read each
    # veto only after qualification. SUBB yields both the unsigned hard
    # decision and the distance used for ranking and hysteresis. For
    # RPM < limit, RPM >= limit - hyst iff distance <= hyst.
    rpm = "0xfae6" if family == "MS41.0" else "0xfc3c"
    for index, owner in enumerate(("solo", "launch")):
        start = source.index("        movb RH4,", source.index(
            "launch_enabled:" if index else "solo_rpm:"))
        end = source.index(f"{owner}_above:\n", start)
        old = source[start:end]
        limit = old.splitlines()[0].split(",")[1]
        hyst = old.split(f"jnb r4.{index},clear_{owner}\n        movb RL4,")[1].splitlines()[0]
        # A hard solo request still determines the following Launch rank
        # comparison. On hard Launch RH1 is dead, but the taken/not-taken
        # branch must retain the original 6/8-state cost for knock capture.
        hard = "movb RH1,RL4" if not index else "jmpr cc_UC,launch_above"
        rank = "movb RH1,RL4" + ("\n        addb RH1,#17" if index else "")
        source = _replace(source, old, f"""        movb RL4,{hex(0xD81E + index)}
        jmpr cc_N,clear_{owner}
        movb RL4,{limit}
        subb RL4,{rpm}
        jmpr cc_ULE,{owner}_hard
        cmpb RL4,RH1
        jmpr cc_NC,{owner}_selected
        {rank}
{owner}_selected:
        movb RH4,0xD801
        jnb r4.{8 + index},clear_{owner}
        movb RH4,{hyst}
        cmpb RH4,{limit}
        jmpr cc_NC,clear_{owner}
        cmpb RL4,RH4
        jmpr cc_ULE,{owner}_above
        jmpr cc_UC,clear_{owner}
{owner}_hard:
        cmpb RL4,RH1
        jmpr cc_NC,{owner}_above
        {hard}
""")
    return source


def _state(family):
    source = build_v32.render(family, "state").replace("; V32 ", "; V33 ", 1)
    # UPDATE and CHECK must make the same choice. Fuel Launch branches
    # away before the ignition-only gate. A rejected ignition owner cannot
    # veto a different owner that independently qualifies for timing.
    source = _replace(source, """        jmpa cc_EQ,fuel
        cmpb RL4,#1
        jmpa cc_NE,standalone""", """        jmpa cc_EQ,fuel
        cmpb RL4,#1
        jmpa cc_NE,standalone
        movb RL4,0xD81F
        jmpr cc_N,standalone""")
    return _replace(source, """standalone:
        mov r3,#0x00FF""", """standalone:
        mov r3,#0x00FF
        movb RL4,0xD81E
        jmpr cc_N,done""")


def _requester(family):
    source = build_v32.render(family, "cave_a").replace("Launch V29", "Launch V30")
    # Move the masked marker recheck into the shared cold routine.
    start = source.index("        bclr 0xFF10.11")
    check = source.index("        movb RL5,0xD801", start)
    cold = source.index("        mov r5,#0xC000", check)
    end = source.index("init_done:", cold)
    source = source[:start] + source[check:cold] + f"        calls {hex(_init_pc(family))}\n" + source[end:]
    source = _replace(source, "        jmpr cc_EQ,speed_gate", """        jmpr cc_NE,fuel_gate
        movb RL5,0xD81F
        jmpr cc_N,disarm
        jmpr cc_UC,speed_gate
fuel_gate:""")
    # Recheck after the atomic arm-bit write. If ECT preempted us,
    # CC6 and timing still check D81F themselves. A later veto clears
    # both bits itself. Fuel mode never takes this path.
    return _replace(source, "        orb 0xD802,RL4", """        orb 0xD802,RL4
        movb RL5,0xD81F
        jmpr cc_N,disarm""")


def render(family, part):
    return {"charge": _charge, "state": _state, "cave_a": _requester}[part](family)


def _init(cut, family):
    # Both control entries save PSW. The common cold routine serializes
    # the final marker recheck and initialization, never the calculation.
    # Preserve existing entry sizes and warm instruction boundaries.
    block = "e6f500c0f6f502d8f7fa04d8f68e2ed8e6f5a000f6f50cd8f7fa01d8"
    slot, = (e for e in cut["edits"] if block in e["data"])
    call = "da" + build_v25._jump(_init_pc(family))[1:].hex()
    slot["data"] = _replace(slot["data"], block, call + "cc00" * 12)
    prefix = "ec88be88ec00ecf5e6000400da03b0dc" if family == "MS41.3" else "ec88be88ecf5f3fa01d8"
    control, = (e for e in cut["edits"] if e["data"].startswith(prefix))
    control["data"] = _replace(control["data"], prefix, prefix.replace("be88", "cc00"))


def _install_charge(cut, family):
    main = cut["cave"]["charge_event"]
    slot, = (e for e in cut["edits"] if e["off"] == main ^ 0x4000)
    name = f"ignition_cut_v33_ms41{family[-1]}_charge"
    body = bytes.fromhex(Path(__file__).with_name(name + ".hex").read_text(encoding="ascii"))
    if len(body) != 266 or body[12:14] != bytes.fromhex("ecf4"):
        raise ValueError(f"Unexpected {family} charge entry or size")
    # Keep a separate edit at the published splice target.
    cut["edits"].append(dict(name=name + "_restore", off=(main - 12) ^ 0x4000,
                             expect="ff" * 12, data=body[:12].hex()))
    slot.update(name=name, data=body[12:].hex())


def descriptors(family, stock):
    if sha256(stock).hexdigest() != build_v20.REFERENCES[family]:
        raise ValueError(f"{family} expected the pinned reference")
    suffix = "" if family == "MS41.3" else "_ms41" + family[-1]
    library = patch_ms41.load_patches()
    prev, prior = "ignition_cut_v32" + suffix, "launch_control_v29" + suffix
    cut = build_v25._next(prev, 33, library[prev]["description"] +
                          " Optional maximum coolant temperature for ignition cut.")
    launch = build_v25._next(prior, 30, library[prior]["description"] +
                             " Optional maximum coolant temperature in ignition mode.")
    launch["requires"] = [cut["id"]]
    for desc, key, offset in ((cut, "CUT_MAX_ECT", 0x11A75), (launch, "LC_MAX_ECT", 0x11A76)):
        if stock[offset] != 0xFF:
            raise ValueError(f"{family} unexpected {key} calibration contents")
        # Recognize the first revision for exact upgrades only.
        # Keep V32/V29 as the timing baseline.
        previous = desc["family_id"] + "_r1" + suffix
        if library[previous]["superseded_by"] != desc["id"] or not library[previous]["deprecated"]:
            raise ValueError(f"Unexpected predecessor {previous}")
        for field in ("supersedes", "conflicts", "allow_direct_upgrade"):
            desc[field].insert(-1, previous)
        desc["cave"]["cals"][key] = offset
        desc["cal_defaults"][key] = 0xFF
    _init(cut, family)
    _install_charge(cut, family)
    _install(cut, cut["cave"]["retard_entries"]["state_body"],
             f"ignition_cut_v33_ms41{family[-1]}_state")
    _install(launch, launch["cave"]["base"], f"launch_control_v30_ms41{family[-1]}_cave_a",
             "291d", "301e")
    v33_coolant.apply(cut, launch, family, stock)
    for pid in (prev, prior):
        library[pid]["deprecated"] = True
    build_v20.validate(family, stock, (cut, launch), library)
    return cut, launch


if __name__ == "__main__":
    build_v20.generate(descriptors, __doc__)
