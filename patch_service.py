"""Typed service layer between application workflows and the internal patch module.

Filters the patch library to a base image's detected version, computes byte
collisions for a selection (so the UI can gray out incompatible patches), and
delegates the actual compose to engines.patcher.patch_ms41.build. Pure logic —
no Qt, no file I/O.
"""
import hashlib
import json
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import checksum
from ms41 import MS41ECU
from engines.patcher import patch_ms41

PatchError = patch_ms41.PatchError

# These patches belong to the installation/TOP image builders, not the general
# Patches-tab catalogue.
PATCH_TAB_HIDDEN_IDS = frozenset({
    "door_0x43", "door_0x43_ms410", "door_0x43_ms411",
    "top_ds2_guard",
})


_SWITCH_INPUT_CHOICES = (
    ("off", "Off", 0xFF),
    ("always", "Always on (RPM limiter)", 0x00),
    ("pin80", "Switch - Pin 80", 0x01),
    ("pin81", "Switch - Pin 81", 0x02),
    ("pin82", "Switch - Pin 82", 0x04),
)
_LAUNCH_INPUT_CHOICES = tuple(
    (value, "Always (no switch)" if value == "always" else label, raw)
    for value, label, raw in _SWITCH_INPUT_CHOICES
)

# Native tune scalars consumed by Launch V11's family-specific A/B hooks.
# These are storage addresses; full-ROM file offsets apply the flash bus XOR.
_NATIVE_FUEL_HYSTERESIS = {
    "MS41.0": {"LC_FUEL_HYST_A": 0x01D2, "LC_FUEL_HYST_B": 0x01D1},
    "MS41.1": {"LC_FUEL_HYST_A": 0x02DA, "LC_FUEL_HYST_B": 0x02D9},
    "MS41.2": {"LC_FUEL_HYST_A": 0x02BA, "LC_FUEL_HYST_B": 0x02B9},
    "MS41.3": {"LC_FUEL_HYST_A": 0x02BA, "LC_FUEL_HYST_B": 0x02B9},
}

# Only patch-owned, user-facing controls belong here. Descriptor ``cave.cals``
# also contains internal markers; keeping this allow-list separate prevents a
# UI or caller from turning every symbolic address into a write primitive.
_EDITABLE_PARAMETER_FAMILIES = {
    "ignition_cut_v10": (
        {
            "id": "CUTSW", "label": "Switch input", "kind": "choice",
            "codec": "choice", "choices": _SWITCH_INPUT_CHOICES,
            "description": "Arms the standalone ignition-cut limiter.",
        },
        {
            "id": "CUTRPM", "label": "RPM limit", "kind": "number",
            "codec": "rpm_u8", "units": "RPM", "minimum": "0",
            "maximum": "8160", "step": "32", "decimals": 0,
            "description": "Spark-cut threshold, stored in 32 RPM steps.",
        },
        {
            "id": "CUT_HYST", "label": "RPM hysteresis", "kind": "number",
            "codec": "rpm_hysteresis_u8", "units": "RPM", "minimum": "0",
            "maximum": "8128", "step": "32", "decimals": 0,
            "specials": (("@legacy_zero", "Legacy zero hysteresis", 0xFF),),
            "description": (
                "Spark resumes strictly below cut RPM minus this amount. A value at or "
                "above cut RPM uses zero hysteresis. This does not change the timing range."
            ),
        },
        {
            "id": "CUT_IPW", "label": "Fixed injector pulse width",
            "kind": "number", "codec": "ipw_u16le", "units": "ms",
            "minimum": "0", "maximum": "349.95156", "step": "0.00534",
            "decimals": 5,
            "specials": (("@stock", "Preserve stock injection", 0xFFFF),),
            "description": (
                "Injector base pulse width while standalone spark cut is active. Zero is "
                "a valid zero base pulse, not Preserve stock injection; native scheduling "
                "and injector corrections still apply. Native fuel cuts can still stop injection. "
                "This does not set fueling throughout the timing range. Preserve stock injection "
                "uses the ECU's normally calculated pulse width."
            ),
        },
    ),
    "launch_control_v11": (
        {
            "id": "LC_SW", "label": "Switch / mode", "kind": "choice",
            "codec": "choice", "choices": _LAUNCH_INPUT_CHOICES,
            "description": (
                "Always needs no switch. All enabled modes respect arming speed, "
                "maximum speed, and minimum throttle."
            ),
        },
        {
            "id": "LC_CUTTYPE", "label": "Cut type", "kind": "choice",
            "codec": "choice", "choices": (
                ("fuel", "Fuel cut (stock injector limiter)", 0x00),
                ("ignition", "Ignition cut (shared ignition engine)", 0x01),
            ),
            "description": "Selects the launch limiter strategy.",
        },
        {
            "id": "LC_CLUTCHPOL", "label": "Clutch polarity", "kind": "choice",
            "codec": "choice", "choices": (
                ("active_high", "Active-high (depressed = 5V)", 0x00),
                ("active_low", "Active-low (depressed = 0V)", 0x01),
            ),
            "description": (
                "Electrical sense of the clutch or toggle input; ignored by Always mode. "
                "Input release retains the latch until the speed or throttle release condition."
            ),
        },
        {
            "id": "LC_MAXRPM", "label": "Soft cut RPM", "kind": "number",
            "codec": "rpm_u8", "units": "RPM", "minimum": "0",
            "maximum": "8160", "step": "32", "decimals": 0,
            "description": (
                "Fuel mode uses the lower of this and the native soft limit, independently of hard RPM. "
                "Fuel-return settings use this effective soft RPM. Ignition mode cuts spark here."
            ),
        },
        {
            "id": "LC_ARMSPEED", "label": "Arm speed", "kind": "number",
            "codec": "u8", "units": "km/h", "minimum": "1",
            "maximum": "255", "step": "1", "decimals": 0,
            "description": (
                "A cleared launch latch can arm below this integer speed. "
                "1 km/h permits arming only at a reported speed of 0 km/h."
            ),
        },
        {
            "id": "LC_MAXSPEED", "label": "Maximum speed", "kind": "number",
            "codec": "u8", "units": "km/h", "minimum": "0",
            "maximum": "255", "step": "1", "decimals": 0,
            "description": "Releases the launch latch at this speed.",
        },
        {
            "id": "LC_MINTPS", "label": "Minimum throttle", "kind": "number",
            "codec": "tps_u8", "units": "%", "minimum": "0",
            "maximum": "119.85", "step": "0.47", "decimals": 2,
            "description": "Clears the launch latch below this throttle value.",
        },
        {
            "id": "LC_HARDRPM", "label": "Hard cut RPM", "kind": "number",
            "codec": "rpm_reserved_u8", "units": "RPM", "minimum": "0",
            "maximum": "8128", "step": "32", "decimals": 0,
            "specials": (("@auto", "Automatic", 0xFF),),
            "description": (
                "Independent fuel hard threshold, capped by the native hard limit. It may be below "
                "soft RPM; fuel-return thresholds still derive from effective soft RPM. Automatic "
                "uses soft + 96 RPM with the same cap. Ignition mode ignores it."
            ),
        },
        {
            "id": "LC_FUEL_HYST_B", "label": "Fuel hysteresis B",
            "kind": "number", "codec": "rpm_reserved_u8", "units": "RPM",
            "minimum": "0", "maximum": "8128", "step": "32", "decimals": 0,
            "specials": (("@stock", "Follow stock", 0xFF),),
            "description": (
                "Fuel mode only: gradual recovery below effective soft RPM minus this "
                "amount, floored at zero. A's immediate clear takes priority. Follow stock uses "
                "the tune's native Hysteresis B. Native limiter protection takes priority."
            ),
        },
        {
            "id": "LC_FUEL_HYST_A", "label": "Fuel hysteresis A",
            "kind": "number", "codec": "rpm_reserved_u8", "units": "RPM",
            "minimum": "0", "maximum": "8128", "step": "32", "decimals": 0,
            "specials": (("@stock", "Follow stock", 0xFF),),
            "description": (
                "Fuel mode only: immediate limiter clear below effective soft RPM minus "
                "this amount, floored at zero. Follow stock uses the tune's native Hysteresis A. "
                "A and B are independent. Native limiter protection takes priority."
            ),
        },
        {
            "id": "LC_HYST", "label": "Ignition RPM hysteresis",
            "kind": "number", "codec": "rpm_hysteresis_u8", "units": "RPM",
            "minimum": "0", "maximum": "8128", "step": "32", "decimals": 0,
            "specials": (("@legacy_zero", "Legacy zero hysteresis", 0xFF),),
            "description": (
                "Launch spark cut releases below soft RPM minus this amount. "
                "A value at or above soft RPM uses zero hysteresis. Fuel mode ignores it."
            ),
        },
        {
            "id": "LC_IPW", "label": "Ignition fixed injector pulse width",
            "kind": "number", "codec": "ipw_u16le", "units": "ms",
            "minimum": "0", "maximum": "349.95156", "step": "0.00534",
            "decimals": 5,
            "specials": (("@stock", "Preserve stock injection", 0xFFFF),),
            "description": (
                "Injector base pulse width while launch spark cut is active. Zero is "
                "a valid zero base pulse, not Preserve stock injection; native scheduling "
                "and injector corrections still apply. Native fuel cuts can still stop injection. "
                "This does not set fueling throughout the timing range. Preserve stock injection "
                "uses the ECU's normally calculated pulse width. Fuel mode ignores this setting."
            ),
        },
    ),
    "vanos_minrpm": (
        {
            "id": "VANOSRPM", "label": "Minimum RPM (closed throttle)",
            "kind": "number", "codec": "rpm_reserved_u8", "units": "RPM",
            "minimum": "0", "maximum": "8128", "step": "32", "decimals": 0,
            "specials": (("@stock", "Stock behavior", 0xFF),),
            "description": "Minimum RPM for closed-throttle VANOS engagement.",
        },
    ),
}


_EDITABLE_PARAMETER_FAMILIES["launch_control_v12"] = (
    _EDITABLE_PARAMETER_FAMILIES["launch_control_v11"] + ({
        "id": "LC_IGN_ANGLE", "label": "Fuel-cut ignition angle",
        "kind": "number", "codec": "launch_angle_u8", "units": "° BTDC",
        "minimum": "-23.625", "maximum": "0", "step": "0.375",
        "offset": "-23.625", "decimals": 3,
        "specials": (("@off", "Off", 0xFF),),
        "description": (
            "Optional fixed ignition angle in fuel-cut mode. Negative values are after TDC; "
            "0 is TDC. Starts at the first launch fuel-cut threshold and holds through fuel "
            "recovery until fuel is fully restored and RPM is below that threshold. "
            "Input release, speed/throttle release, native limiter priority, and native "
            "fault or knock protection restore normal timing. Off keeps normal ECU timing. "
            "Ignition-cut mode ignores this setting."
        ),
    },)
)

for _family, _parent, _range_id, _angle_id, _limit in (
        ("ignition_cut_v14", "ignition_cut_v10", "CUT_RETARD_RANGE", "CUT_IGN_ANGLE", "RPM limit"),
        ("launch_control_v14", "launch_control_v12", "LC_RETARD_RANGE", "LC_CUT_IGN_ANGLE", "Soft cut RPM")):
    _EDITABLE_PARAMETER_FAMILIES[_family] = _EDITABLE_PARAMETER_FAMILIES[_parent] + (
        {
            "id": _range_id, "label": "Ignition retard range", "kind": "number",
            "codec": "rpm_u8", "units": "RPM", "minimum": "0", "maximum": "8128",
            "step": "32", "decimals": 0,
            "description": (
                f"Fixed timing starts at {_limit} minus this range. Uses 32 RPM steps; "
                "192 RPM is the initial range. With the angle enabled, the range must be "
                "positive and smaller than the cut RPM. This does not change cut hysteresis."
            ),
        },
        {
            "id": _angle_id, "label": "Ignition-cut fixed angle", "kind": "number",
            "codec": "launch_angle_u8", "units": "° BTDC", "minimum": "-23.625",
            "maximum": "0", "step": "0.375", "offset": "-23.625", "decimals": 3,
            "specials": (("@off", "Off", 0xFF),),
            "description": (
                "Optional absolute ignition angle in the retard range, including firing "
                "between spark cuts. Negative values mean after TDC; 0 is TDC. This is "
                "a fixed angle, not a degree subtraction. Off retains normal timing. "
                "Native protection takes priority."
                + (" Launch fuel mode ignores this control." if _angle_id.startswith("LC_") else "")
            ),
        },
    )

_EDITABLE_PARAMETER_FAMILIES["ignition_cut_v15"] = _EDITABLE_PARAMETER_FAMILIES["ignition_cut_v14"]
_EDITABLE_PARAMETER_FAMILIES["launch_control_v15"] = _EDITABLE_PARAMETER_FAMILIES["launch_control_v14"]
_EDITABLE_PARAMETER_FAMILIES["ignition_cut_v16"] = _EDITABLE_PARAMETER_FAMILIES["ignition_cut_v14"]
_EDITABLE_PARAMETER_FAMILIES["launch_control_v16"] = _EDITABLE_PARAMETER_FAMILIES["launch_control_v14"]
_EDITABLE_PARAMETER_FAMILIES["ignition_cut_v17"] = _EDITABLE_PARAMETER_FAMILIES["ignition_cut_v14"]
_EDITABLE_PARAMETER_FAMILIES["launch_control_v17"] = _EDITABLE_PARAMETER_FAMILIES["launch_control_v14"]
_EDITABLE_PARAMETER_FAMILIES["ignition_cut_v18"] = _EDITABLE_PARAMETER_FAMILIES["ignition_cut_v14"]
_EDITABLE_PARAMETER_FAMILIES["launch_control_v18"] = _EDITABLE_PARAMETER_FAMILIES["launch_control_v14"]
for _family in ("ignition_cut_v17", "launch_control_v17", "ignition_cut_v18", "launch_control_v18"):
    _EDITABLE_PARAMETER_FAMILIES[_family] = tuple(
        {**parameter, "description": parameter["description"].replace(
            "fault or knock protection restore normal timing.", "faults restore normal timing.")
         + " The final angle is the later of this setting and native protected timing."
         + " Knock learning waits through cut/retard activity and fresh-sample recovery."}
        if parameter["id"] in ("CUT_IGN_ANGLE", "LC_IGN_ANGLE", "LC_CUT_IGN_ANGLE") else parameter
        for parameter in _EDITABLE_PARAMETER_FAMILIES[_family])

for _family in ("ignition_cut_v18", "launch_control_v18"):
    _EDITABLE_PARAMETER_FAMILIES[_family] = tuple(
        {**parameter, "description": parameter["description"]
         + " Uses native fueling if the requested pulse cannot fit the validated timing interval."}
        if parameter["id"] in ("CUT_IPW", "LC_IPW") else parameter
        for parameter in _EDITABLE_PARAMETER_FAMILIES[_family])

_EDITABLE_PARAMETER_FAMILIES["ignition_cut_v19"] = _EDITABLE_PARAMETER_FAMILIES["ignition_cut_v18"]
_EDITABLE_PARAMETER_FAMILIES["launch_control_v19"] = _EDITABLE_PARAMETER_FAMILIES["launch_control_v18"]
_EDITABLE_PARAMETER_FAMILIES["ignition_cut_v20"] = _EDITABLE_PARAMETER_FAMILIES["ignition_cut_v19"]
_EDITABLE_PARAMETER_FAMILIES["ignition_cut_v21"] = _EDITABLE_PARAMETER_FAMILIES["ignition_cut_v20"]
_EDITABLE_PARAMETER_FAMILIES["ignition_cut_v22"] = _EDITABLE_PARAMETER_FAMILIES["ignition_cut_v20"]
_EDITABLE_PARAMETER_FAMILIES["ignition_cut_v23"] = _EDITABLE_PARAMETER_FAMILIES["ignition_cut_v22"]
_EDITABLE_PARAMETER_FAMILIES["ignition_cut_v24"] = _EDITABLE_PARAMETER_FAMILIES["ignition_cut_v23"]
_EDITABLE_PARAMETER_FAMILIES["launch_control_v20"] = _EDITABLE_PARAMETER_FAMILIES["launch_control_v19"]
_EDITABLE_PARAMETER_FAMILIES["launch_control_v21"] = _EDITABLE_PARAMETER_FAMILIES["launch_control_v20"]


def _limiter_controls(previous, prefix, *, uncapped=False, switch_release=False):
    for spec in _EDITABLE_PARAMETER_FAMILIES[previous]:
        name = spec["id"]
        if switch_release and name == "LC_CLUTCHPOL":
            yield dict(spec, description="Select the electrical level that activates the clutch or switch.")
            yield dict(id="LC_RELEASE", label="Launch release", kind="choice", codec="choice",
                       choices=(("hold", "Hold through rollout", 255), ("switch", "Release with switch", 0)),
                       description="Choose whether Launch stays armed when you release the switch. "
                                   "Speed, throttle and fault checks still apply.")
        elif name.endswith("_IPW"):
            yield dict(id=prefix + "_FUEL_PCT", label="Spark-cut fuel correction",
                       kind="number", codec="fuel_q12", units="%", minimum="-80", maximum="80",
                       step="1", decimals=0, description="Applies to native bank demand before latency during spark cut. "
                       "Zero keeps native fuel. " + (
                           "The patch does not limit pulse duration. Check injector capacity and duty cycle."
                           if uncapped else "Extra fuel is limited by the sequential injection window."))
        elif name.endswith("_RETARD_RANGE"):
            yield dict(spec, label="Timing range", minimum="32",
                       description="Starts this far below cut RPM. Progressive reaches full retard one "
                                   "32 RPM step before cut. A 32 RPM range applies the full request.")
        elif name.endswith("_IGN_ANGLE"):
            fuel = name == "LC_IGN_ANGLE"
            owner = "LC_FUEL" if fuel else prefix
            yield dict(id=owner + "_MODE", label="Fuel-cut timing" if fuel else "Spark-cut timing",
                       kind="choice", codec="choice",
                       choices=(("off", "Off", 255), ("relative", "Relative", 1), ("absolute", "Absolute", 0)),
                       description="Relative subtracts from protected timing. Absolute only limits advance."
                                   + (" Fuel-cut timing applies immediately." if fuel else ""))
            if not fuel:
                yield dict(id=owner + "_TRANSITION", label="Transition", kind="choice", codec="choice",
                           choices=(("immediate", "Immediate", 0), ("progressive", "Progressive", 1)),
                           description="Apply the full request on entry or ramp it linearly with RPM.")
            yield dict(id=owner + "_REL", label="Relative retard", kind="number", codec="u8",
                       units="°", minimum="0.375", maximum="24", step="0.375", decimals=3,
                       description="Degrees subtracted from the protected native angle.")
            yield dict(spec, label="Absolute cap", codec="cap_u8", maximum="24", specials=(),
                       description="Maximum advance. Negative values are after TDC. Later native timing wins.")
        else:
            yield spec


_EDITABLE_PARAMETER_FAMILIES["ignition_cut_v25"] = tuple(_limiter_controls("ignition_cut_v24", "CUT"))
_EDITABLE_PARAMETER_FAMILIES["launch_control_v22"] = tuple(_limiter_controls("launch_control_v21", "LC"))
_EDITABLE_PARAMETER_FAMILIES["ignition_cut_v26"] = _EDITABLE_PARAMETER_FAMILIES["ignition_cut_v25"]
_EDITABLE_PARAMETER_FAMILIES["launch_control_v23"] = _EDITABLE_PARAMETER_FAMILIES["launch_control_v22"]
_EDITABLE_PARAMETER_FAMILIES["ignition_cut_v27"] = tuple(_limiter_controls("ignition_cut_v24", "CUT", uncapped=True))
_EDITABLE_PARAMETER_FAMILIES["launch_control_v24"] = tuple(_limiter_controls("launch_control_v21", "LC", uncapped=True))
_EDITABLE_PARAMETER_FAMILIES["ignition_cut_v28"] = _EDITABLE_PARAMETER_FAMILIES["ignition_cut_v27"]
_EDITABLE_PARAMETER_FAMILIES["launch_control_v25"] = tuple(
    _limiter_controls("launch_control_v21", "LC", uncapped=True, switch_release=True))


def _progressive_controls(previous, prefix):
    for spec in _EDITABLE_PARAMETER_FAMILIES[previous]:
        yield spec
        if spec["id"] == prefix + "_HYST":
            yield dict(id=prefix + "_PROGRESSIVE_RANGE", label="Progressive cut range",
                       kind="number", codec="rpm_u8", units="RPM", minimum="0", maximum="512",
                       step="32", decimals=0, description="Zero disables progressive spark cut. "
                       "Repeated omissions can suspend knock history updates until clean firing resumes.")
            yield dict(id=prefix + "_PROGRESSIVE_MAX", label="Maximum progressive cut",
                       kind="choice", codec="choice",
                       choices=tuple((str(k), f"{100*k/17:.1f}% ({k}/17)", k) for k in range(1, 17)),
                       description="Maximum at 32 RPM below the limit. Hard cut remains 100% at the limit.")


_EDITABLE_PARAMETER_FAMILIES["ignition_cut_v29"] = tuple(_progressive_controls("ignition_cut_v28", "CUT"))
_EDITABLE_PARAMETER_FAMILIES["launch_control_v26"] = tuple(_progressive_controls("launch_control_v25", "LC"))
_EDITABLE_PARAMETER_FAMILIES["ignition_cut_v30"] = _EDITABLE_PARAMETER_FAMILIES["ignition_cut_v29"]
_EDITABLE_PARAMETER_FAMILIES["launch_control_v27"] = _EDITABLE_PARAMETER_FAMILIES["launch_control_v26"]
_EDITABLE_PARAMETER_FAMILIES["ignition_cut_v31"] = _EDITABLE_PARAMETER_FAMILIES["ignition_cut_v30"]
_EDITABLE_PARAMETER_FAMILIES["launch_control_v28"] = _EDITABLE_PARAMETER_FAMILIES["launch_control_v27"]
_EDITABLE_PARAMETER_FAMILIES["ignition_cut_v32"] = _EDITABLE_PARAMETER_FAMILIES["ignition_cut_v31"]
_EDITABLE_PARAMETER_FAMILIES["launch_control_v29"] = _EDITABLE_PARAMETER_FAMILIES["launch_control_v28"]


_COOLANT_FALLBACK = {
    "CUT": "At the limit or on a coolant fault, Ignition Cut stops. "
           "The stock limiter applies unless Launch is active.",
    "LC": "At the limit or on a coolant fault, Launch loses its lower RPM limit. "
          "The stock limiter or independent Ignition Cut applies.",
}
_COOLANT_RECOVERY = ("Rearming requires coolant at least 3 °C below the limit and RPM below the active ranges. "
                     "Fault recovery also requires two valid samples.")


def _coolant_controls(previous, prefix):
    for spec in _EDITABLE_PARAMETER_FAMILIES[previous]:
        yield spec
        if spec["id"] == prefix + "_HYST":
            yield dict(id=prefix + "_MAX_ECT", label="Maximum coolant temperature",
                       kind="number", codec="ect", units="°C", minimum="0", maximum="135",
                       step="0.75", offset="-48", decimals=2, specials=(("@off", "Off", 255),),
                       description=_COOLANT_FALLBACK[prefix])


_EDITABLE_PARAMETER_FAMILIES["ignition_cut_v33"] = tuple(_coolant_controls("ignition_cut_v32", "CUT"))
_EDITABLE_PARAMETER_FAMILIES["launch_control_v30"] = tuple(_coolant_controls("launch_control_v29", "LC"))

# The same policy governs the editor preview and both sides of an upgrade.
_UNCAPPED_FUEL_REVISIONS = {
    "CUT": ("V27", "V28", "V29", "V30", "V31", "V32", "V33"),
    "LC": ("V24", "V25", "V26", "V27", "V28", "V29", "V30"),
}
_UNCAPPED_FAMILIES = {
    family + "_" + revision.lower()
    for prefix, family in (("CUT", "ignition_cut"), ("LC", "launch_control"))
    for revision in _UNCAPPED_FUEL_REVISIONS[prefix]
}


def _previous_ipw(data, entry, patches):
    for item in entry.get("legacy", ()):
        prior = patches[item["id"]]
        # The first fixed-width revisions predate the editable parameter UI.
        for name, offset in prior["cave"]["cals"].items():
            if name.endswith("_IPW"):
                raw = int.from_bytes(data[offset:offset + 2], "little")
                if raw == 65535:
                    return "Native (0xFFFF)"
                return f"{raw * 0.00534:.2f}".rstrip("0").rstrip(".") + " ms"
    return ""


def fuel_upgrade_preview(group, changes):
    notice = group.get("fuel_upgrade_notice")
    previous = group.get("previous_ipw")
    if not (notice or previous):
        return ""
    field = next(p for p in group["parameters"] if p["id"].endswith("_FUEL_PCT"))
    if notice:
        # An explicit draft can cancel a retained positive correction.
        if field["id"] in changes and int(normalize_parameter_value(field, changes[field["id"]])) <= 0:
            return ""
        return notice
    value = int(normalize_parameter_value(field, changes.get(field["id"], "0")))
    replacement = f"{value:+d}%" if value else "0% (native)"
    return f"{group['title']} · {previous} → {replacement}"


def definitions():
    """Return the internal patch definitions used by every application workflow."""
    return patch_ms41.load_patches()


def is_applied(image, patch):
    return patch_ms41.is_applied(bytes(image), patch)


def base_version(data):
    """The exactly fingerprinted patch base version, or None."""
    return patch_ms41.base_version(bytes(data))


def _parameter_family(patch):
    return str(patch.get("family_id") or patch.get("id") or "")


def _parameter_specs(patch):
    specs = _EDITABLE_PARAMETER_FAMILIES.get(_parameter_family(patch), ())
    if patch.get("target") == "MS41.0":
        # Exact ID41 E8D0 and its threshold are degrees throttle, not percent.
        return tuple({**spec, "units": "° throttle", "maximum": "119.5",
                      "step": "0.46862745098039",
                      "description": "Clears the launch latch below this throttle angle."}
                     if spec["id"] == "LC_MINTPS" else spec for spec in specs)
    return specs


def _descriptor_token(patch):
    payload = json.dumps(
        {
            "patch": patch,
            "parameters": _parameter_specs(patch),
        },
        sort_keys=True, separators=(",", ":"), ensure_ascii=True,
    ).encode("ascii")
    return hashlib.sha256(payload).hexdigest()


def _parameter_width(spec):
    return 2 if spec["codec"] in ("ipw_u16le", "fuel_q12") else 1


def _is_calibration_offset(offset):
    storage_address = (int(offset) ^ 0x4000) - MS41ECU.TUNE_DS2_BASE
    return 0 <= storage_address < MS41ECU.TUNE_SIZE


def _parameter_location(patch, spec):
    cals = patch.get("cave", {}).get("cals", {})
    parameter_id = spec["id"]
    if parameter_id not in cals:
        raise PatchError(
            f"patch '{patch.get('id')}' does not declare calibration {parameter_id}"
        )
    offset = int(cals[parameter_id])
    width = _parameter_width(spec)
    if not all(_is_calibration_offset(index) for index in range(offset, offset + width)):
        raise PatchError(
            f"patch parameter {parameter_id} is outside the calibration partition"
        )
    parameter_range = (offset, offset + width)
    if any(patch_ms41._overlap(parameter_range, edit_range)
           for edit_range in patch_ms41._ranges(patch)):
        raise PatchError(
            f"patch parameter {parameter_id} overlaps executable patch bytes"
        )
    return offset, width


def _raw_parameter_value(image, patch, spec):
    offset, width = _parameter_location(patch, spec)
    raw = int.from_bytes(image[offset:offset + width], "little")
    return raw, offset, width


def _special_for_raw(spec, raw):
    return next(
        ((token, label) for token, label, value in spec.get("specials", ())
         if value == raw),
        None,
    )


def _format_decimal(value, decimals):
    if decimals == 0:
        return str(int(value))
    return f"{value:.{decimals}f}"


def _fuel_q12(percent):
    return _rounded_raw((Decimal(percent) + 100) * 4096, Decimal(100))


def _valid_timing_target(spec, raw):
    if spec["codec"] == "cap_u8":
        return raw <= 127
    if spec["id"].endswith("_REL"):
        return 1 <= raw <= 64
    return True


def _decode_parameter(spec, raw):
    if spec["kind"] == "choice":
        for token, label, value in spec["choices"]:
            if value == raw:
                return token, label
        raw_hex = f"{raw:0{_parameter_width(spec) * 2}X}"
        return f"@raw:{raw_hex}", f"Unknown (0x{raw_hex})"

    special = _special_for_raw(spec, raw)
    if special:
        return special

    codec = spec["codec"]
    if codec == "fuel_q12":
        if not 819 <= raw <= 7373:
            return f"@raw:{raw:04X}", f"Unknown (0x{raw:04X})"
        percent = Decimal(raw - 4096) * 100 / 4096
        value = _rounded_raw(percent, Decimal(1))
        # Keep imported words distinct from a whole-percent editor entry.
        # Only the neutral word 4096 can round-trip through an explicit zero.
        if _fuel_q12(value) != raw:
            return f"@raw:{raw:04X}", f"{percent:+.4f} % (0x{raw:04X})"
    elif not _valid_timing_target(spec, raw):
        # Separate timing modes superseded the historical disabled sentinel.
        # An out-of-range cap can still affect timing on earlier firmware.
        return f"@raw:{raw:02X}", f"Unknown (0x{raw:02X})"
    elif codec == "ect" and not 64 <= raw <= 244:
        return f"@raw:{raw:02X}", f"Unknown (0x{raw:02X})"
    elif codec in ("launch_angle_u8", "cap_u8", "ect"):
        if codec == "launch_angle_u8" and raw > 63:
            return f"@raw:{raw:02X}", f"Unknown (0x{raw:02X}; timing override disabled)"
        value = Decimal(raw) * Decimal(spec["step"]) + Decimal(spec["offset"])
    elif codec.startswith("rpm_") or codec in ("u8", "tps_u8", "ipw_u16le"):
        value = Decimal(raw) * Decimal(spec["step"])
    else:
        raise PatchError(f"unsupported patch parameter codec: {codec}")
    text = _format_decimal(value, int(spec.get("decimals", 0)))
    display = f"{text} {spec.get('units', '')}".strip()
    return text, display


def _decimal_value(value, parameter_id):
    try:
        parsed = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        raise PatchError(f"{parameter_id} needs a numeric value") from None
    if not parsed.is_finite():
        raise PatchError(f"{parameter_id} needs a finite numeric value")
    return parsed


def _rounded_raw(value, scale):
    return int((value / scale).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def normalize_parameter_value(parameter, value):
    """Round numeric input to the declared storage step; preserve named modes."""
    token = str(value).strip()
    if parameter["kind"] != "number" or token.startswith("@"):
        return token
    number = _decimal_value(token, parameter["id"])
    minimum, maximum = Decimal(parameter["minimum"]), Decimal(parameter["maximum"])
    if not minimum <= number <= maximum:
        raise PatchError(
            f"{parameter['id']} must be between {minimum} and {maximum} "
            f"{parameter.get('units', '')}".strip()
        )
    step = Decimal(parameter["step"])
    return _format_decimal(Decimal(_rounded_raw(number, step)) * step,
                           int(parameter.get("decimals", 0)))


def _spark_preview(limit, width, hysteresis, mode, transition, target, tr):
    """Mirror the 32 RPM bins and integer division in ignition_cut_v25_timing."""
    start = limit - width
    steps = int(width // 32) - 1 if transition == "progressive" else 0
    parts = [tr("Full request at {0} RPM.", limit - 32 if steps else start)]
    if steps:
        parts.append(tr("Intermediate steps {0}.", steps - 1))
    if hysteresis is None:
        return " ".join(parts)

    # Cut stays latched at equality, including with zero hysteresis.
    resume = limit - hysteresis - 32
    parts.append(tr("First eligible spark at {0} RPM.", resume))
    position = int((resume - start) / 32)
    if resume < start:
        parts.append(tr("As RPM falls, spark stays cut through this range and resumes below it."))
    elif mode == "relative":
        quantum = Decimal("0.375")
        units = int(target / quantum)
        if steps:
            units = units * position // steps
        parts.append(tr("Requested retard on return {0}°.", _format_decimal(quantum * units, 3)))
    else:
        parts.append(tr("Cap {0}° BTDC. Later native timing wins.", target))
        if steps and position < steps:
            parts.append(tr("On return, apply {0}/{1} of the gap.", position, steps))
    return " ".join(parts)


def parameter_feedback(parameters, values=None, *, revision=None, translate=str.format):
    """Explain draft control relationships without changing or saving any values."""
    specs = {parameter["id"]: parameter for parameter in parameters}
    drafts = values or {}

    def selected(parameter_id):
        return drafts.get(parameter_id, specs[parameter_id]["current"])

    def number(parameter_id):
        return Decimal(normalize_parameter_value(specs[parameter_id], selected(parameter_id)))

    feedback = {}
    for owner, angle in (("CUT", "CUT_IGN_ANGLE"), ("LC", "LC_CUT_IGN_ANGLE"), ("LC_FUEL", "LC_IGN_ANGLE")):
        if owner + "_MODE" in specs:
            for target in (angle, owner + "_REL"):
                if target in specs and str(selected(target)).startswith("@raw:"):
                    feedback[target] = translate("Invalid timing target. Enter a supported value or switch timing off.")
    if all(key in specs for key in ("LC_SW", "LC_ARMSPEED", "LC_MAXSPEED", "LC_MINTPS")):
        if selected("LC_SW") == "off":
            feedback["LC_ARMSPEED"] = translate("Launch is off; arming and release settings are retained.")
        elif selected("LC_SW") not in ("always", "pin80", "pin81", "pin82"):
            feedback["LC_ARMSPEED"] = translate("Choose Always or a supported switch input before enabling launch.")
        elif "LC_CUTTYPE" in specs and selected("LC_CUTTYPE") not in ("fuel", "ignition"):
            feedback["LC_ARMSPEED"] = translate("Choose Fuel cut or Ignition cut before enabling launch.")
        elif (selected("LC_SW") != "always" and "LC_CLUTCHPOL" in specs
              and selected("LC_CLUTCHPOL") not in ("active_high", "active_low")):
            feedback["LC_ARMSPEED"] = translate("Choose Active-high or Active-low for the selected switch input.")
        else:
            try:
                arm, release, throttle = (number(key) for key in
                                          ("LC_ARMSPEED", "LC_MAXSPEED", "LC_MINTPS"))
                if release <= arm:
                    raise ValueError
                feedback["LC_ARMSPEED"] = (
                    translate("Arms below {0} km/h with throttle at least {1} {2}. Releases at {3} km/h or below that throttle. "
                              "After release, rearming requires speed below {4} km/h.",
                              f"{arm:.0f}", throttle, specs['LC_MINTPS']['units'], f"{release:.0f}", f"{arm:.0f}")
                )
                if selected("LC_SW") == "always":
                    feedback["LC_ARMSPEED"] += " " + translate("Always skips the switch only.")
                else:
                    key = "LC_RELEASE" if "LC_RELEASE" in specs else "LC_ARMSPEED"
                    message = translate(
                        "Releasing the switch disarms Launch at the next input check. Fuel recovery can continue."
                        if key == "LC_RELEASE" and selected(key) == "switch" else
                        "The switch must be asserted to arm. Switch release keeps the limiter latch but ends optional Launch timing.")
                    feedback[key] = (feedback.get(key, "") + " " + message).strip()
            except (PatchError, InvalidOperation, ValueError):
                feedback["LC_ARMSPEED"] = translate("Choose valid throttle and speeds, with maximum speed above arm speed, to preview launch arming.")
    if "LC_FUEL_HYST_A" in specs and selected("LC_CUTTYPE") == "fuel":
        # A native limit may change with operating conditions. The offline
        # editor can only show the case where Launch owns the soft threshold.
        def offset(key):
            if selected(key) != "@stock":
                return number(key)
            return next(Decimal(item["display_value"]) for item in specs[key]["specials"]
                        if item["value"] == "@stock")

        try:
            soft = number("LC_MAXRPM")
            a = max(0, soft - offset("LC_FUEL_HYST_A"))
            b = max(0, soft - offset("LC_FUEL_HYST_B"))
            hint = translate("When Launch sets the soft limit at {0} RPM, native protection still takes priority.", soft)
            if a:
                hint += " " + translate("Full recovery below {0} RPM.", a)
            else:
                hint += " " + translate("Full recovery via A is unreachable.")
            if b > a:
                hint += " " + translate("Gradual recovery below {0} RPM.", b)
            else:
                hint += " " + translate("No separate gradual recovery band.")
            feedback["LC_FUEL_HYST_A"] = hint
        except (KeyError, StopIteration, PatchError, InvalidOperation, ValueError, TypeError):
            feedback["LC_FUEL_HYST_A"] = translate("Recovery preview needs the soft limit and both offsets.")

    for prefix, limit_id, angle_id in (("CUT", "CUTRPM", "CUT_IGN_ANGLE"),
                                      ("LC", "LC_MAXRPM", "LC_CUT_IGN_ANGLE")):
        hyst_id, range_id, ipw_id = (prefix + suffix for suffix in ("_HYST", "_RETARD_RANGE", "_IPW"))
        if limit_id not in specs or hyst_id not in specs:
            continue
        inactive = prefix == "LC" and "LC_CUTTYPE" in specs and selected("LC_CUTTYPE") != "ignition"
        ect = prefix + "_MAX_ECT"
        if ect in specs:
            if inactive:
                feedback[ect] = translate("Ignition mode only.")
            elif str(selected(ect)).startswith("@raw:"):
                feedback[ect] = translate("Invalid coolant limit. Choose Off or enter a valid temperature.")
            elif selected(ect) != "@off":
                feedback[ect] = translate(_COOLANT_FALLBACK[prefix]) + " " + translate(_COOLANT_RECOVERY)
        try:
            limit = number(limit_id)
        except (PatchError, InvalidOperation):
            limit = None
        try:
            if limit is None:
                raise PatchError("invalid cut RPM")
            hyst = Decimal(0) if selected(hyst_id) == "@legacy_zero" else number(hyst_id)
            effective_hyst = hyst if hyst < limit else Decimal(0)
            fallback = translate("Hysteresis at or above cut RPM uses zero hysteresis.") + " " if hyst >= limit and hyst else ""
            start = ("{0}Full spark cut starts at {1} RPM when armed." if prefix + "_PROGRESSIVE_RANGE" in specs
                     else "{0}Spark cut starts at {1} RPM when armed.")
            feedback[hyst_id] = (
                translate(start, fallback, f"{limit:.0f}") + " "
                + (translate("Spark resumes below {0} RPM.", f"{limit - effective_hyst:.0f}") if limit else
                   translate("RPM alone cannot release spark cut at a zero cut RPM."))
            )
            if (not inactive and limit and prefix + "_MODE" in specs
                    and selected(prefix + "_MODE") == "off"):
                feedback[hyst_id] += " " + translate("First eligible spark at {0} RPM.", limit - effective_hyst - 32)
            if inactive:
                feedback[hyst_id] = translate("Ignition mode only.") + " " + feedback[hyst_id]
        except (PatchError, InvalidOperation):
            feedback[hyst_id] = translate("Enter valid cut RPM and hysteresis values to preview spark release.")
            effective_hyst = None
        progressive = prefix + "_PROGRESSIVE_RANGE"
        if progressive in specs and not inactive:
            try:
                width = number(progressive)
                if not width:
                    feedback[progressive] = translate("Progressive spark cut is off.")
                elif limit is None or width >= limit:
                    feedback[progressive] = translate("Use a range smaller than the spark limit.")
                else:
                    feedback[progressive] = translate(
                        "Starts at {0} RPM. Maximum at {1} RPM. Frequent skips can pause knock updates.",
                        f"{limit - width:.0f}", f"{limit - 32:.0f}")
            except (PatchError, InvalidOperation):
                feedback[progressive] = translate("Enter a valid progressive cut range.")
            if specs[progressive].get("curve_mismatch"):
                feedback[progressive] = translate("Curve mismatch. Edit a progressive setting to rebuild the curve.")
        if range_id in specs and angle_id in specs:
            angle = selected(angle_id)
            try:
                width = number(range_id)
                if limit is None or not 0 < width < limit:
                    raise ValueError
                text = translate("Timing range: {0} RPM to below {1} RPM when enabled.", f"{limit - width:.0f}", f"{limit:.0f}")
                if prefix + "_MODE" in specs and selected(prefix + "_MODE") == "off":
                    text += " " + translate("Timing is off.")
                elif prefix + "_MODE" in specs:
                    if not inactive:
                        mode = selected(prefix + "_MODE")
                        transition = selected(prefix + "_TRANSITION")
                        target_id = prefix + "_REL" if mode == "relative" else angle_id
                        if target_id in feedback:
                            text += " " + translate("Correct the timing target to preview the request.")
                            if (mode in ("relative", "absolute") and ect in specs
                                    and not str(selected(ect)).startswith("@")):
                                feedback[target_id] = translate(
                                    "Invalid timing target. Coolant recovery still requires RPM below the timing range. "
                                    "Enter a supported value or switch timing off.")
                        elif mode in ("relative", "absolute") and transition in ("immediate", "progressive"):
                            target = number(target_id)
                            text += " " + _spark_preview(limit, width, effective_hyst, mode, transition, target, translate)
                        else:
                            text += " " + translate("Choose a timing mode and transition.")
                elif angle.startswith("@"):
                    text += " " + translate("Fixed angle is off." if angle == "@off" else "Fixed angle is disabled.")
                else:
                    number(angle_id)
                    if not inactive and effective_hyst is not None and effective_hyst >= width:
                        text += " " + translate("As RPM falls, spark stays cut through this range and resumes below it.")
                if inactive:
                    text += " " + translate("Inactive for the selected cut type.")
                text += " " + translate("Native fuel limits and fault protection can suspend this timing range.")
            except (PatchError, InvalidOperation, ValueError):
                text = translate("Fixed angle is off. To preview its unused range, choose valid cut RPM "
                        "and a positive timing range smaller than cut RPM." if angle == "@off" else
                        "Choose valid cut RPM and a positive timing range smaller than cut RPM.")
            feedback[range_id] = text
        pct = prefix + "_FUEL_PCT"
        if pct in specs:
            if progressive in specs:
                feedback[pct] = translate("Full spark cut only. Zero keeps native fuel. Launch spark takes priority. "
                                          "Active Launch fuel cut suspends both corrections.")
            else:
                feedback[pct] = translate("Spark cut only. Zero keeps native fuel. Launch spark takes priority. "
                                          "Active Launch fuel cut suspends both corrections.")
            fractional = specs[pct].get("fuel_noncanonical") and selected(pct) == specs[pct]["current"]
            if fractional:
                feedback[pct] += " " + translate("Imported fractional correction. Set 0% to restore native fuel.")
            if not inactive and revision in _UNCAPPED_FUEL_REVISIONS[prefix]:
                try:
                    positive = int(selected(pct).removeprefix("@raw:"), 16) > 4096 if fractional else number(pct) > 0
                    if positive:
                        feedback[pct] += " " + translate("No pulse duration cap. Check injector capacity and duty cycle.")
                except (PatchError, InvalidOperation, ValueError):
                    pass
        if ipw_id in specs and not inactive and not selected(ipw_id).startswith("@"):
            feedback[ipw_id] = translate(
                "Fixed base pulse applies only during spark cut, not throughout the timing range. "
                "ECU injector corrections still apply; native fuel cuts can still stop injection. "
                "0 ms is a zero base pulse, not a command to switch injection off."
            )
            if revision in ("V18", "V19", "V20", "V21", "V22", "V23", "V24"):
                feedback[ipw_id] += " " + translate("Uses native fueling if the requested pulse cannot fit the validated timing interval.")
    return feedback


def _encode_parameter(spec, value):
    token = str(value).strip()
    if spec["kind"] == "choice":
        for choice_token, _label, raw in spec["choices"]:
            if token == choice_token:
                return raw
        raise PatchError(f"invalid choice for {spec['id']}: {token}")

    for special_token, _label, raw in spec.get("specials", ()):
        if token == special_token:
            return raw
    if token.startswith("@"):
        raise PatchError(f"invalid special value for {spec['id']}: {token}")

    number = _decimal_value(normalize_parameter_value(spec, token), spec["id"])
    codec = spec["codec"]
    if codec == "fuel_q12":
        raw = _fuel_q12(number)
    elif codec in ("launch_angle_u8", "cap_u8", "ect"):
        raw = _rounded_raw(number - Decimal(spec["offset"]), Decimal(spec["step"]))
    elif codec.startswith("rpm_") or codec in ("u8", "tps_u8", "ipw_u16le"):
        raw = _rounded_raw(number, Decimal(spec["step"]))
    else:
        raise PatchError(f"unsupported patch parameter codec: {codec}")

    max_raw = (1 << (_parameter_width(spec) * 8)) - 1
    reserved = {raw_value for _token, _label, raw_value in spec.get("specials", ())}
    if not 0 <= raw <= max_raw or raw in reserved:
        raise PatchError(f"{spec['id']} is not representable without a sentinel value")
    return raw


def _native_fuel_hysteresis(image, patch, name):
    address = _NATIVE_FUEL_HYSTERESIS[patch["target"]][name]
    return image[(MS41ECU.TUNE_DS2_BASE + address) ^ 0x4000]


def _public_parameter(image, patch, spec):
    raw, _offset, width = _raw_parameter_value(image, patch, spec)
    display_raw = raw
    if "_PROGRESSIVE_" in spec["id"] and patch_ms41.progressive_erased(image, patch):
        display_raw = patch["cal_defaults"][spec["id"]]
    current, current_display = _decode_parameter(spec, display_raw)
    specials = []
    for token, label, _raw in spec.get("specials", ()):
        option = {"value": token, "label": label}
        if token == "@stock" and spec["id"] in ("LC_FUEL_HYST_A", "LC_FUEL_HYST_B"):
            value = str(_native_fuel_hysteresis(image, patch, spec["id"]) * 32)
            option.update(display_value=value, display_text=f"Stock: {value} RPM")
        elif token == "@stock" and spec["codec"] == "ipw_u16le":
            option["display_text"] = "Calculated by ECU"
        elif token == "@stock" and spec["id"] == "VANOSRPM":
            option["display_text"] = "Original VANOS logic"
        elif token == "@legacy_zero":
            option.update(display_value="0", display_text="Zero hysteresis")
        elif token == "@auto":
            option["display_text"] = "Soft cut + 96 RPM, capped by native hard cut"
        elif token == "@off":
            option["display_text"] = "Coolant protection off" if spec["codec"] == "ect" else "Normal ECU timing"
        specials.append(option)
    return {
        "id": spec["id"],
        "label": spec["label"],
        "description": spec.get("description", ""),
        "kind": spec["kind"],
        "units": spec.get("units", ""),
        "minimum": spec.get("minimum"),
        "maximum": spec.get("maximum"),
        "step": spec.get("step"),
        "decimals": int(spec.get("decimals", 0)),
        "current": current,
        "current_display": current_display,
        **({"fuel_noncanonical": True} if spec["codec"] == "fuel_q12"
           and 819 <= raw <= 7373 and current.startswith("@raw:") else {}),
        "raw_hex": raw.to_bytes(width, "little").hex().upper(),
        "choices": [
            {"value": token, "label": label}
            for token, label, _raw in spec.get("choices", ())
        ],
        "specials": specials,
    }


def editable_parameters(data):
    """Return controls for compatible current patches in a 256 KiB ROM.

    Addresses and codecs remain private to this service. Consumers receive only
    stable patch/parameter ids and semantic values.
    Uninstalled patches expose draft controls before composition recomputes
    checksums; applying values still requires a valid installed image.
    """
    data = bytes(data)
    if len(data) != MS41ECU.FULL_ROM_SIZE:
        raise PatchError("patch parameters require an exact 256 KiB full ROM")
    if base_version(data) is None:
        raise PatchError("patch parameters require one exact, non-hybrid ROM base")

    all_patches = patch_ms41.load_patches()
    available = {entry["id"]: entry for entry in available_patches(data)}
    checksum_ok, _checksum_details = checksum.verify_checksum(bytearray(data))
    result = []
    for patch_id, entry in available.items():
        patch = all_patches[patch_id]
        specs = _parameter_specs(patch)
        if not specs or entry.get("deprecated"):
            continue
        editable = bool(entry.get("ok") and (checksum_ok or not entry["installed"]))
        preview = data
        initialized = False
        if not entry["installed"] and patch.get("cal_defaults"):
            preview = bytearray(data)
            initialized = patch_ms41.initialize_calibration_defaults(preview, patch, data, all_patches)
        parameters = [_public_parameter(preview, patch, spec) for spec in specs]
        if ("progressive_curve" in patch["cave"] and not patch_ms41.progressive_erased(preview, patch)):
            try:
                start, curve = patch_ms41.progressive_payload(preview, patch)
                valid = preview[start:start + len(curve)] == curve
            except PatchError:
                valid = False
            if not valid:
                for parameter in parameters:
                    if "_PROGRESSIVE_" in parameter["id"]:
                        parameter["curve_mismatch"] = True
                        parameter["description"] = ("Curve mismatch. Edit a progressive setting to rebuild "
                                                    "the curve before use. " + parameter["description"])
        previous = (_previous_ipw(data, entry, all_patches)
                    if not entry["installed"] and any(s["codec"] == "fuel_q12" for s in specs) else "")
        notice = ""
        uncapped = patch.get("family_id") in _UNCAPPED_FAMILIES
        if not entry["installed"] and (
                uncapped or patch.get("family_id") in ("ignition_cut_v26", "launch_control_v23")):
            fuel = next(s for s in specs if s["codec"] == "fuel_q12")
            raw = _raw_parameter_value(data, patch, fuel)[0]
            already_uncapped = any(all_patches[item["id"]].get("family_id") in _UNCAPPED_FAMILIES
                                   for item in entry.get("legacy", ()))
            if initialized:
                initialized = raw != _raw_parameter_value(preview, patch, fuel)[0]
            if initialized and not entry.get("legacy") and raw != 65535:
                previous = f"Unidentified fuel setting (0x{raw:04X})"
            # Check the preserved Q12 word before rounding it for display.
            if uncapped and not already_uncapped and not initialized and 4096 < raw <= 7373:
                notice = ("Fuel correction now applies without the previous injection-duration limits. "
                          "Existing positive corrections may request longer injector pulses. "
                          "Review injector capacity and duty cycle before use.")
        result.append({
            "patch_id": patch_id,
            **({"previous_ipw": previous} if previous else {}),
            **({"fuel_upgrade_notice": notice} if notice else {}),
            "title": patch.get("title", patch_id),
            "version": patch.get("version", ""),
            "descriptor_token": _descriptor_token(patch),
            "editable": editable,
            "blocked_reason": (
                "" if editable
                else entry.get("badge") if not entry.get("ok")
                else "Source checksum verification failed."
            ),
            "parameters": parameters,
        })
    return result


def _validate_parameter_relationships(image, patch, specs):
    by_id = {spec["id"]: spec for spec in specs}

    def raw(parameter_id):
        return _raw_parameter_value(image, patch, by_id[parameter_id])[0]

    def validate_timing(prefix, angle):
        mode = prefix + "_MODE"
        if mode not in by_id:
            return angle in by_id and raw(angle) <= 63
        selected = raw(mode)
        if selected not in (0, 1):
            return False
        target = angle if selected == 0 else prefix + "_REL"
        if not _valid_timing_target(by_id[target], raw(target)):
            raise PatchError(f"Invalid timing target for {target}. Enter a supported value or switch timing off.")
        return True

    def validate_band(angle, width, limit):
        prefix = width.split("_")[0]
        ect = prefix + "_MAX_ECT"
        if ect in by_id and raw(ect) != 255 and not 64 <= raw(ect) <= 244:
            raise PatchError(f"Invalid coolant limit for {ect}. Choose Off or enter a valid temperature.")
        progressive = prefix + "_PROGRESSIVE_RANGE"
        if (progressive in by_id and not patch_ms41.progressive_erased(image, patch)
                and raw(progressive) and raw(progressive) >= raw(limit)):
            raise PatchError(f"{progressive} must be smaller than {limit}")
        if validate_timing(prefix, angle) and not 0 < raw(width) < raw(limit):
            raise PatchError(f"{width} must be positive and smaller than {limit} when timing is enabled")

    if "CUTSW" in by_id and raw("CUTSW") != 0xFF:
        validate_band("CUT_IGN_ANGLE", "CUT_RETARD_RANGE", "CUTRPM")
    if "LC_SW" not in by_id or raw("LC_SW") == 0xFF:
        return
    if raw("LC_ARMSPEED") == 0:
        raise PatchError("LC_ARMSPEED must be at least 1 km/h when Launch Control is enabled")
    if raw("LC_MAXSPEED") <= raw("LC_ARMSPEED"):
        raise PatchError("LC_MAXSPEED must be greater than LC_ARMSPEED")
    if raw("LC_SW") not in (0, 1, 2, 4):
        raise PatchError("LC_SW must be Always or a supported switch input when Launch Control is enabled")
    if raw("LC_CUTTYPE") not in (0, 1):
        raise PatchError("LC_CUTTYPE must be Fuel cut or Ignition cut when Launch Control is enabled")
    if raw("LC_SW") != 0 and raw("LC_CLUTCHPOL") not in (0, 1):
        raise PatchError("LC_CLUTCHPOL must be Active-high or Active-low for a switch input")
    if raw("LC_CUTTYPE") == 1:
        validate_band("LC_CUT_IGN_ANGLE", "LC_RETARD_RANGE", "LC_MAXRPM")
    elif "LC_FUEL_HYST_A" in by_id:
        validate_timing("LC_FUEL", "LC_IGN_ANGLE")
        limit = raw("LC_MAXRPM")
        for name in ("LC_FUEL_HYST_A", "LC_FUEL_HYST_B"):
            value = raw(name)
            if value == 0xFF:
                value = _native_fuel_hysteresis(image, patch, name)
            if value < limit:
                return
        raise PatchError("At least one fuel hysteresis must be below the soft cut RPM for fuel to resume")


def apply_parameter_changes(
        base_data, patch_id, changes, *, expected_sha256=None,
        expected_descriptor_token=None):
    """Apply declared semantic parameter changes to one exact installed patch.

    The result may differ only at the requested parameter bytes, their derived
    curve and calibration checksum stores. Returns ``(image, report)`` and never
    mutates ``base_data``.
    """
    source = bytes(base_data)
    if len(source) != MS41ECU.FULL_ROM_SIZE:
        raise PatchError("patch parameters require an exact 256 KiB full ROM")
    source_sha = hashlib.sha256(source).hexdigest()
    if expected_sha256 and expected_sha256.lower() != source_sha:
        raise PatchError("the source ROM changed after its parameters were opened")
    if not isinstance(changes, dict) or not changes:
        raise PatchError("choose at least one patch parameter change")
    if not all(isinstance(key, str) and isinstance(value, str)
               for key, value in changes.items()):
        raise PatchError("patch parameter changes must use string ids and values")

    all_patches = patch_ms41.load_patches()
    patch = all_patches.get(str(patch_id))
    if patch is None:
        raise PatchError(f"no such patch: {patch_id}")
    descriptor_token = _descriptor_token(patch)
    if expected_descriptor_token and expected_descriptor_token != descriptor_token:
        raise PatchError("the patch definition changed after its parameters were opened")
    if not patch_ms41.is_applied(source, patch):
        raise PatchError(f"patch '{patch_id}' is not an editable current installation")

    groups = {group["patch_id"]: group for group in editable_parameters(source)}
    group = groups.get(str(patch_id))
    if group is None:
        raise PatchError(f"patch '{patch_id}' is not an editable current installation")
    if not group["editable"]:
        raise PatchError(group["blocked_reason"] or "patch parameters are not editable")

    specs = _parameter_specs(patch)
    by_id = {spec["id"]: spec for spec in specs}
    unknown = sorted(set(changes) - set(by_id))
    if unknown:
        raise PatchError("unknown patch parameter(s): " + ", ".join(unknown))

    checksum_ok, checksum_details = checksum.verify_checksum(bytearray(source))
    if not checksum_ok:
        raise PatchError("source checksum verification failed: " + "; ".join(checksum_details))

    working = bytearray(source)
    authorized_parameter_bytes = set()
    expected_parameter_bytes = {}
    report_changes = []
    progressive_edit = any("_PROGRESSIVE_" in key for key in changes)
    erased = progressive_edit and patch_ms41.progressive_erased(source, patch)
    if erased:
        # Initialize only this owner, only on the first explicit progressive edit.
        changes = dict(changes)
        for key, default in patch["cal_defaults"].items():
            if "_PROGRESSIVE_" in key:
                changes.setdefault(key, _decode_parameter(by_id[key], default)[0])
    for parameter_id, requested in changes.items():
        spec = by_id[parameter_id]
        old_raw, offset, width = _raw_parameter_value(source, patch, spec)
        new_raw = _encode_parameter(spec, requested)
        if new_raw == old_raw:
            continue
        working[offset:offset + width] = new_raw.to_bytes(width, "little")
        authorized_parameter_bytes.update(range(offset, offset + width))
        expected_parameter_bytes[parameter_id] = (offset, width, new_raw)
        _old_value, old_display = _decode_parameter(spec, old_raw)
        if erased and "_PROGRESSIVE_" in parameter_id:
            old_display = "Not configured"
        _new_value, new_display = _decode_parameter(spec, new_raw)
        report_changes.append({
            "parameter_id": parameter_id,
            "label": spec["label"],
            "before": old_display,
            "after": new_display,
            "before_raw": old_raw.to_bytes(width, "little").hex().upper(),
            "after_raw": new_raw.to_bytes(width, "little").hex().upper(),
        })
    curve = None
    if "progressive_curve" in patch["cave"] and progressive_edit:
        start, curve = patch_ms41.progressive_payload(working, patch)
        end = start + len(curve)
        if not all(_is_calibration_offset(i) for i in range(start, end)):
            raise PatchError("Invalid progressive curve location")
        if working[start:end] != curve:
            if not any("_PROGRESSIVE_" in item["parameter_id"] for item in report_changes):
                report_changes.append({
                    "parameter_id": next(key for key in changes if "_PROGRESSIVE_" in key),
                    "label": "Progressive cut curve", "before": "Mismatch", "after": "Rebuilt",
                    "before_raw": working[start:end].hex().upper(), "after_raw": curve.hex().upper(),
                })
            authorized_parameter_bytes.update(range(start, end))
            working[start:end] = curve
    if not report_changes:
        raise PatchError("the selected patch parameters are already set")

    _validate_parameter_relationships(working, patch, specs)
    corrected, correction_details = checksum.correct_checksums(
        working, correct_program=False)
    corrected = bytes(corrected)
    if curve is not None and corrected[start:end] != curve:
        raise PatchError("Progressive curve readback failed")
    for parameter_id, (offset, width, expected_raw) in expected_parameter_bytes.items():
        actual_raw = int.from_bytes(corrected[offset:offset + width], "little")
        if actual_raw != expected_raw:
            raise PatchError(
                f"patch parameter {parameter_id} overlaps checksum storage"
            )
    checksum_bytes = {
        index for index, (before, after) in enumerate(zip(working, corrected))
        if before != after
    }
    if any(not _is_calibration_offset(index) for index in checksum_bytes):
        raise PatchError("parameter editing attempted a non-calibration checksum change")
    final_diff = {
        index for index, (before, after) in enumerate(zip(source, corrected))
        if before != after
    }
    allowed_diff = authorized_parameter_bytes | checksum_bytes
    if not final_diff <= allowed_diff:
        raise PatchError("parameter editing changed bytes outside its declared scope")

    final_ok, final_details = checksum.verify_checksum(bytearray(corrected))
    if not final_ok:
        raise PatchError("result checksum verification failed: " + "; ".join(final_details))
    if base_version(corrected) != base_version(source):
        raise PatchError("parameter editing changed the ROM family fingerprint")
    if not patch_ms41.is_applied(corrected, patch):
        raise PatchError("parameter editing damaged the installed patch signature")

    return corrected, {
        "patch_id": patch_id,
        "title": patch.get("title", patch_id),
        "source_sha256": source_sha,
        "result_sha256": hashlib.sha256(corrected).hexdigest(),
        "descriptor_token": descriptor_token,
        "changes": report_changes,
        "checksum_details": correction_details,
        "changed_byte_count": len(final_diff),
    }


def _installed_patch_state(data, all_patches=None):
    """Return (version, installed ids, shadowed predecessor ids) for one image."""
    data = bytes(data)
    ver = base_version(data)
    all_patches = all_patches or patch_ms41.load_patches()
    installed_ids = {
        pid for pid, patch in all_patches.items()
        if patch_ms41.supports_target(patch, ver)
        and patch_ms41.is_applied(data, patch)
    }

    # A successor may retain every signature byte of its predecessor. Treat
    # those descriptor matches as one effective installed revision.
    shadowed_ids = set()
    for pid in installed_ids:
        supersedes = all_patches[pid].get("supersedes")
        superseded_ids = (
            [supersedes] if isinstance(supersedes, str) else list(supersedes or [])
        )
        shadowed_ids.update(lid for lid in superseded_ids if lid in installed_ids)
    return ver, installed_ids, shadowed_ids


def _installed_revision_satisfies(all_patches, requirement_id, installed_id):
    """Whether an installed revision belongs to a required current patch's lineage."""
    pending = [requirement_id]
    seen = set()
    while pending:
        candidate = pending.pop()
        if candidate == installed_id:
            return True
        if candidate in seen:
            continue
        seen.add(candidate)
        supersedes = all_patches.get(candidate, {}).get("supersedes")
        pending.extend(
            [supersedes] if isinstance(supersedes, str) else supersedes or []
        )
    return False


def _dependent_ids(data, all_patches, effective_ids, patch_id):
    dependents = sorted(
        candidate_id for candidate_id in effective_ids
        if candidate_id != patch_id
        and any(
            _installed_revision_satisfies(
                all_patches, required_id, patch_id)
            for required_id in all_patches[candidate_id].get("requires", [])
        )
    )
    if dependents or patch_id not in effective_ids or not patch_id.startswith("ignition_cut"):
        return dependents
    installed_launch = [pid for pid in effective_ids if pid.startswith("launch_control")]
    if installed_launch:
        return sorted(pid for pid in installed_launch
                      if any(req.startswith("ignition_cut") for req in all_patches[pid].get("requires", ())))
    # Some historical Launch timing hooks now belong to Ignition Cut itself.
    target = base_version(data)
    cut_offsets = {edit["off"] for edit in all_patches[patch_id]["edits"]}
    for launch in all_patches.values():
        if (not launch["id"].startswith("launch_control") or not patch_ms41.supports_target(launch, target)
                or not any(req.startswith("ignition_cut") for req in launch.get("requires", ()))):
            continue
        cave = launch["cave"]
        offsets = {splice["off"] for splice in cave.get("splices", ())} | {cave["splice_off"]}
        for edit in launch["edits"]:
            off = edit["off"]
            if (off in offsets and off not in cut_offsets and edit["data"][:8] != edit["expect"][:8]
                    and data[off:off + 4] == bytes.fromhex(edit["data"][:8])):
                return ["Launch Control (incomplete)"]
    return dependents


def missing_selected_requirements(patch, present_ids):
    """Default requirements still missing after accounting for selected or installed alternatives."""
    return [required for required in patch.get("requires", ())
            if required not in present_ids
            and present_ids.isdisjoint(patch_ms41.compatible_requirements(patch, required))]


def _missing_requirements(patch, all_patches, installed_ids):
    return [required for required in missing_selected_requirements(patch, installed_ids)
            if not (required == "amd_flash" and any(
                _installed_revision_satisfies(all_patches, required, pid) for pid in installed_ids))]


def installed_dependents(data, patch_id):
    """Effective installed patches that directly require ``patch_id``."""
    all_patches = patch_ms41.load_patches()
    _ver, installed_ids, shadowed_ids = _installed_patch_state(data, all_patches)
    effective_ids = installed_ids - shadowed_ids
    return _dependent_ids(data, all_patches, effective_ids, patch_id)


def _display_metadata(patch):
    maturity = "Deprecated" if patch.get("deprecated") else (
        patch.get("maturity") or (
            "Experimental" if patch.get("status") == "EXPERIMENTAL" else "—"))
    if (not patch.get("deprecated") and
            str(patch.get("family_id") or patch.get("id", "")).startswith(
                ("ignition_cut", "launch_control"))):
        maturity = "HIGHLY EXPERIMENTAL"
    validation = patch.get("validation")
    if not validation:
        if patch.get("status") == "BENCH PROVEN":
            validation = "Bench tested"
        elif patch.get("tested") is True:
            validation = "Tested"
        elif patch.get("tested") is False:
            validation = "Untested"
        else:
            validation = "—"
    return {"maturity": maturity, "validation": validation,
            "verification": patch.get("verification", "")}


def _removal_checks_startup(patch_id):
    return (patch_id == "cal_guard" or patch_id.startswith("cal_guard_v")
            or patch_id in ("softbsl_loader", "amd_flash", "amd_flash_v3", "amd_flash_v4"))


def _installed_startup_wait(data, patches):
    """Return the removable wait, or None for an intact image without it."""
    delay = patch_ms41.startup_wait_definition(patches)
    if delay:
        patch_ms41.startup_driver(data, patches)
        if patch_ms41.is_applied(data, delay):
            return delay
        if not patch_ms41.is_absent(data, delay):
            raise PatchError(
                "partial/unknown CalGuard startup wait; restore the startup "
                "anchors from a known-good image before removal")
    return None


def available_patches(data):
    """Selectable patches whose target matches the base's program version, each with a
    health badge. Patches flagged "deprecated" (e.g. a superseded patch version) are never
    offered for selection, but if such a predecessor is already present in `data`, the patch
    that supersedes it carries a `legacy` list (one {id, label} entry per predecessor that is
    currently installed) so the UI can warn the user and offer to remove that old/broken
    revision instead of silently hiding it. `supersedes` may be a single id or a list."""
    all_patches = patch_ms41.load_patches()
    ver, installed_ids, shadowed_ids = _installed_patch_state(data, all_patches)
    effective_ids = installed_ids - shadowed_ids
    startup_owners = {pid for pid in effective_ids if _removal_checks_startup(pid)}
    startup_error = ""
    wait = None
    if startup_owners:
        try:
            wait = _installed_startup_wait(data, all_patches)
        except PatchError as error:
            startup_error = str(error)

    out = []
    for pid, p in sorted(all_patches.items()):
        if pid in PATCH_TAB_HIDDEN_IDS:
            continue
        installed = pid in installed_ids
        required_by = _dependent_ids(data, all_patches, effective_ids, pid)
        removal_error = startup_error if pid in startup_owners else ""
        removable = installed and not required_by and not removal_error
        if p.get("deprecated"):
            # Deprecated patches are hidden UNLESS one is actually installed on this base - then surface a
            # remove-only row so a stray/old install can be reverted directly from the tab (no need to first
            # select its successor). Not selectable/installable; the UI shows only its "Remove" control.
            if not installed or pid in shadowed_ids:
                continue
            out.append({
                "id": pid, "title": p.get("title", ""), "description": p.get("description", ""),
                "user_description": p.get("user_description") or p.get("description", ""),
                "target": ver, "version": p.get("version", ""),
                "status": p.get("status", "DEPRECATED"),
                "tested": p.get("tested"),
                **_display_metadata(p),
                "requires": [], "conflicts": p.get("conflicts", []),
                "ok": False, "badge": removal_error or "DEPRECATED - installed; remove recommended",
                "installed": True, "needs_boot": patch_ms41.needs_boot_write(p),
                "deprecated": True, "removable": removable, "removal_error": removal_error,
                "required_by": required_by, "legacy": [],
            })
            continue
        if not patch_ms41.supports_target(p, ver):
            continue
        errs = patch_ms41.validate_splices(p)
        if removal_error:
            errs.append(removal_error)
        elif installed and pid == "cal_guard" and p.get("startup_wait") and wait is None:
            errs.append("CalGuard startup wait is missing.")
        if pid == "alphan_failsafe":
            problem = patch_ms41.alphan_upgrade_error(data, all_patches)
            if problem:
                errs.append(problem)
        if p.get("allow_direct_upgrade"):
            problem = patch_ms41.direct_upgrade_error(data, p, all_patches)
            if problem:
                errs.append(problem)
        # Prior AMD drivers still support TOP protection. Other dependencies
        # require exact current bytes; supersession alone does not prove compatibility.
        missing_requirements = _missing_requirements(p, all_patches, effective_ids) if installed else []
        if missing_requirements:
            errs.append(
                "MISSING REQUIRED PATCH: " + ", ".join(missing_requirements))
        entry = {
            "id": pid,
            "title": p.get("title", ""),
            "description": p.get("description", ""),
            "user_description": p.get("user_description") or p.get("description", ""),
            "target": ver,
            "version": p.get("version", ""),
            "status": p.get("status", ""),
            "tested": p.get("tested", False),
            **_display_metadata(p),
            "requires": p.get("requires", []),
            "compatible_requires": {
                default: [pid for pid in alternatives if pid in all_patches and
                          (not all_patches[pid].get("deprecated") or installed and pid in effective_ids)]
                for default, alternatives in p.get("compatible_requires", {}).items()
            },
            "conflicts": p.get("conflicts", []),
            "ok": len(errs) == 0,
            "badge": "OK" if not errs else "; ".join(errs),
            "installed": installed,
            "needs_boot": patch_ms41.needs_boot_write(p),
            "deprecated": False, "removable": removable, "removal_error": removal_error,
            "required_by": required_by,
        }
        # A superseding patch (e.g. ignition_cut_v7) can replace one or more predecessors.
        # Flag every predecessor ACTUALLY present on this base so the UI can offer to remove
        # it — an old/broken revision must be reverted before the new one will apply.
        sup = p.get("supersedes")
        sup_ids = [sup] if isinstance(sup, str) else list(sup or [])
        entry["legacy"] = []
        for lid in sup_ids:
            if lid not in installed_ids or lid in shadowed_ids:
                continue
            legacy = {"id": lid, "label": all_patches[lid].get("label", lid)}
            legacy_required_by = _dependent_ids(
                data, all_patches, effective_ids, lid)
            if legacy_required_by:
                legacy["required_by"] = legacy_required_by
            if startup_error and lid in startup_owners:
                legacy["removal_error"] = startup_error
            entry["legacy"].append(legacy)
        direct = p.get("allow_direct_upgrade")
        if pid == "amd_flash":
            # The builder already migrates these exact drivers with TOP protection in place.
            direct = ("amd_flash_v4", "amd_flash_v3")
        if entry["legacy"] and (direct is True or direct and all(
                item["id"] in direct for item in entry["legacy"])):
            entry["can_upgrade"] = not errs
        if (p.get("family_id") in ("launch_control_v22", "launch_control_v23", "launch_control_v24", "launch_control_v25", "launch_control_v26", "launch_control_v27", "launch_control_v28", "launch_control_v29", "launch_control_v30")
                and p["requires"][0] not in effective_ids
                and any(patch_ms41.retains_launch_settings(p, all_patches[item["id"]])
                        for item in entry["legacy"])):
            entry["retained_by"] = p["requires"][0]
        out.append(entry)
    return out


def collisions(selected_ids, patches=None):
    """Return unselected patch IDs excluded by a declared conflict or overlapping edits."""
    if patches is None:
        patches = patch_ms41.load_patches()
    selected_ids = set(selected_ids)
    sel_ranges = []
    declared_conflicts = set()
    for pid in selected_ids:
        if pid in patches:
            sel_ranges += patch_ms41._ranges(patches[pid])
            declared_conflicts.update(patches[pid].get("conflicts", ()))
    blocked = set()
    for pid, p in patches.items():
        if pid in selected_ids:
            continue
        if (pid in declared_conflicts or selected_ids.intersection(p.get("conflicts", ()))
                or any(patch_ms41._overlap(a, b) for b in patch_ms41._ranges(p) for a in sel_ranges)):
            blocked.add(pid)
    return blocked


def revert_patch(base_data, patch_id):
    """Undo one already-applied patch on base_data, restoring its pre-patch stock bytes.
    Returns the new bytes. Raises PatchError (via patch_ms41.revert) if patch_id is unknown
    or not currently applied."""
    patches = patch_ms41.load_patches()
    p = patches.get(patch_id)
    if p is None:
        raise patch_ms41.PatchError(f"no such patch: {patch_id}")
    dependents = installed_dependents(base_data, patch_id)
    if "Launch Control (incomplete)" in dependents:
        raise PatchError("Launch Control still has an installed hook. Restore a complete BIN before removing Ignition Cut.")
    if dependents:
        joined = ", ".join(dependents)
        raise patch_ms41.PatchError(
            f"cannot remove '{patch_id}': installed patch(es) {joined} require it; "
            "remove the dependent patch(es) first"
        )
    result = patch_ms41.revert(bytes(base_data), p)
    if _removal_checks_startup(patch_id):
        delay = _installed_startup_wait(base_data, patches)
        if delay and not patch_ms41.installed_calguard(result, patches):
            result = patch_ms41.revert(result, delay)
    top_guard = patches.get("top_ds2_guard")
    if (bytes(base_data[0x5FFC:0x6000]) == b"\xA5\x5A\x54\xAB"
            and result[0x5FFC:0x6000] != b"\xA5\x5A\x54\xAB"
            and top_guard and patch_ms41.is_applied(result, top_guard)):
        result, _log = patch_ms41.build(result, [], patches=patches, marker="T")
    return result


def build_image(base_data, selected_ids, marker=None, *, removal_source=None):
    """Compose the selected patches onto base_data. Returns (bytes, log_lines).
    For a staged replacement, removal_source is the image before this batch's removals.
    Raises patch_ms41.PatchError on any rejection (bad base, collision, expect mismatch...)."""
    base_data = bytes(base_data)
    selected_ids = list(selected_ids)
    all_patches = patch_ms41.load_patches()
    # A standalone loader removal restores FF. During a replacement the patcher
    # would then default to B, even if the exact loader we just removed was TOP.
    if (marker is None and removal_source is not None and "softbsl_loader" in selected_ids
            and base_data[0x5FFC:0x6000] == b"\xFF" * 4
            and removal_source[0x5FFC:0x6000] != b"\xFF" * 4):
        version = base_version(removal_source)
        if not version or version != base_version(base_data) or not any(
                patch_ms41.supports_target(patch, version)
                and patch_ms41.is_applied(removal_source, patch)
                and patch_ms41.is_absent(base_data, patch)
                for pid, patch in all_patches.items() if pid.startswith("softbsl_loader")):
            raise PatchError("Cannot verify the removed Soft-BSL loader's bank marker.")
        # is_applied checks all four marker bytes, including the complement.
        marker = chr(removal_source[0x5FFE])
    result, log_lines = patch_ms41.build(
        base_data, selected_ids, patches=all_patches, marker=marker)
    _ver, installed_ids, shadowed_ids = _installed_patch_state(
        result, all_patches)
    effective_after_build = installed_ids - shadowed_ids
    missing = {
        patch_id: _missing_requirements(all_patches[patch_id], all_patches, effective_after_build)
        for patch_id in installed_ids - shadowed_ids
    }
    missing = {
        patch_id: required_ids
        for patch_id, required_ids in missing.items()
        if required_ids
    }
    if missing:
        details = "; ".join(
            f"{patch_id} requires {', '.join(required_ids)}"
            for patch_id, required_ids in sorted(missing.items())
        )
        raise PatchError(
            "installed patch dependency is incomplete; select the required "
            f"patch or remove the dependent patch first: {details}")
    return result, log_lines


# SA1 / boot window (file offsets) — the region DS2 and un-armed soft-BSL never write.
SA1_LO  = patch_ms41.BOOT_FILE_LO      # 0x4000
SA1_HI  = patch_ms41.BOOT_FILE_HI      # 0x6000
SA1_LEN = SA1_HI - SA1_LO              # 0x2000


def _boot_patch_definitions(image):
    """Track CalGuard's wait and residue from earlier AMD/standalone-loader builds."""
    patches = patch_ms41.load_patches()
    for driver_id in ("amd_flash", "amd_flash_v4"):
        if driver_id in patches and patch_ms41.is_applied(image, patches[driver_id]):
            # Historical startup anchors are not driver requirements.
            for prior_id in patches[driver_id].get("supersedes", []):
                patches.pop(prior_id, None)
    delay = patch_ms41.startup_wait_definition(patches)
    if delay and patch_ms41.is_applied(image, delay):
        guard = patch_ms41.installed_calguard(image, patches)
        for owner in ([guard] if guard else []) + ["softbsl_loader", "amd_flash", "amd_flash_v4", "amd_flash_v3"]:
            if owner not in patches:
                continue
            patch = patches[owner]
            if patch_ms41.is_applied(image, patch):
                patches[owner] = {**patch, "edits": [*patch["edits"], *delay["edits"]]}
                break
    return patches


def boot_write_patches_in(image):
    """Owners of installed boot/SA1 edits in `image` (file 0x4000-0x5FFF).
    Those bytes are not written by DS2 or an un-armed soft-BSL flash."""
    patches = _boot_patch_definitions(image)
    return sorted(pid for pid, p in patches.items()
                  if patch_ms41.needs_boot_write(p) and patch_ms41.is_applied(image, p))


def boot_patch_read_ranges(image):
    """Minimal merged FILE-offset ranges needed to prove the image's applied SA1 patches.

    Unlike the legacy gate, this does not request the complete 8 KB SA1 window. It includes
    only each applied patch edit's intersection with file 0x4000..0x5FFF. Overlapping and
    directly-adjacent edits are merged; unrelated descriptor/identity bytes are never read.
    """
    patches = _boot_patch_definitions(image)
    ranges = []
    for patch_id in boot_write_patches_in(image):
        for edit in patches[patch_id]["edits"]:
            lo = max(int(edit["off"]), SA1_LO)
            hi = min(int(edit["off"]) + len(bytes.fromhex(edit["data"])), SA1_HI)
            if lo < hi:
                ranges.append((lo, hi))
    merged = []
    for lo, hi in sorted(ranges):
        if merged and lo <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
        else:
            merged.append((lo, hi))
    return merged


def sa1_window(evidence):
    """Normalize ECU evidence to the SA1 byte window (file 0x4000..0x5FFF, len 0x2000): accepts
    a full 256 KB ROM read (slices it), an already-sliced 0x2000 SA1 buffer, or None. Returns
    None if the input can't supply the whole window (the caller then fails safe)."""
    if evidence is None:
        return None
    b = bytes(evidence)
    if len(b) == SA1_LEN:
        return b
    if len(b) >= SA1_HI:
        return b[SA1_LO:SA1_HI]
    return None


def _sa1_edits_present(patch, ecu_sa1, image):
    """True iff every SA1-region byte this patch writes is already present in `ecu_sa1`. Edit
    bytes OUTSIDE [0x4000, 0x6000) are ignored — those are delivered by the normal DS2 / soft-BSL
    write; only the SA1 portion is at risk of being dropped. Scoping to the patch's own edit
    bytes is what keeps per-unit descriptor/coding drift (serial, VIN, boot-CRC) from tripping
    the gate — that drift is real but lies outside every boot patch's edits.
    Compare the actual target bytes, including its bank marker, not the descriptor's
    default BOTTOM marker."""
    for e in patch["edits"]:
        off = e["off"]
        dat = bytes.fromhex(e["data"])
        a = max(off, SA1_LO)
        b = min(off + len(dat), SA1_HI)
        if a >= b:
            continue                                   # this edit doesn't touch SA1
        if image[a:b] != ecu_sa1[a - SA1_LO:b - SA1_LO]:
            return False
    return True


def _sparse_bytes(reads, lo, hi):
    """Return [lo,hi) from sparse ``(file_offset, bytes)`` reads, or None if uncovered."""
    for start, data in reads:
        data = bytes(data)
        if start <= lo and hi <= start + len(data):
            return data[lo - start:hi - start]
    return None


def missing_boot_patches_sparse(image, reads):
    """Sparse equivalent of :func:`missing_boot_patches` for the live pre-erase gate.

    ``reads`` contains ``(file_offset, bytes)`` entries produced from
    :func:`boot_patch_read_ranges`. Missing coverage fails safe and reports the patch missing.
    """
    patches = _boot_patch_definitions(image)
    missing = []
    for patch_id in boot_write_patches_in(image):
        present = True
        for edit in patches[patch_id]["edits"]:
            off = int(edit["off"])
            expected = bytes.fromhex(edit["data"])
            lo = max(off, SA1_LO)
            hi = min(off + len(expected), SA1_HI)
            if lo >= hi:
                continue
            actual = _sparse_bytes(reads, lo, hi)
            if actual != image[lo:hi]:
                present = False
                break
        if not present:
            missing.append(patch_id)
    return missing


def missing_boot_patches(image, ecu_evidence):
    """Boot/SA1 patch ids carried by `image` whose SA1 bytes the connected ECU does NOT already
    have — i.e. the bytes a DS2 / un-armed soft-BSL flash would silently drop. `ecu_evidence` is
    the ECU's live SA1 window (file 0x4000..0x5FFF), a full ROM read (auto-sliced), or None.
    None means no usable evidence → every boot patch is reported missing (conservative fail-safe:
    better a false block than a silent partial patch). Only the patch's own SA1 edit bytes are
    compared, so variant conversions and per-unit identity drift never register as missing."""
    win = sa1_window(ecu_evidence)
    patches = _boot_patch_definitions(image)
    return [pid for pid in boot_write_patches_in(image)
            if win is None or not _sa1_edits_present(patches[pid], win, image)]
