"""V33 coolant guard. Assemble render(family) with AssembleC166.

Use each native post-diagnostic ECT publication as the sample clock. Speed
and charge events cannot count as fresh samples. A negative D81E/D81F byte
inhibits that ignition source. Publish both together in a single word.
"""
from pathlib import Path

from . import build_v25, patch_ms41

# Cold entry, displaced MOVB, processed ECT, pending, Launch JMPS, latch, RPM.
LAYOUT = {
    "MS41.0": (0x34040, 0x2D182, 0xF0F0, 0xEA57, 0x0726, 0x2B00, 0xFD80, 0xFAE6),
    "MS41.1": (0x07200, 0x37680, 0xF68A, 0xEA63, 0x07EC, 0xF9C0, 0xFDB6, 0xFC3C),
    "MS41.2": (0x3FA00, 0x35B6A, 0xF694, 0xEA63, 0x07E8, 0xDD00, 0xFDB6, 0xFC3C),
    "MS41.3": (0x3FA00, 0x35B6A, 0xF694, 0xEA63, 0x07E8, 0xDD00, 0xFDB6, 0xFC3C),
}
SAMPLE = 8


def _source(cals, launch, ect, rpm):
    # DPP1 is not an input to the native ECT contract.
    prefix, dest, address, limit, hard = (
        ("LC", "RH5", 0xD81F, 0x1A76, "LC_MAXRPM") if launch else
        ("CUT", "RL5", 0xD81E, 0x1A75, "CUTRPM"))
    sa = {key: off ^ 0x14000 for key, off in cals.items()}
    mode, retard = sa[prefix + "_MODE"], sa[prefix + "_RETARD_RANGE"]
    prog = sa[prefix + "_PROGRESSIVE_RANGE"]
    hyst = sa[prefix + "_HYST"]
    return f"""
        mov DPP0,#5
        movb RH6,{hex(limit)}
        cmpb RH6,#0xFF
        jmpr cc_EQ,{prefix}_end
        movb {dest},#0x83
        cmpb RH6,#64
        jmpr cc_C,{prefix}_end
        cmpb RH6,#244
        jmpr cc_UGT,{prefix}_end
        cmp r7,#1
        jmpr cc_EQ,{prefix}_end
        movb {dest},#0x86
        cmp r7,#0
        jmpr cc_EQ,{prefix}_end
        movb RL6,{hex(ect)}
        movb {dest},#0x82
        cmpb RL6,RH6
        jmpr cc_NC,{prefix}_end
        movb RL4,{hex(address)}
        cmpb RL4,#1
        jmpr cc_EQ,{prefix}_ready
        cmpb RL4,#0x87
        jmpr cc_EQ,{prefix}_ready
        movb {dest},#0x87
        cmpb RL4,#0x86
        jmpr cc_EQ,{prefix}_end
        ; On the first clean visit the ECU can still publish a substitute.
        movb {dest},#0x85
        cmpb RL4,#0x83
        jmpr cc_EQ,{prefix}_end
        cmpb RL4,#0x82
        jmpr cc_C,{prefix}_end
        cmpb RL4,#0x85
        jmpr cc_UGT,{prefix}_end
        movb {dest},#0x84
        subb RH6,#4
        cmpb RL6,RH6
        jmpr cc_UGT,{prefix}_end
        ; Distance below hard RPM must exceed every enabled band width.
        movb RH6,{hex(prog & 0x3fff)}
        cmpb RH6,#16
        jmpr cc_UGT,{prefix}_no_progressive
        movb RL4,{hex((prog + 1) & 0x3fff)}
        jmpr cc_EQ,{prefix}_no_progressive
        cmpb RL4,#16
        jmpr cc_ULE,{prefix}_progressive
{prefix}_no_progressive:
        movb RH6,#0
{prefix}_progressive:
        mov DPP0,#{4 + (sa[hard] >> 14)}
        movb RL6,{hex(sa[hard] & 0x3fff)}
        movb RH4,RL6
        subb RL6,{hex(rpm)}
        jmpr cc_ULE,{prefix}_end
        ; As in CC6, erased or non-decreasing hysteresis is inactive.
        cmpb RH4,{hex(hyst & 0x3fff)}
        jmpr cc_ULE,{prefix}_no_hyst
        cmpb RL6,{hex(hyst & 0x3fff)}
        jmpr cc_ULE,{prefix}_end
{prefix}_no_hyst:
        cmpb RL6,RH6
        jmpr cc_ULE,{prefix}_end
        movb RH6,{hex(retard & 0x3fff)}
        cmpb RH6,RH4
        jmpr cc_NC,{prefix}_ready
        mov DPP0,#{4 + (mode >> 14)}
        movb RL4,{hex(mode & 0x3fff)}
        cmpb RL4,#1
        jmpr cc_UGT,{prefix}_ready
        cmpb RL6,RH6
        jmpr cc_ULE,{prefix}_end
{prefix}_ready:
        movb {dest},#1
{prefix}_end:
"""


def render(family):
    base, _, ect, pending, hook, target, latch, rpm = LAYOUT[family]
    suffix = "_ms41" + family[-1] if family != "MS41.3" else ""
    library = patch_ms41.load_patches()
    cut = library["ignition_cut_v32" + suffix]["cave"]["cals"]
    launch = library["launch_control_v29" + suffix]["cave"]["cals"]
    kind = launch["LC_CUTTYPE"] ^ 0x14000
    plausibility = "" if family == "MS41.0" else "        jb 0xFD50.7,evaluate"
    return f"""base {hex(base)}
        push PSW
        push r7
        mov r7,#0
        jmpr cc_UC,common
sample:
        push PSW
        push r7
        mov r7,#1
common:
        push DPP0
        push r4
        push r5
        push r6
        mov r5,#0
        cmp r7,#0
        jmpr cc_EQ,evaluate
        ; A clear fault latch alone does not prove live sensor data.
        jb 0xFD30.6,evaluate
{plausibility}
        jb 0xFD06.12,evaluate
        movb RL4,{hex(pending)}
        jmpr cc_NE,evaluate
        mov r4,{hex(ect - 2)}
        cmp r4,#65
        jmpr cc_C,evaluate
        cmp r4,#1012
        jmpr cc_UGT,evaluate
        movb RL4,{hex(ect)}
        cmpb RL4,#12
        jmpr cc_C,evaluate
        cmpb RL4,#250
        jmpr cc_UGT,evaluate
        mov r7,#2
evaluate:
{_source(cut, False, ect, rpm)}
        ; Detached settings and Fuel Launch never own this gate.
        mov DPP0,#8
        mov r4,{hex(hook)}
        cmp r4,#0x03FA
        jmpr cc_NE,publish
        mov r4,{hex(hook + 2)}
        cmp r4,#{hex(target)}
        jmpr cc_NE,publish
        mov DPP0,#{4 + (kind >> 14)}
        movb RL4,{hex(kind & 0x3fff)}
        cmpb RL4,#1
        jmpr cc_NE,publish
{_source(launch, True, ect, rpm)}
publish:
        cmp r7,#0
        jmpr cc_EQ,initialize
        ; A single aligned store publishes both owners. Serialize only
        ; revocation with the corresponding request and latch changes.
        mov r6,r5
        and r6,#0x8080
        jmpr cc_EQ,store_pair
        movb RL4,0xD801
        andb RL4,#0xF0
        cmpb RL4,#0xA0
        jmpr cc_NE,store_pair
        movb RL6,#0xFF
        jnb r5.7,check_launch
        movb RL6,#0xFE
check_launch:
        jb r5.15,revoke_launch
        push PSW
        bclr 0xFF10.11
        mov 0xD81E,r5
        andb 0xD801,RL6
        pop PSW
        jmpr cc_UC,restore
revoke_launch:
        andb RL6,#0xFD
        movb RL4,#0xBF
        push PSW
        bclr 0xFF10.11
        mov 0xD81E,r5
        andb 0xD801,RL6
        bclr {hex(latch)}.6
        andb 0xD802,RL4
        pop PSW
        jmpr cc_UC,restore
store_pair:
        mov 0xD81E,r5
        jmpr cc_UC,restore
initialize:
        ; A second initializer can finish while we read calibration.
        ; Recheck inside the short critical section, publish D801 last.
        push PSW
        bclr 0xFF10.11
        movb RL4,0xD801
        andb RL4,#0xF0
        cmpb RL4,#0xA0
        jmpr cc_EQ,initialized
        mov 0xD81E,r5
        mov 0xD82E,0xFF1C
        mov r5,#0xC000
        mov 0xD802,r5
        movb 0xD804,RL5
        mov r5,#0x00A0
        mov 0xD80C,r5
        movb 0xD801,RL5
initialized:
        pop PSW
restore:
        pop r6
        pop r5
        pop r4
        pop DPP0
        cmp r7,#0
        jmpr cc_EQ,cold
        pop r7
        pop PSW
        movb RL4,{hex(ect)}
        rets
cold:   pop r7
        pop PSW
        rets
"""


def apply(cut, launch, family, stock):
    base, hook, ect, pending, *_ = LAYOUT[family]
    name = f"ignition_cut_v33_ms41{family[-1]}_coolant"
    body = bytes.fromhex(Path(__file__).with_name(name + ".hex").read_text(encoding="ascii"))
    displaced = b"\xf3\xf8" + ect.to_bytes(2, "little")
    location, off = base ^ 0x4000, hook ^ 0x4000
    if (not SAMPLE < len(body) <= 1024 or body.count(bytes.fromhex("f68e2ed8")) != 1
            or body[:4] != body[SAMPLE:SAMPLE + 4] or displaced not in body[-16:]
            or stock[location:location + len(body)] != b"\xff" * len(body)
            or stock[off:off + 8] != displaced + bytes.fromhex("f7f85ada")):
        raise ValueError(f"{family} unexpected ECT hook or guard")
    call = b"\xda" + build_v25._jump(base + SAMPLE)[1:]
    cut["edits"].extend([
        dict(off=off, expect=displaced.hex(), data=call.hex()),
        dict(name=name, off=location, expect="ff" * len(body), data=body.hex()),
    ])
    cut["cave"]["splices"].append(dict(off=off, base=location + SAMPLE, op="calls"))
    for desc, status in ((cut, 0xD81E), (launch, 0xD81F)):
        desc["cave"]["coolant_guard"] = dict(init=base, sample=base + SAMPLE,
                                             hook=hook, ect=ect, pending=pending, status=status)
