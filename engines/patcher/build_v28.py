"""SS1v2 only. Reassign CC7 operands in the pinned V27 program."""
from hashlib import sha256

from . import build_v20, build_v25, patch_ms41


# CPU addresses. Keep the native instruction widths, branches and timer reads.
# CC7 R0 (FAF2) aliases the interrupted T3 MAP lookup's R5. R1/R2 are
# scratch in this bank and the lookup does not use T3 R6/R7.
_NATIVE = (
    # Phase comparison needs R1 for the crank phase until CMPB. Load RL2 via R2.
    (0x3D9D4, "c2f080fa f44072b1", "c2f280fa f44272b1"),
    # Elapsed and next repeat times use R1 after the comparison.
    (0x3D9E8, "f2f052fe 22f060fa 46f0f22b", "f2f152fe 22f160fa 46f1f22b"),
    (0x3DA02, "c2f068fc 02f052fe f6f08cfe", "c2f168fc 02f152fe f6f18cfe"),
    # Publish the previous burn record through R2, with index and status in R1.
    (0x3DA1A, "c2f080fa 0000 d42066b1", "c2f180fa 0011 d42166b1"),
    (0x3DA28, "f2f09afc 9a0102a0 76f00001 0822 b802",
              "f2f19afc 9a0102a0 76f10001 0822 b812"),
)
# Test pending observations and validate the phase in R1. The longer path
# still uses both registers, so switch its existing PUSH/POP pair to R0.
_CAPTURE = (
    (0x3E876, "f2f034d8 7101 73f038d8 2d2f c2f080fa 4805 ed29 ecf1",
              "f2f134d8 7123 73f238d8 2d2f c2f180fa 4815 ed29 ecf0"),
    (0x3E8D8, "fcf1", "fcf0"),
)


def descriptors(family, stock):
    if family != "MS41.3":
        return ()
    if sha256(stock).hexdigest() != build_v20.REFERENCES[family]:
        raise ValueError("Expected the pinned SS1v2 full image")
    cut = build_v25._next(
        "ignition_cut_v27", 28,
        "Independent spark limiter with SS1v2 MAP sample preservation. "
        "Spark-cut fuel correction has no cycle or pulse-width ceiling. Check injector duty cycle.",
    )
    for pc, before, after in _NATIVE:
        cut["edits"].append(dict(off=pc ^ 0x4000, expect=before.replace(" ", ""),
                                 data=after.replace(" ", "")))
    coil, = (edit for edit in cut["edits"] if edit["off"] == (0x3E840 ^ 0x4000))
    body = bytearray.fromhex(coil["data"])
    for pc, before, after in _CAPTURE:
        start = (pc ^ 0x4000) - coil["off"]
        end = start + len(bytes.fromhex(before))
        if body[start:end] != bytes.fromhex(before):
            raise ValueError(f"Unexpected V27 capture code at {pc:#x}")
        body[start:end] = bytes.fromhex(after)
    coil.update(name="ignition_cut_v28_ms413_coil", data=body.hex())
    library = patch_ms41.load_patches()
    build_v20.validate(family, stock, (cut, library["launch_control_v25"]), library)
    cut.update(deprecated=True, superseded_by="ignition_cut_v29")
    return (cut,)


if __name__ == "__main__":
    build_v20.generate(descriptors, __doc__)
