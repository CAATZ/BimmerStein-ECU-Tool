#!/usr/bin/env python3
"""Build standalone or combined XML definitions for current patches.

Standalone output contains only BimmerStein patch controls.  Combined output
keeps the input definition byte-for-byte apart from the target ROM blocks.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import xml.etree.ElementTree as ET


HERE = Path(__file__).resolve().parent
DEFAULT_FRAGMENT = HERE / "ms412_ignition_cut_v33_launch_control_v30.xml"
DEFAULT_OUTPUT = HERE / "BimmerStein MS41 Patch Definitions.xml"
BEGIN = "<!-- OPENMS41 V33/V30 PATCH TABLES BEGIN -->"
END = "<!-- OPENMS41 V33/V30 PATCH TABLES END -->"
LEGACY_MARKERS = [
    ("<!-- OPENMS41 V32/V29 PATCH TABLES BEGIN -->",
     "<!-- OPENMS41 V32/V29 PATCH TABLES END -->"),
    ("<!-- OPENMS41 V31/V28 PATCH TABLES BEGIN -->",
     "<!-- OPENMS41 V31/V28 PATCH TABLES END -->"),
    ("<!-- OPENMS41 V30/V27 PATCH TABLES BEGIN -->",
     "<!-- OPENMS41 V30/V27 PATCH TABLES END -->"),
    ("<!-- OPENMS41 V29/V26 PATCH TABLES BEGIN -->",
     "<!-- OPENMS41 V29/V26 PATCH TABLES END -->"),
    ("<!-- OPENMS41 V27/V25 PATCH TABLES BEGIN -->",
     "<!-- OPENMS41 V27/V25 PATCH TABLES END -->"),
    ("<!-- OPENMS41 V27/V24 PATCH TABLES BEGIN -->",
     "<!-- OPENMS41 V27/V24 PATCH TABLES END -->"),
    ("<!-- OPENMS41 V26/V23 PATCH TABLES BEGIN -->",
     "<!-- OPENMS41 V26/V23 PATCH TABLES END -->"),
    ("<!-- OPENMS41 V25/V22 PATCH TABLES BEGIN -->",
     "<!-- OPENMS41 V25/V22 PATCH TABLES END -->"),
    ("<!-- OPENMS41 V24/V20 PATCH TABLES BEGIN -->",
     "<!-- OPENMS41 V24/V20 PATCH TABLES END -->"),
    ("<!-- OPENMS41 V23/V20 PATCH TABLES BEGIN -->",
     "<!-- OPENMS41 V23/V20 PATCH TABLES END -->"),
    ("<!-- OPENMS41 V21/V20 PATCH TABLES BEGIN -->",
     "<!-- OPENMS41 V21/V20 PATCH TABLES END -->"),
    ("<!-- OPENMS41 V20/V20 PATCH TABLES BEGIN -->",
     "<!-- OPENMS41 V20/V20 PATCH TABLES END -->"),
    ("<!-- OPENMS41 V19/V19 PATCH TABLES BEGIN -->",
     "<!-- OPENMS41 V19/V19 PATCH TABLES END -->"),
    ("<!-- OPENMS41 V18/V18 PATCH TABLES BEGIN -->",
     "<!-- OPENMS41 V18/V18 PATCH TABLES END -->"),
    ("<!-- OPENMS41 V17/V17 PATCH TABLES BEGIN -->",
     "<!-- OPENMS41 V17/V17 PATCH TABLES END -->"),
    ("<!-- OPENMS41 V16/V16 PATCH TABLES BEGIN -->",
     "<!-- OPENMS41 V16/V16 PATCH TABLES END -->"),
    ("<!-- OPENMS41 V14/V14 PATCH TABLES BEGIN -->",
     "<!-- OPENMS41 V14/V14 PATCH TABLES END -->"),
    ("<!-- OPENMS41 V11-V12/V12 PATCH TABLES BEGIN -->",
     "<!-- OPENMS41 V11-V12/V12 PATCH TABLES END -->"),
    ("<!-- OPENMS41 V10-V11/V11 PATCH TABLES BEGIN -->",
     "<!-- OPENMS41 V10-V11/V11 PATCH TABLES END -->"),
    (
        "<!-- OPENMS41 V10-V11/V10 PATCH TABLES BEGIN -->",
        "<!-- OPENMS41 V10-V11/V10 PATCH TABLES END -->",
    ),
    (
        "<!-- OPENMS41 V10-V11/V9 PATCH TABLES BEGIN -->",
        "<!-- OPENMS41 V10-V11/V9 PATCH TABLES END -->",
    ),
    (
        "<!-- OPENMS41 V10-V11/V8 PATCH TABLES BEGIN -->",
        "<!-- OPENMS41 V10-V11/V8 PATCH TABLES END -->",
    ),
    (
        "<!-- OPENMS41 V10-V11/V7 PATCH TABLES BEGIN -->",
        "<!-- OPENMS41 V10-V11/V7 PATCH TABLES END -->",
    ),
    (
        "<!-- OPENMS41 V10/V7 PATCH TABLES BEGIN -->",
        "<!-- OPENMS41 V10/V7 PATCH TABLES END -->",
    ),
    (
        "<!-- OPENMS41 V9/V7 PATCH TABLES BEGIN -->",
        "<!-- OPENMS41 V9/V7 PATCH TABLES END -->",
    ),
    (
        "<!-- OPENMS41 V7/V4 PATCH TABLES BEGIN -->",
        "<!-- OPENMS41 V7/V4 PATCH TABLES END -->",
    ),
    (
        "<!-- OPENMS41 V6/V4 PATCH TABLES BEGIN -->",
        "<!-- OPENMS41 V6/V4 PATCH TABLES END -->",
    ),
    (
        "<!-- OPENMS41 V6/V3 PATCH TABLES BEGIN -->",
        "<!-- OPENMS41 V6/V3 PATCH TABLES END -->",
    ),
]
ROM_RE = re.compile(r"<rom\b[^>]*>.*?</rom>", re.DOTALL | re.IGNORECASE)
ADDRESS_RE = re.compile(r'(storageaddress\s*=\s*")0x([0-9a-f]+)(")', re.IGNORECASE)

DTD = """<!DOCTYPE roms [
<!ELEMENT roms ( rom+ ) >
<!ELEMENT rom ( romid, table+ ) >
<!ATTLIST rom base CDATA #IMPLIED>
<!ELEMENT romid ( xmlid, internalidaddress, internalidstring, caseid?, ecuid, year, market, make, model, submodel, transmission, flashmethod?, memmodel, filesize, obsolete? ) >
<!ELEMENT xmlid (#PCDATA) >
<!ELEMENT internalidaddress (#PCDATA) >
<!ELEMENT internalidstring (#PCDATA) >
<!ELEMENT caseid (#PCDATA) >
<!ELEMENT ecuid (#PCDATA) >
<!ELEMENT year (#PCDATA) >
<!ELEMENT market (#PCDATA) >
<!ELEMENT make (#PCDATA) >
<!ELEMENT model (#PCDATA) >
<!ELEMENT submodel (#PCDATA) >
<!ELEMENT transmission (#PCDATA) >
<!ELEMENT flashmethod (#PCDATA) >
<!ELEMENT memmodel (#PCDATA) >
<!ELEMENT filesize (#PCDATA) >
<!ELEMENT obsolete (#PCDATA) >
<!ELEMENT table ( #PCDATA | scaling | table | description | data | state )* >
<!ATTLIST table type NMTOKENS #IMPLIED name CDATA #IMPLIED category CDATA #IMPLIED storagetype CDATA #IMPLIED endian (little | big) #IMPLIED sizex CDATA #IMPLIED sizey CDATA #IMPLIED userlevel (1 | 2 | 3 | 4 | 5) #IMPLIED logparam CDATA #IMPLIED storageaddress CDATA #IMPLIED >
<!ELEMENT scaling EMPTY >
<!ATTLIST scaling units CDATA #REQUIRED expression CDATA #REQUIRED to_byte CDATA #REQUIRED format CDATA #REQUIRED fineincrement CDATA #REQUIRED coarseincrement CDATA #REQUIRED >
<!ELEMENT description (#PCDATA) >
<!ELEMENT data (#PCDATA) >
<!ELEMENT state (#PCDATA) >
<!ATTLIST state name CDATA #REQUIRED data CDATA #REQUIRED >
]>"""

VANOS_TABLE_TEMPLATE = """<table type="2D" name="VANOS Retrofit - Minimum RPM (Closed Throttle)" category="VANOS Retrofit" storagetype="uint8" sizey="1" storageaddress="{address}">
  <scaling units="{units}" expression="x*32" to_byte="x/32" format="0" fineincrement="32" coarseincrement="320" />
  <table type="Static Y Axis" name="Engage Above" sizey="1"><data>RPM</data></table>
  <description>{description}</description>
</table>"""
VANOS_TABLE_MS410 = VANOS_TABLE_TEMPLATE.format(
    address="0x3000", units="RPM",
    description="MS41.0 VANOSRT3 uses every value as a minimum RPM for closed-throttle VANOS engagement, including 8160 (raw 0xFF).",
)
VANOS_TABLE_MS410_V3 = VANOS_TABLE_TEMPLATE.format(
    address="0x3000", units="RPM (8160 = Original VANOS logic)",
    description="MS41.0 VANOSRT5 uses the original closed-throttle VANOS logic at 8160 (raw 0xFF). Values from 0 to 8128 RPM set the minimum in 32 RPM steps.",
)
VANOS_TABLE_MS411 = VANOS_TABLE_TEMPLATE.format(
    address="0x3720",
    units="RPM",
    description="MS41.1 VANOSRT2 uses every value as a minimum RPM for closed-throttle VANOS engagement, including 8160 (raw 0xFF).",
)
VANOS_TABLE_MS411_V2 = VANOS_TABLE_TEMPLATE.format(
    address="0x3720",
    units="RPM (8160 = Original VANOS logic)",
    description="MS41.1 VANOSRT4 uses the original closed-throttle VANOS logic at 8160 (raw 0xFF). Values from 0 to 8128 RPM set the minimum in 32 RPM steps.",
)

MS410_ADDRESS_MAP = {
    0x2A65: 0x3010, 0x2A66: 0x3011, 0x2A67: 0x3012, 0x2A68: 0x3013,
    0x2A6A: 0x3015, 0x2A6B: 0x3016,
    **{0x352C + index: 0x3020 + index for index in range(25)},
}
MS411_ADDRESS_MAP = {
    0x2A65: 0x3700, 0x2A66: 0x3701, 0x2A67: 0x3702, 0x2A68: 0x3703,
    0x2A6A: 0x3705, 0x2A6B: 0x3706,
    **{0x353C + index: 0x3730 + index for index in range(9)},
    **{0x352C + index: 0x3710 + index for index in range(16)},
}
MS413_ADDRESS_MAP = {
    0x352C + index: 0x47E0 + index for index in range(25)
}

IGNITION_LAUNCH_VARIANTS = (
    ("BIMMERSTEIN_MS413_SS1V2_24K", "33BB", "SS1v2", "SHINDE1", "MS41.3 SS1v2 + BimmerStein patches (24KB)", "24kb", False, MS413_ADDRESS_MAP),
    ("BIMMERSTEIN_MS413_SS1V2_256K", "173BB", "SS1v2", "SHINDE1", "MS41.3 SS1v2 + BimmerStein patches (256KB)", "256kb", True, MS413_ADDRESS_MAP),
    ("BIMMERSTEIN_MS412_ID12_24K", "E", "12", "1406464", "MS41.2 ID12 + BimmerStein patches (24KB)", "24kb", False, None),
    ("BIMMERSTEIN_MS412_ID12_256K", "1400E", "12", "1406464", "MS41.2 ID12 + BimmerStein patches (256KB)", "256kb", True, None),
    ("BIMMERSTEIN_MS410_ID41_24K", "E", "41", "1429861", "MS41.0 1429861 + BimmerStein patches (24KB)", "24kb", False, MS410_ADDRESS_MAP),
    ("BIMMERSTEIN_MS410_ID41_256K", "1400E", "41", "1429861", "MS41.0 1429861 + BimmerStein patches (256KB)", "256kb", True, MS410_ADDRESS_MAP),
    ("BIMMERSTEIN_MS411_ID60_24K", "E", "60", "1437806", "MS41.1 1437806 + BimmerStein patches (24KB)", "24kb", False, MS411_ADDRESS_MAP),
    ("BIMMERSTEIN_MS411_ID60_256K", "1400E", "60", "1437806", "MS41.1 1437806 + BimmerStein patches (256KB)", "256kb", True, MS411_ADDRESS_MAP),
)

VANOS_VARIANTS = (
    ("BIMMERSTEIN_MS410_VANOSRT3_24K", "3008", "VANOSRT3", "1429861", "MS41.0 1429861 + VANOS V2 / VANOSRT3 (24KB)", "24kb", False, MS410_ADDRESS_MAP, VANOS_TABLE_MS410),
    ("BIMMERSTEIN_MS410_VANOSRT3_256K", "17008", "VANOSRT3", "1429861", "MS41.0 1429861 + VANOS V2 / VANOSRT3 (256KB)", "256kb", True, MS410_ADDRESS_MAP, VANOS_TABLE_MS410),
    ("BIMMERSTEIN_MS410_VANOSRT5_24K", "3008", "VANOSRT5", "1429861", "MS41.0 1429861 + VANOS V3 / VANOSRT5 (24KB)", "24kb", False, MS410_ADDRESS_MAP, VANOS_TABLE_MS410_V3),
    ("BIMMERSTEIN_MS410_VANOSRT5_256K", "17008", "VANOSRT5", "1429861", "MS41.0 1429861 + VANOS V3 / VANOSRT5 (256KB)", "256kb", True, MS410_ADDRESS_MAP, VANOS_TABLE_MS410_V3),
    ("BIMMERSTEIN_MS411_VANOSRT2_24K", "3728", "VANOSRT2", "1437806", "MS41.1 1437806 + VANOSRT2 (24KB)", "24kb", False, MS411_ADDRESS_MAP, VANOS_TABLE_MS411),
    ("BIMMERSTEIN_MS411_VANOSRT2_256K", "17728", "VANOSRT2", "1437806", "MS41.1 1437806 + VANOSRT2 (256KB)", "256kb", True, MS411_ADDRESS_MAP, VANOS_TABLE_MS411),
    ("BIMMERSTEIN_MS411_VANOSRT4_24K", "3728", "VANOSRT4", "1437806", "MS41.1 1437806 + VANOS V2 / VANOSRT4 (24KB)", "24kb", False, MS411_ADDRESS_MAP, VANOS_TABLE_MS411_V2),
    ("BIMMERSTEIN_MS411_VANOSRT4_256K", "17728", "VANOSRT4", "1437806", "MS41.1 1437806 + VANOS V2 / VANOSRT4 (256KB)", "256kb", True, MS411_ADDRESS_MAP, VANOS_TABLE_MS411_V2),
)


def full_read_address(storage_address: int) -> int:
    """Map a 24 KB calibration storage address to a 256 KB full-read offset."""
    return (0x10000 + int(storage_address)) ^ 0x4000


def _metadata(block: str) -> tuple[str, str]:
    xmlid = re.search(r"<xmlid>\s*([^<]+?)\s*</xmlid>", block, re.IGNORECASE)
    filesize = re.search(r"<filesize>\s*([^<]+?)\s*</filesize>", block, re.IGNORECASE)
    return (
        xmlid.group(1).strip() if xmlid else "",
        filesize.group(1).strip().lower() if filesize else "",
    )


def _tables_only(fragment: str) -> str:
    # The standalone fragment's opening usage comment does not belong inside
    # each ROM. Keep the actual table XML and its descriptions unchanged.
    return re.sub(r"^\s*<!--.*?-->\s*", "", fragment, count=1, flags=re.DOTALL)


def _for_full_read(fragment: str) -> str:
    def replace(match: re.Match[str]) -> str:
        mapped = full_read_address(int(match.group(2), 16))
        return f'{match.group(1)}0x{mapped:X}{match.group(3)}'

    return ADDRESS_RE.sub(replace, fragment)


def _remap_addresses(fragment: str, address_map: dict[int, int] | None) -> str:
    if address_map == MS413_ADDRESS_MAP:
        fragment = fragment.replace("Ignition Cut V27", "Ignition Cut V28")
        fragment = fragment.replace("shared V27 engine", "shared V28 engine")
    if address_map == MS411_ADDRESS_MAP:
        fragment = fragment.replace("Launch Control V20", "Launch Control V21")
        fragment = fragment.replace("91.67% of the cycle", "81.25% of the cycle")
    if not address_map:
        return fragment

    def replace(match: re.Match[str]) -> str:
        address = int(match.group(2), 16)
        mapped = address_map.get(address, address)
        return f'{match.group(1)}0x{mapped:X}{match.group(3)}'

    return ADDRESS_RE.sub(replace, fragment)


def _ms410_controls(fragment: str) -> str:
    return (
        fragment
        .replace("SIR fd60.9", "MS41.0 FD51.1")
        .replace("SIR fd60.8", "MS41.0 FD51.0")
        .replace("SIR fd60.7", "MS41.0 FD50.7")
        .replace(
            '<scaling units="TPS%" expression="x*.47" to_byte="x/.47" format="0.00" fineincrement="0.47" coarseincrement="4.7" />',
            '<scaling units="° throttle" expression="x*0.46862745098039" to_byte="x/0.46862745098039" format="0.00" fineincrement="0.46862745098039" coarseincrement="4.6862745098039" />',
        )
        .replace("<data>TPS%</data>", "<data>° throttle</data>")
        .replace("Continuous throttle gate.", "Continuous throttle-angle gate (exact MS41.0 ID41 scale).")
    )


def _payload(
    fragment: str,
    *,
    full_read: bool,
    address_map: dict[int, int] | None = None,
) -> str:
    tables = _tables_only(fragment).strip()
    tables = _remap_addresses(tables, address_map)
    owners = []
    for title in ("Ignition Cut", "Launch Control"):
        version = re.search(re.escape(title) + r" (V\d+)\b", tables)
        owners.append(title + (" " + version.group(1) if version else ""))
    if full_read:
        tables = _for_full_read(tables)
    address_note = (
        "256 KB full-read addresses use fo(SA) = (0x10000 + SA) XOR 0x4000."
        if full_read
        else "24 KB calibration-relative addresses."
    )
    return (
        f"{BEGIN}\n"
        f"<!-- {' + '.join(owners)} controls. "
        f"{address_note} -->\n"
        f"{tables}\n"
        f"{END}"
    )


def _rom(
    *, xmlid: str, id_address: str, id_string: str, ecuid: str,
    submodel: str, filesize: str, tables: str,
) -> str:
    return f"""<rom>
  <romid>
    <xmlid>{xmlid}</xmlid>
    <internalidaddress>{id_address}</internalidaddress>
    <internalidstring>{id_string}</internalidstring>
    <ecuid>{ecuid}</ecuid>
    <year>1996-1999</year>
    <market>All</market>
    <make>BMW</make>
    <model>E36/E39/Z3</model>
    <submodel>{submodel}</submodel>
    <transmission>MT/AT</transmission>
    <memmodel>80C166W-M-T3</memmodel>
    <filesize>{filesize}</filesize>
  </romid>
{tables}
</rom>"""


def build_standalone_definition(fragment: str) -> str:
    """Return a complete definition containing only patch-added calibrations."""
    patch_tables = _tables_only(fragment).strip()
    roms = []
    # Marker-specific blocks come first so a VANOS-patched partial/full image
    # wins over the generic CAL-ID entry and exposes all applicable controls.
    for (
        xmlid, id_address, id_string, ecuid, submodel, filesize, full_read,
        address_map, vanos_table,
    ) in VANOS_VARIANTS:
        tables = f"{_remap_addresses(patch_tables, address_map)}\n\n{vanos_table}"
        if "MS410" in xmlid:
            tables = _ms410_controls(tables)
        if full_read:
            tables = _for_full_read(tables)
        roms.append(_rom(
            xmlid=xmlid, id_address=id_address, id_string=id_string,
            ecuid=ecuid, submodel=submodel, filesize=filesize, tables=tables,
        ))
    for (
        xmlid, id_address, id_string, ecuid, submodel, filesize, full_read,
        address_map,
    ) in IGNITION_LAUNCH_VARIANTS:
        tables = _remap_addresses(patch_tables, address_map)
        if "MS410" in xmlid:
            tables = _ms410_controls(tables)
        if full_read:
            tables = _for_full_read(tables)
        roms.append(_rom(
            xmlid=xmlid, id_address=id_address, id_string=id_string,
            ecuid=ecuid, submodel=submodel, filesize=filesize, tables=tables,
        ))
    result = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f"{DTD}\n"
        "<!-- Patch-only definition. Install the matching firmware patch before editing. -->\n"
        "<roms>\n\n"
        + "\n\n".join(roms)
        + "\n\n</roms>\n"
    )
    ET.fromstring(result)
    return result


def inject_definition(source: str, fragment: str) -> str:
    """Return *source* with one current patch block in each supported ROM."""
    wanted = {
        ("SS1v2", "24kb"): MS413_ADDRESS_MAP,
        ("12", "24kb"): None,
        ("12", "256kb"): None,
    }
    found: set[tuple[str, str]] = set()

    def inject(block_match: re.Match[str]) -> str:
        block = block_match.group(0)
        key = _metadata(block)
        if key not in wanted:
            return block
        found.add(key)
        replacement = _payload(
            fragment,
            full_read=(key[1] == "256kb"),
            address_map=wanted[key],
        )
        for begin, end in [(BEGIN, END), *LEGACY_MARKERS]:
            marked = re.compile(
                re.escape(begin) + r".*?" + re.escape(end),
                re.DOTALL,
            )
            if marked.search(block):
                return marked.sub(replacement, block, count=1)
        if "Ignition Cut - Switch Input" in block or "LC - Switch / Mode" in block:
            raise ValueError(
                f"{key[0]} {key[1]} already contains unmarked patch tables; "
                "remove the old definitions before rebuilding"
            )
        return re.sub(r"\s*</rom>\s*$", f"\n\n{replacement}\n\n</rom>", block)

    result = ROM_RE.sub(inject, source)
    missing = sorted(set(wanted) - found)
    if missing:
        raise ValueError(f"definition is missing target ROM blocks: {missing}")

    # Validate the generated artifact as a complete XML definition, including
    # its internal DTD. ElementTree accepts the DOCTYPE declarations in source.
    ET.fromstring(result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "paths", type=Path, nargs="*",
        help="standalone: [output]; combined: source output",
    )
    parser.add_argument("--fragment", type=Path, default=DEFAULT_FRAGMENT)
    parser.add_argument(
        "--standalone", action="store_true",
        help=f"write a patch-only definition (default output: {DEFAULT_OUTPUT.name})",
    )
    args = parser.parse_args()

    fragment = args.fragment.read_text(encoding="utf-8")
    if args.standalone:
        if len(args.paths) > 1:
            parser.error("--standalone accepts at most one output path")
        output = args.paths[0] if args.paths else DEFAULT_OUTPUT
        result = build_standalone_definition(fragment)
    else:
        if len(args.paths) != 2:
            parser.error("combined mode requires source and output paths")
        source, output = args.paths
        result = inject_definition(source.read_text(encoding="utf-8-sig"), fragment)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(result, encoding="utf-8", newline="")
    print(f"wrote {output} ({len(result.encode('utf-8'))} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
