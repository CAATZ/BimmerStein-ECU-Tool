import hashlib

import pytest

import checksum
import patch_service
from tests.conftest import ref


CASES = (
    (
        "MS41.0",
        ["ignition_cut_v33_ms410", "launch_control_v30_ms410", "vanos_minrpm_v3_ms410"],
        {"ignition_cut_v33_ms410": 12, "launch_control_v30_ms410": 24,
         "vanos_minrpm_v3_ms410": 1},
    ),
    (
        "MS41.1",
        ["ignition_cut_v33_ms411", "launch_control_v30_ms411", "vanos_minrpm_v2_ms411"],
        {"ignition_cut_v33_ms411": 12, "launch_control_v30_ms411": 24,
         "vanos_minrpm_v2_ms411": 1},
    ),
    (
        "MS41.2",
        ["ignition_cut_v33_ms412", "launch_control_v30_ms412"],
        {"ignition_cut_v33_ms412": 12, "launch_control_v30_ms412": 24},
    ),
    (
        "MS41.3",
        ["ignition_cut_v33", "launch_control_v30"],
        {"ignition_cut_v33": 12, "launch_control_v30": 24},
    ),
)

EXPECTED_PARAMETER_IDS = {
    "ignition_cut_v10": {"CUTSW", "CUTRPM", "CUT_HYST", "CUT_IPW"},
    "launch_control_v12": {
        "LC_SW", "LC_CUTTYPE", "LC_CLUTCHPOL", "LC_MAXRPM", "LC_ARMSPEED",
        "LC_MAXSPEED", "LC_MINTPS", "LC_HARDRPM", "LC_HYST", "LC_IPW",
        "LC_FUEL_HYST_B", "LC_FUEL_HYST_A", "LC_IGN_ANGLE",
    },
    "vanos_minrpm": {"VANOSRPM"},
}
EXPECTED_PARAMETER_IDS["ignition_cut_v33"] = EXPECTED_PARAMETER_IDS["ignition_cut_v10"] - {"CUT_IPW"} | {
    "CUT_RETARD_RANGE", "CUT_IGN_ANGLE", "CUT_MODE", "CUT_TRANSITION", "CUT_REL", "CUT_FUEL_PCT",
    "CUT_PROGRESSIVE_RANGE", "CUT_PROGRESSIVE_MAX", "CUT_MAX_ECT",
}
EXPECTED_PARAMETER_IDS["launch_control_v30"] = EXPECTED_PARAMETER_IDS["launch_control_v12"] - {"LC_IPW"} | {
    "LC_RETARD_RANGE", "LC_CUT_IGN_ANGLE", "LC_MODE", "LC_REL", "LC_TRANSITION",
    "LC_FUEL_MODE", "LC_FUEL_REL", "LC_FUEL_PCT", "LC_RELEASE",
    "LC_PROGRESSIVE_RANGE", "LC_PROGRESSIVE_MAX", "LC_MAX_ECT",
}


@pytest.mark.parametrize("checksum_ok", [True, False])
def test_installable_patch_exposes_schema_but_cannot_be_edited_directly(monkeypatch, checksum_ok):
    image = bytes(256 * 1024)
    monkeypatch.setattr(patch_service, "base_version", lambda _data: "MS41.3")
    monkeypatch.setattr(patch_service, "available_patches", lambda _data: [{
        "id": "ignition_cut_v33", "installed": False, "deprecated": False,
        "ok": True, "badge": "OK",
    }])
    monkeypatch.setattr(
        patch_service.checksum, "verify_checksum", lambda _data: (checksum_ok, []),
    )
    monkeypatch.setattr(
        patch_service, "_public_parameter",
        lambda _image, _patch, spec: {"id": spec["id"]},
    )

    groups = patch_service.editable_parameters(image)

    assert [group["patch_id"] for group in groups] == ["ignition_cut_v33"]
    assert groups[0]["editable"] is True
    with pytest.raises(patch_service.PatchError, match="not an editable current installation"):
        patch_service.apply_parameter_changes(
            image, "ignition_cut_v33", {"CUTRPM": "4000"},
        )


def _built(variant, patch_ids):
    return patch_service.build_image(ref(variant), patch_ids)[0]


@pytest.mark.parametrize("family,key", [
    ("ignition_cut_v33", "CUT_MAX_ECT"), ("launch_control_v30", "LC_MAX_ECT"),
])
def test_coolant_editor_distinguishes_off_zero_and_invalid_bytes(family, key):
    specs = patch_service._EDITABLE_PARAMETER_FAMILIES[family]
    spec = next(s for s in specs if s["id"] == key)
    assert spec["units"] == "°C" and spec["decimals"] == 2
    for raw in range(256):
        token, text = patch_service._decode_parameter(spec, raw)
        if raw == 255:
            assert (token, text) == ("@off", "Off")
        elif 64 <= raw <= 244:
            assert token == f"{raw * .75 - 48:.2f}" and text == f"{token} °C"
        else:
            assert token == f"@raw:{raw:02X}"
            with pytest.raises(patch_service.PatchError):
                patch_service._encode_parameter(spec, token)
            continue
        assert patch_service._encode_parameter(spec, token) == raw
    assert patch_service._encode_parameter(spec, "100") == 197
    for bad in ("-0.01", "135.01", "143.25", "NaN", "@stock"):
        with pytest.raises(patch_service.PatchError):
            patch_service._encode_parameter(spec, bad)


@pytest.mark.parametrize("variant,patch_ids,_expected", CASES)
def test_v33_timing_upgrade_retains_configured_limits_and_launch(variant, patch_ids, _expected):
    engine = patch_service.patch_ms41
    catalog = engine.load_patches()
    base = ref(variant)
    for count in (1, 2):
        ids = patch_ids[:count]
        previous = [pid.replace(catalog[pid]["family_id"], catalog[pid]["family_id"] + "_r1")
                    for pid in ids]
        original = bytearray(engine.build(base, previous, allow_deprecated=True)[0])
        original[0x11A75:0x11A75 + count] = bytes([197, 204][:count])
        original = bytes(checksum.correct_verified_checksums(original)[0])
        assert all(catalog[pid]["deprecated"] and engine.is_applied(original, catalog[pid])
                   for pid in previous)
        updated = patch_service.build_image(original, [ids[0]])[0]
        assert updated[0x10000:0x18000] == original[0x10000:0x18000]
        assert all(engine.is_applied(updated, catalog[pid]) for pid in ids)
        assert not any(engine.is_applied(updated, catalog[pid]) for pid in previous)
        assert patch_service.build_image(updated, [ids[0]])[0] == updated
        assert all(checksum.checksum_status(updated)[key] for key in ("boot", "program", "cal"))


@pytest.mark.parametrize("variant,patch_ids,_expected", CASES)
def test_coolant_settings_are_opt_in_across_upgrade_and_independent_edits(variant, patch_ids, _expected):
    cut, launch = patch_ids[:2]
    old = [cut.replace("v33", "v32"), launch.replace("v30", "v29")]
    engine = patch_service.patch_ms41
    source = bytearray(engine.build(ref(variant), old, allow_deprecated=True)[0])
    source[0x11A75:0x11A77] = bytes([197, 198])  # Plausible but unowned in V32/V29.
    source = bytes(checksum.correct_verified_checksums(source)[0])
    groups = {g["patch_id"]: g["parameters"] for g in patch_service.editable_parameters(source)}
    for pid, key in ((cut, "CUT_MAX_ECT"), (launch, "LC_MAX_ECT")):
        setting = next(p for p in groups[pid] if p["id"] == key)
        assert setting["current"] == "@off" and setting["raw_hex"] == "FF"
        assert setting["specials"] == [{"value": "@off", "label": "Off", "display_text": "Coolant protection off"}]
    upgraded = patch_service.build_image(source, [cut])[0]
    assert upgraded[0x11A75:0x11A77] == bytes([255, 255])
    configured = patch_service.apply_parameter_changes(upgraded, cut, {"CUT_MAX_ECT": "100"})[0]
    assert configured[0x11A75:0x11A77] == bytes([197, 255])
    both = patch_service.apply_parameter_changes(configured, launch, {"LC_MAX_ECT": "105"})[0]
    assert both[0x11A75:0x11A77] == bytes([197, 204]) and checksum.verify_checksum(both)[0]
    assert patch_service.build_image(both, [cut, launch])[0] == both
    assert patch_service.apply_parameter_changes(both, launch, {"LC_MAX_ECT": "@off"})[0] == configured
    assert patch_service.apply_parameter_changes(configured, cut, {"CUT_MAX_ECT": "@off"})[0] == upgraded
    detached = patch_service.revert_patch(both, launch)
    assert patch_service.build_image(detached, [launch])[0] == configured


@pytest.mark.parametrize("pid,key,enable", [
    ("ignition_cut_v33", "CUT_MAX_ECT", {"CUTSW": "always"}),
    ("launch_control_v30", "LC_MAX_ECT", {"LC_SW": "always", "LC_ARMSPEED": "1",
                                          "LC_MAXSPEED": "10", "LC_CUTTYPE": "ignition"}),
])
def test_imported_invalid_coolant_limit_requires_repair_only_for_active_spark_mode(pid, key, enable):
    source = bytearray(_built("MS41.3", ["ignition_cut_v33", "launch_control_v30"]))
    addr = patch_service.definitions()[pid]["cave"]["cals"][key]
    source[addr] = 254
    source = bytes(checksum.correct_verified_checksums(source)[0])
    with pytest.raises(patch_service.PatchError, match=key):
        patch_service.apply_parameter_changes(source, pid, enable)
    if key.startswith("LC_"):
        fuel = patch_service.apply_parameter_changes(source, pid, enable | {"LC_CUTTYPE": "fuel"})[0]
        assert fuel[addr] == 254
    repaired = patch_service.apply_parameter_changes(source, pid, enable | {key: "@off"})[0]
    assert repaired[addr] == 255


@pytest.mark.parametrize("owner,angle", [
    ("CUT", "CUT_IGN_ANGLE"), ("LC", "LC_CUT_IGN_ANGLE"), ("LC_FUEL", "LC_IGN_ANGLE"),
])
@pytest.mark.parametrize("mode,bad,good", [
    ("absolute", 128, "24"), ("relative", 65, "24"), ("relative", 0, "0.375"),
])
def test_imported_invalid_timing_target_requires_explicit_repair_before_activation(owner, angle, mode, bad, good):
    cut, launch = "ignition_cut_v33", "launch_control_v30"
    pid = cut if owner == "CUT" else launch
    target = angle if mode == "absolute" else owner + "_REL"
    field = owner + "_MODE"
    source = bytearray(_built("MS41.3", [cut, launch]))
    cals = patch_service.definitions()[pid]["cave"]["cals"]
    source[cals[target]] = bad
    source = bytes(checksum.correct_verified_checksums(source)[0])
    group = next(g for g in patch_service.editable_parameters(source) if g["patch_id"] == pid)
    setting = next(p for p in group["parameters"] if p["id"] == target)
    assert setting["current"] == f"@raw:{bad:02X}"
    assert "disabled" not in setting["current_display"]
    enable = ({"CUTSW": "always"} if pid == cut else
              {"LC_SW": "always", "LC_ARMSPEED": "5", "LC_MAXSPEED": "30",
               "LC_CUTTYPE": "fuel" if owner == "LC_FUEL" else "ignition"})
    enabled = patch_service.apply_parameter_changes(source, pid, enable)[0]
    assert enabled[cals[target]] == bad  # Retained target while timing is off.
    feedback = patch_service.parameter_feedback(group["parameters"], enable | {field: mode})
    assert "Invalid timing target" in feedback[target]
    if owner != "LC_FUEL":
        assert "Correct the timing target" in feedback[owner + "_RETARD_RANGE"]
        assert "Coolant recovery" not in feedback[target]
        hot = enable | {field: mode, owner + "_MAX_ECT": "100"}
        assert "Coolant recovery" in patch_service.parameter_feedback(group["parameters"], hot)[target]
        assert "Coolant recovery" not in patch_service.parameter_feedback(group["parameters"], hot | {field: "off"})[target]
    with pytest.raises(patch_service.PatchError, match=target):
        patch_service.apply_parameter_changes(enabled, pid, {field: mode})
    corrected = patch_service.apply_parameter_changes(enabled, pid, {field: mode, target: good})[0]
    assert corrected[cals[target]] == (127 if mode == "absolute" else 1 if bad == 0 else 64)
    assert checksum.verify_checksum(corrected)[0]


@pytest.mark.parametrize("prefix", ["CUT", "LC"])
def test_percentage_editor_roundtrips_only_exact_whole_percent_encodings(prefix):
    family = "ignition_cut_v33" if prefix == "CUT" else "launch_control_v30"
    spec = next(s for s in patch_service._EDITABLE_PARAMETER_FAMILIES[family] if s["id"] == prefix + "_FUEL_PCT")
    exact = {patch_service._encode_parameter(spec, str(pct)): str(pct) for pct in range(-80, 81)}
    for word in range(819, 7374):
        current, display = patch_service._decode_parameter(spec, word)
        assert current == exact.get(word, f"@raw:{word:04X}")
        if word not in exact:
            assert display == f"{100 * (word - 4096) / 4096:+.4f} % (0x{word:04X})"
    assert patch_service._decode_parameter(spec, 4096) == ("0", "0 %")


@pytest.mark.parametrize("variant,patch_ids,_expected", CASES)
@pytest.mark.parametrize("old_cut,old_launch", [("v25", "v22"), ("v26", "v23")])
def test_uncapped_preserves_both_percentage_tunes_across_upgrade_and_reinstall(
        variant, patch_ids, _expected, old_cut, old_launch):
    engine = patch_service.patch_ms41
    cut, launch = patch_ids[:2]
    old = [cut.replace("v33", old_cut), launch.replace("v30", old_launch)]
    source = bytearray(engine.build(ref(variant), old, allow_deprecated=True)[0])
    definitions = patch_service.definitions()
    demands = {"MS41.0": (80, -80), "MS41.1": (0, -20),
               "MS41.2": (20, 0), "MS41.3": (-37, 44)}[variant]
    settings = ({"CUT_MODE": 1, "CUT_REL": 12, "CUT_TRANSITION": 0, "CUT_IGN_ANGLE": 79,
                 "CUT_RETARD_RANGE": 9},
                {"LC_MODE": 0, "LC_REL": 32, "LC_TRANSITION": 1, "LC_CUT_IGN_ANGLE": 95,
                 "LC_RETARD_RANGE": 10, "LC_FUEL_MODE": 1, "LC_FUEL_REL": 7, "LC_IGN_ANGLE": 52})
    for pid, fields, percent in zip(old, settings, demands):
        cals = definitions[pid]["cave"]["cals"]
        for name, value in fields.items():
            source[cals[name]] = value
        addr = cals["CUT_FUEL_PCT" if pid == old[0] else "LC_FUEL_PCT"]
        source[addr:addr+2] = round((100 + percent) * 4096 / 100).to_bytes(2, "little")
    source = bytes(checksum.correct_verified_checksums(source)[0])
    groups = {g["patch_id"]: g for g in patch_service.editable_parameters(source)}
    for pid, pct in zip((cut, launch), demands):
        assert not groups[pid].get("previous_ipw")
        fuel = next(f for f in groups[pid]["parameters"] if f["id"].endswith("_FUEL_PCT"))
        assert fuel["current"] == str(pct)
        assert "does not limit pulse duration" in fuel["description"]
        preview = patch_service.fuel_upgrade_preview(groups[pid], {})
        assert ("longer injector pulses" in preview) == (pct > 0)
        assert not patch_service.fuel_upgrade_preview(groups[pid], {fuel["id"]: "0"})
        assert not patch_service.fuel_upgrade_preview(groups[pid], {fuel["id"]: "-20"})
    upgraded, _ = patch_service.build_image(source, [cut])
    assert engine.is_applied(upgraded, definitions[launch])
    assert not any(g.get("fuel_upgrade_notice") for g in patch_service.editable_parameters(upgraded))
    for pid in (cut, launch):
        for name, addr in definitions[pid]["cave"]["cals"].items():
            if "_PROGRESSIVE_" in name:
                assert upgraded[addr] == (6 if name.endswith("_MAX") else 0)
                continue
            width = 2 if name.endswith("_FUEL_PCT") else 1
            assert upgraded[addr:addr + width] == source[addr:addr + width], name
    removed = patch_service.revert_patch(patch_service.revert_patch(upgraded, launch), cut)
    assert patch_service.build_image(removed, [cut, launch])[0] == upgraded


@pytest.mark.parametrize("variant,patch_ids,_expected", CASES)
def test_launch_upgrade_keeps_existing_tune(variant, patch_ids, _expected):
    cut, launch = patch_ids[:2]
    engine = patch_service.patch_ms41
    patches = engine.load_patches()
    prior = patches[launch]["supersedes"][-1]
    old_cals = patches[prior]["cave"]["cals"]
    release = patches[launch]["cave"]["cals"]["LC_RELEASE"]
    stock = ref(variant)
    previous_cut = patches[cut]["supersedes"][-1]
    old = bytearray(engine.build(stock, [previous_cut, prior], allow_deprecated=True)[0])
    for key, value in dict(LC_SW=2, LC_CLUTCHPOL=1, LC_CUTTYPE=1, LC_MAXRPM=125,
                           LC_ARMSPEED=5, LC_MAXSPEED=30, LC_MINTPS=128, LC_MODE=1,
                           LC_FUEL_HYST_A=5, LC_FUEL_HYST_B=2, LC_REL=31,
                           LC_FUEL_MODE=0, LC_IGN_ANGLE=74, LC_TRANSITION=0).items():
        old[old_cals[key]] = value
    q12 = old_cals["LC_FUEL_PCT"]
    old[q12:q12 + 2] = (4915).to_bytes(2, "little")
    old = bytes(checksum.correct_verified_checksums(old)[0])
    if cut == previous_cut:
        assert patch_service.build_image(old, [cut])[0] == old
    entry = next(e for e in patch_service.available_patches(old) if e["id"] == launch)
    assert entry["can_upgrade"] and entry.get("retained_by") == (cut if cut != previous_cut else None)
    preview = next(g for g in patch_service.editable_parameters(old) if g["patch_id"] == launch)
    assert not preview.get("previous_ipw") and not preview.get("fuel_upgrade_notice")
    upgraded = patch_service.build_image(old, [cut] if cut != previous_cut else [launch])[0]
    assert upgraded == patch_service.build_image(old, [cut, launch])[0]
    assert engine.is_applied(upgraded, patches[cut]) and engine.is_applied(upgraded, patches[launch])
    for name, addr in old_cals.items():
        assert upgraded[addr] == old[addr], name
    assert upgraded[release] == 255
    installed = next(g for g in patch_service.editable_parameters(upgraded) if g["patch_id"] == launch)
    assert installed["parameters"] == preview["parameters"]
    edited = patch_service.apply_parameter_changes(upgraded, launch, {"LC_RELEASE": "switch"})[0]
    assert edited[release] == 0 and patch_service.build_image(edited, [launch])[0] == edited
    assert patch_service.apply_parameter_changes(edited, launch, {"LC_RELEASE": "hold"})[0] == upgraded
    restored = patch_service.revert_patch(edited, launch)
    assert engine.is_applied(restored, patches[cut]) and restored[release] == 0
    assert patch_service.build_image(restored, [launch])[0] == edited
    damaged = bytearray(old)
    damaged[patches[prior]["cave"]["base"] + 1] ^= 1
    with pytest.raises(engine.PatchError, match="Partial|PARTIAL"):
        engine.build(damaged, [launch])


def test_launch_release_unknown_byte_is_not_silently_overwritten():
    engine = patch_service.patch_ms41
    patches = engine.load_patches()
    launch = "launch_control_v30"
    address = patches[launch]["cave"]["cals"]["LC_RELEASE"]
    source = bytearray(ref("MS41.3"))
    source[address] = 0x13
    with pytest.raises(engine.PatchError, match="already in use"):
        engine.build(source, ["ignition_cut_v33", launch])
    installed = bytearray(_built("MS41.3", ["ignition_cut_v33", launch]))
    installed[address] = 0x13
    installed = bytes(checksum.correct_verified_checksums(installed)[0])
    group = next(g for g in patch_service.editable_parameters(installed) if g["patch_id"] == launch)
    assert next(p for p in group["parameters"] if p["id"] == "LC_RELEASE")["current"] == "@raw:13"
    assert patch_service.apply_parameter_changes(installed, launch, {"LC_HYST": "96"})[0][address] == 0x13


@pytest.mark.parametrize("word,retained_timing", [(4915, False), (4096, False), (4914, True)])
def test_detached_fuel_requires_both_percentage_encoding_and_timing_controls(word, retained_timing):
    cut, launch = "ignition_cut_v33", "launch_control_v30"
    source = bytearray(ref("MS41.3"))
    cals = patch_service.definitions()[cut]["cave"]["cals"]
    if retained_timing:
        source[cals["CUT_MODE"]] = 1
        source[cals["CUT_REL"]] = 10
        source[cals["CUT_TRANSITION"]] = 0
        source[cals["CUT_IGN_ANGLE"]] = 71
    addr = cals["CUT_FUEL_PCT"]
    # 4915 and 4096 also represent +20% and 0% in Q12. 4914 is off the 1% grid.
    source[addr:addr + 2] = word.to_bytes(2, "little")
    source[cals["CUT_RETARD_RANGE"]] = 9
    source = bytes(checksum.correct_verified_checksums(source)[0])
    groups = {g["patch_id"]: g for g in patch_service.editable_parameters(source)}
    # The detached neutral encoding is already 0%. Adding curve defaults
    # alone must not report a change to that fuel word.
    preview = patch_service.fuel_upgrade_preview(groups[cut], {})
    assert ("Unidentified fuel setting" in preview) == (word != 4096)
    assert not groups[launch].get("previous_ipw")
    installed, _ = patch_service.build_image(source, [cut])
    assert int.from_bytes(installed[addr:addr + 2], "little") == 4096
    assert installed[cals["CUT_RETARD_RANGE"]] == 9
    if retained_timing:
        assert installed[cals["CUT_MODE"]] == 1 and installed[cals["CUT_REL"]] == 10
        assert installed[cals["CUT_TRANSITION"]] == 0 and installed[cals["CUT_IGN_ANGLE"]] == 71


def test_installed_parameter_writes_still_require_valid_checksums():
    source = bytearray(_built("MS41.3", ["ignition_cut_v33"]))
    source[0x5C80] ^= 1  # Stored boot checksum, outside the patch's executable bytes.
    group = next(group for group in patch_service.editable_parameters(source)
                 if group["patch_id"] == "ignition_cut_v33")
    assert not group["editable"]
    assert "checksum" in group["blocked_reason"].lower()
    with pytest.raises(patch_service.PatchError, match="checksum"):
        patch_service.apply_parameter_changes(source, "ignition_cut_v33", {"CUTRPM": "4000"})


@pytest.mark.parametrize("variant,patch_ids,expected", CASES)
def test_parameter_inventory_is_exact_and_address_free(variant, patch_ids, expected):
    groups = patch_service.editable_parameters(_built(variant, patch_ids))

    assert {group["patch_id"]: len(group["parameters"]) for group in groups} == expected
    assert all(group["editable"] for group in groups)
    assert all(len(group["descriptor_token"]) == 64 for group in groups)
    assert all("offset" not in parameter for group in groups for parameter in group["parameters"])
    assert all(parameter["id"] != "VERSION_MARKER"
               for group in groups for parameter in group["parameters"])
    for group in groups:
        family = patch_service.definitions()[group["patch_id"]].get(
            "family_id", group["patch_id"])
        assert {parameter["id"] for parameter in group["parameters"]} == (
            EXPECTED_PARAMETER_IDS[family]
        )


@pytest.mark.parametrize(
    "variant,patch_id",
    (
        ("MS41.0", "ignition_cut_v33_ms410"),
        ("MS41.1", "ignition_cut_v33_ms411"),
        ("MS41.2", "ignition_cut_v33_ms412"),
        ("MS41.3", "ignition_cut_v33"),
    ),
)
def test_ignition_parameters_round_trip_without_touching_identity(variant, patch_id):
    source = _built(variant, [patch_id])
    group = patch_service.editable_parameters(source)[0]
    source_identity = source[0x5CD5:0x5F8B]

    result, report = patch_service.apply_parameter_changes(
        source,
        patch_id,
        {"CUTSW": "pin80", "CUTRPM": "4001", "CUT_HYST": "48", "CUT_FUEL_PCT": "-80"},
        expected_sha256=hashlib.sha256(source).hexdigest(),
        expected_descriptor_token=group["descriptor_token"],
    )

    patch = patch_service.definitions()[patch_id]
    cals = patch["cave"]["cals"]
    assert result[cals["CUTSW"]] == 0x01
    assert result[cals["CUTRPM"]] == 125
    assert result[cals["CUT_HYST"]] == 2
    assert result[cals["CUT_FUEL_PCT"]:cals["CUT_FUEL_PCT"] + 2] == b"\x33\x03"
    assert result[0x5CD5:0x5F8B] == source_identity
    assert checksum.verify_checksum(bytearray(result))[0]
    assert report["source_sha256"] == hashlib.sha256(source).hexdigest()
    assert report["result_sha256"] == hashlib.sha256(result).hexdigest()
    assert len(report["changes"]) == 4
    applied = {change["parameter_id"]: change["after"] for change in report["changes"]}
    assert applied["CUTRPM"] == "4000 RPM"
    assert applied["CUT_HYST"] == "64 RPM"


def test_launch_parameters_validate_and_keep_named_sentinels():
    source = _built("MS41.3", ["ignition_cut_v33", "launch_control_v30"])
    groups = {group["patch_id"]: group for group in patch_service.editable_parameters(source)}
    launch = groups["launch_control_v30"]
    hard = next(parameter for parameter in launch["parameters"]
                if parameter["id"] == "LC_HARDRPM")
    assert hard["current"] == "@auto"
    assert hard["current_display"] == "Automatic"

    result, _report = patch_service.apply_parameter_changes(
        source,
        "launch_control_v30",
        {
            "LC_SW": "pin80", "LC_CUTTYPE": "fuel", "LC_CLUTCHPOL": "active_low",
            "LC_MAXRPM": "4000", "LC_ARMSPEED": "5", "LC_MAXSPEED": "10",
            "LC_MINTPS": "50", "LC_HARDRPM": "4192", "LC_HYST": "64",
            "LC_FUEL_PCT": "0",
        },
        expected_descriptor_token=launch["descriptor_token"],
    )
    values = {
        parameter["id"]: parameter
        for group in patch_service.editable_parameters(result)
        if group["patch_id"] == "launch_control_v30"
        for parameter in group["parameters"]
    }
    assert values["LC_MAXRPM"]["current"] == "4000"
    assert values["LC_HARDRPM"]["current"] == "4192"
    assert values["LC_FUEL_PCT"]["current"] == "0"
    assert values["LC_MINTPS"]["current"] == "49.82"


def test_launch_relationships_fail_closed_when_enabled():
    source = _built("MS41.3", ["ignition_cut_v33", "launch_control_v30"])
    with pytest.raises(patch_service.PatchError, match="LC_MAXSPEED"):
        patch_service.apply_parameter_changes(
            source,
            "launch_control_v30",
            {"LC_SW": "pin80", "LC_ARMSPEED": "10", "LC_MAXSPEED": "5"},
        )


@pytest.mark.parametrize("variant,patch_ids,_expected", CASES)
@pytest.mark.parametrize("mode", ("always", "pin80", "pin81", "pin82"))
def test_enabled_launch_requires_explicit_strategy_and_physical_input_polarity(
        variant, patch_ids, _expected, mode):
    source = _built(variant, patch_ids)
    launch = patch_ids[1]
    cals = patch_service.definitions()[launch]["cave"]["cals"]
    assert source[cals["LC_CUTTYPE"]] == source[cals["LC_CLUTCHPOL"]] == 255
    changes = {"LC_SW": mode, "LC_ARMSPEED": "1", "LC_MAXSPEED": "10"}
    with pytest.raises(patch_service.PatchError, match="LC_CUTTYPE"):
        patch_service.apply_parameter_changes(source, launch, changes)
    changes["LC_CUTTYPE"] = "ignition"
    if mode == "always":
        result = patch_service.apply_parameter_changes(source, launch, changes)[0]
        assert result[cals["LC_CLUTCHPOL"]] == 255  # Ignored in Always mode.
    else:
        with pytest.raises(patch_service.PatchError, match="LC_CLUTCHPOL"):
            patch_service.apply_parameter_changes(source, launch, changes)
        for polarity, raw in (("active_high", 0), ("active_low", 1)):
            result = patch_service.apply_parameter_changes(
                source, launch, dict(changes, LC_CLUTCHPOL=polarity))[0]
            assert result[cals["LC_CLUTCHPOL"]] == raw
    assert result[cals["LC_CUTTYPE"]] == 1
    assert checksum.verify_checksum(bytearray(result))[0]


@pytest.mark.parametrize("variant,patch_ids,_expected", CASES)
def test_disabled_launch_preserves_unknown_choices_and_can_disable_invalid_existing_setup(
        variant, patch_ids, _expected):
    source = bytearray(_built(variant, patch_ids))
    launch = patch_ids[1]
    cals = patch_service.definitions()[launch]["cave"]["cals"]
    source[cals["LC_CUTTYPE"]] = 254
    source[cals["LC_CLUTCHPOL"]] = 253
    source[cals["LC_ARMSPEED"]] = 1
    source[cals["LC_MAXSPEED"]] = 10
    source = bytes(checksum.correct_checksums(source, correct_program=False)[0])
    edited = patch_service.apply_parameter_changes(source, launch, {"LC_MAXRPM": "4000"})[0]
    assert edited[cals["LC_CUTTYPE"]] == 254 and edited[cals["LC_CLUTCHPOL"]] == 253
    existing = bytearray(edited)
    existing[cals["LC_SW"]] = 1
    existing = bytes(checksum.correct_checksums(existing, correct_program=False)[0])
    with pytest.raises(patch_service.PatchError, match="LC_CUTTYPE"):
        patch_service.apply_parameter_changes(existing, launch, {"LC_MAXRPM": "5000"})
    disabled = patch_service.apply_parameter_changes(existing, launch, {"LC_SW": "off"})[0]
    assert disabled == edited
    unknown_switch = bytearray(existing)
    unknown_switch[cals["LC_SW"]] = 3
    unknown_switch = bytes(checksum.correct_checksums(unknown_switch, correct_program=False)[0])
    with pytest.raises(patch_service.PatchError, match="LC_SW"):
        patch_service.apply_parameter_changes(unknown_switch, launch, {"LC_CUTTYPE": "ignition"})


def test_ms410_throttle_angle_schema_preserves_every_raw_value():
    patch = patch_service.definitions()["launch_control_v30_ms410"]
    spec = next(spec for spec in patch_service._parameter_specs(patch) if spec["id"] == "LC_MINTPS")
    assert spec["units"] == "° throttle" and spec["maximum"] == "119.5"
    for raw in range(256):
        value, _ = patch_service._decode_parameter(spec, raw)
        assert patch_service._encode_parameter(spec, value) == raw
        assert patch_service.normalize_parameter_value(spec, value) == value
    assert patch_service._encode_parameter(spec, "50") == 107
    assert patch_service._encode_parameter(spec, "119.5") == 255
    for suffix in ("_ms411", "_ms412", ""):
        other = next(spec for spec in patch_service._parameter_specs(
            patch_service.definitions()["launch_control_v30" + suffix]) if spec["id"] == "LC_MINTPS")
        assert (other["units"], other["step"], other["maximum"]) == ("%", "0.47", "119.85")


@pytest.mark.parametrize("raw", (0, 1, 106, 128, 254, 255))
def test_ms410_throttle_display_and_save_leave_unchanged_calibration_byte(raw):
    launch = "launch_control_v30_ms410"
    source = bytearray(_built("MS41.0", ["ignition_cut_v33_ms410", launch]))
    offset = patch_service.definitions()[launch]["cave"]["cals"]["LC_MINTPS"]
    source[offset] = raw
    source = bytes(checksum.correct_checksums(source, correct_program=False)[0])
    group = next(group for group in patch_service.editable_parameters(source) if group["patch_id"] == launch)
    parameter = next(parameter for parameter in group["parameters"] if parameter["id"] == "LC_MINTPS")
    assert parameter["units"] == "° throttle" and parameter["raw_hex"] == f"{raw:02X}"
    expected = patch_service.apply_parameter_changes(source, launch, {"LC_HYST": "64"})[0]
    actual = patch_service.apply_parameter_changes(source, launch, {
        "LC_HYST": "64", "LC_MINTPS": parameter["current"],
    })[0]
    assert actual == expected and actual[offset] == raw


@pytest.mark.parametrize("variant,patch_ids,_expected", CASES)
@pytest.mark.parametrize("hard_rpm", ("0", "3968", "4000", "4192", "@auto"))
def test_launch_fuel_hard_rpm_accepts_below_equal_above_soft_and_auto(
        variant, patch_ids, _expected, hard_rpm):
    source = _built(variant, patch_ids)
    patch_id = next(name for name in patch_ids if name.startswith("launch_control_"))
    result, _report = patch_service.apply_parameter_changes(source, patch_id, {
        "LC_SW": "always", "LC_CUTTYPE": "fuel", "LC_ARMSPEED": "1",
        "LC_MAXSPEED": "10", "LC_MAXRPM": "4000", "LC_HARDRPM": hard_rpm,
    })
    cals = patch_service.definitions()[patch_id]["cave"]["cals"]
    assert result[cals["LC_HARDRPM"]] == (0xFF if hard_rpm == "@auto" else int(hard_rpm) // 32)
    assert result[cals["LC_MAXRPM"]] == 125
    assert result[cals["LC_HYST"]] == source[cals["LC_HYST"]] == 0xFF
    assert checksum.verify_checksum(bytearray(result))[0]


@pytest.mark.parametrize("variant,patch_ids,_expected", CASES)
@pytest.mark.parametrize("mode", ("off", "fuel", "ignition"))
def test_launch_fuel_hysteresis_settings_are_independent_and_preserved_in_each_mode(
        variant, patch_ids, _expected, mode):
    source = _built(variant, patch_ids)
    patch_id = next(name for name in patch_ids if name.startswith("launch_control_"))
    group = next(group for group in patch_service.editable_parameters(source)
                 if group["patch_id"] == patch_id)
    parameters = {parameter["id"]: parameter for parameter in group["parameters"]}
    for name in ("LC_FUEL_HYST_B", "LC_FUEL_HYST_A"):
        assert parameters[name]["current"] == "@stock"
        assert parameters[name]["current_display"] == "Follow stock"
        assert parameters[name]["minimum"] == "0"
        assert parameters[name]["maximum"] == "8128"
    source = patch_service.apply_parameter_changes(source, patch_id, {"LC_HYST": "96"})[0]
    changed = patch_service.apply_parameter_changes(source, patch_id, {
        "LC_SW": "off" if mode == "off" else "always",
        "LC_CUTTYPE": "ignition" if mode == "ignition" else "fuel",
        "LC_ARMSPEED": "1", "LC_MAXSPEED": "10",
        "LC_FUEL_HYST_B": "64", "LC_FUEL_HYST_A": "32",
    })[0]
    cals = patch_service.definitions()[patch_id]["cave"]["cals"]
    assert changed[cals["LC_FUEL_HYST_B"]] == 2
    assert changed[cals["LC_FUEL_HYST_A"]] == 1  # A need not be greater than B.
    assert changed[cals["LC_HYST"]] == source[cals["LC_HYST"]] == 3
    mixed = patch_service.apply_parameter_changes(
        changed, patch_id, {"LC_FUEL_HYST_B": "@stock"})[0]
    assert mixed[cals["LC_FUEL_HYST_B"]] == 0xFF
    assert mixed[cals["LC_FUEL_HYST_A"]] == 1
    assert checksum.verify_checksum(bytearray(mixed))[0]


@pytest.mark.parametrize("variant,patch_ids,_expected", CASES)
def test_launch_fuel_hysteresis_custom_bounds_do_not_encode_stock(
        variant, patch_ids, _expected):
    source = _built(variant, patch_ids)
    patch_id = next(name for name in patch_ids if name.startswith("launch_control_"))
    changed = patch_service.apply_parameter_changes(source, patch_id, {
        "LC_FUEL_HYST_B": "0", "LC_FUEL_HYST_A": "8128",
    })[0]
    cals = patch_service.definitions()[patch_id]["cave"]["cals"]
    assert changed[cals["LC_FUEL_HYST_B"]] == 0
    assert changed[cals["LC_FUEL_HYST_A"]] == 0xFE
    for name in ("LC_FUEL_HYST_B", "LC_FUEL_HYST_A"):
        for invalid in ("-1", "8129", "8160"):
            with pytest.raises(patch_service.PatchError, match=name):
                patch_service.apply_parameter_changes(changed, patch_id, {name: invalid})


@pytest.mark.parametrize("variant,patch_ids,_expected", CASES)
@pytest.mark.parametrize("mode", ("always", "pin80", "off"))
def test_launch_arm_speed_zero_rejected_and_one_round_trips(
        variant, patch_ids, _expected, mode):
    source = _built(variant, patch_ids)
    patch_id = next(name for name in patch_ids if name.startswith("launch_control_"))
    group = next(group for group in patch_service.editable_parameters(source)
                 if group["patch_id"] == patch_id)
    arm_speed = next(parameter for parameter in group["parameters"]
                     if parameter["id"] == "LC_ARMSPEED")
    assert arm_speed["minimum"] == "1"
    assert "reported speed of 0 km/h" in arm_speed["description"]
    changes = {"LC_SW": mode, "LC_CUTTYPE": "ignition", "LC_CLUTCHPOL": "active_low", "LC_ARMSPEED": "0",
               "LC_MAXSPEED": "10", "LC_MAXRPM": "4000", "LC_MINTPS": "50"}
    with pytest.raises(patch_service.PatchError, match="LC_ARMSPEED must be between 1"):
        patch_service.apply_parameter_changes(source, patch_id, changes)
    changes["LC_ARMSPEED"] = "1"
    if mode != "off":
        with pytest.raises(patch_service.PatchError, match="LC_MAXSPEED"):
            patch_service.apply_parameter_changes(
                source, patch_id, dict(changes, LC_MAXSPEED="1"))
    result, _report = patch_service.apply_parameter_changes(source, patch_id, changes)
    offset = patch_service.definitions()[patch_id]["cave"]["cals"]["LC_ARMSPEED"]
    assert result[offset] == 1
    assert checksum.verify_checksum(bytearray(result))[0]


@pytest.mark.parametrize("variant,patch_ids,_expected", CASES)
@pytest.mark.parametrize("mode", ("always", "pin80"))
def test_launch_existing_zero_arm_speed_requires_correction_or_disable(
        variant, patch_ids, _expected, mode):
    source = _built(variant, patch_ids)
    patch_id = next(name for name in patch_ids if name.startswith("launch_control_"))
    source, _report = patch_service.apply_parameter_changes(source, patch_id, {
        "LC_SW": mode, "LC_CUTTYPE": "ignition", "LC_CLUTCHPOL": "active_low", "LC_ARMSPEED": "1",
        "LC_MAXSPEED": "10", "LC_MAXRPM": "4000", "LC_MINTPS": "50",
    })
    cals = patch_service.definitions()[patch_id]["cave"]["cals"]
    source = bytearray(source)
    source[cals["LC_ARMSPEED"]] = 0  # Existing configuration from an older editor.
    source, _details = checksum.correct_checksums(source, correct_program=False)
    source = bytes(source)

    with pytest.raises(patch_service.PatchError, match="LC_ARMSPEED must be at least 1"):
        patch_service.apply_parameter_changes(source, patch_id, {"LC_HYST": "64"})
    corrected, _report = patch_service.apply_parameter_changes(
        source, patch_id, {"LC_ARMSPEED": "1"})
    assert corrected[cals["LC_ARMSPEED"]] == 1
    disabled, _report = patch_service.apply_parameter_changes(
        source, patch_id, {"LC_SW": "off"})
    assert disabled[cals["LC_SW"]] == 0xFF
    assert disabled[cals["LC_ARMSPEED"]] == 0
    edited_disabled, _report = patch_service.apply_parameter_changes(
        disabled, patch_id, {"LC_HYST": "64"})
    assert edited_disabled[cals["LC_ARMSPEED"]] == 0
    with pytest.raises(patch_service.PatchError, match="LC_ARMSPEED must be at least 1"):
        patch_service.apply_parameter_changes(edited_disabled, patch_id, {"LC_SW": mode})


def test_unknown_stale_partial_and_uninstalled_requests_are_rejected():
    source = _built("MS41.3", ["ignition_cut_v33"])
    with pytest.raises(patch_service.PatchError, match="unknown patch parameter"):
        patch_service.apply_parameter_changes(source, "ignition_cut_v33", {"OFFSET": "1"})
    with pytest.raises(patch_service.PatchError, match="string ids and values"):
        patch_service.apply_parameter_changes(source, "ignition_cut_v33", {"CUTRPM": 4000})
    with pytest.raises(patch_service.PatchError, match="source ROM changed"):
        patch_service.apply_parameter_changes(
            source, "ignition_cut_v33", {"CUTRPM": "4000"}, expected_sha256="0" * 64)
    with pytest.raises(patch_service.PatchError, match="256 KiB"):
        patch_service.editable_parameters(source[:0x6000])
    with pytest.raises(patch_service.PatchError, match="not an editable current installation"):
        patch_service.apply_parameter_changes(
            ref("MS41.3"), "ignition_cut_v33", {"CUTRPM": "4000"})


def test_parameter_edit_does_not_mutate_the_source_buffer():
    source = bytearray(_built("MS41.0", ["vanos_minrpm_v3_ms410"]))
    original = bytes(source)
    result, _report = patch_service.apply_parameter_changes(
        source, "vanos_minrpm_v3_ms410", {"VANOSRPM": "4000"})
    assert bytes(source) == original
    assert result != original


@pytest.mark.parametrize("family,parameter_id,requested,applied", [
    ("ignition_cut_v10", "CUTRPM", "4200", "4192"),
    ("ignition_cut_v10", "CUTRPM", "4208", "4224"),
    ("ignition_cut_v10", "CUTRPM", "8159", "8160"),
    ("ignition_cut_v10", "CUT_HYST", "15", "0"),
    ("ignition_cut_v10", "CUT_HYST", "16", "32"),
    ("ignition_cut_v10", "CUT_IPW", "12", "11.99898"),
    ("launch_control_v12", "LC_MINTPS", "50", "49.82"),
    ("launch_control_v12", "LC_ARMSPEED", "5.5", "6"),
    ("launch_control_v12", "LC_HARDRPM", "@auto", "@auto"),
    ("launch_control_v12", "LC_FUEL_HYST_B", "15", "0"),
    ("launch_control_v12", "LC_FUEL_HYST_A", "16", "32"),
    ("launch_control_v12", "LC_FUEL_HYST_B", "@stock", "@stock"),
    ("launch_control_v12", "LC_IGN_ANGLE", "-10", "-10.125"),
    ("launch_control_v12", "LC_IGN_ANGLE", "0", "0.000"),
    ("launch_control_v12", "LC_IGN_ANGLE", "@off", "@off"),
    ("ignition_cut_v10", "CUT_IPW", "@stock", "@stock"),
    ("ignition_cut_v10", "CUT_HYST", "@legacy_zero", "@legacy_zero"),
])
def test_schema_quantization_matches_stored_value(family, parameter_id, requested, applied):
    spec = next(spec for spec in patch_service._EDITABLE_PARAMETER_FAMILIES[family]
                if spec["id"] == parameter_id)
    assert patch_service.normalize_parameter_value(spec, requested) == applied
    raw = patch_service._encode_parameter(spec, requested)
    assert patch_service._decode_parameter(spec, raw)[0] == applied


@pytest.mark.parametrize("variant,patch_ids,_expected", CASES)
def test_launch_absolute_angle_encodings_keep_off_distinct_and_identity_intact(
        variant, patch_ids, _expected):
    source = _built(variant, patch_ids)
    patch_id = next(name for name in patch_ids if name.startswith("launch_control_"))
    spec = next(spec for spec in patch_service._EDITABLE_PARAMETER_FAMILIES["launch_control_v12"]
                if spec["id"] == "LC_IGN_ANGLE")
    address = patch_service.definitions()[patch_id]["cave"]["cals"]["LC_IGN_ANGLE"]
    assert source[address] == 63
    assert patch_service._decode_parameter(spec, 255)[0] == "@off"
    for raw in range(64):
        value, _display = patch_service._decode_parameter(spec, raw)
        assert patch_service._encode_parameter(spec, value) == raw
    for raw in range(64, 255):
        assert patch_service._decode_parameter(spec, raw)[0].startswith("@raw:")
    for value in ("-24", "0.001", "NaN", "Infinity"):
        with pytest.raises(patch_service.PatchError):
            patch_service._encode_parameter(spec, value)
    configured, _ = patch_service.apply_parameter_changes(source, patch_id, {"LC_FUEL_MODE": "absolute", "LC_IGN_ANGLE": "24"})
    assert configured[address] == 127
    restored, _ = patch_service.apply_parameter_changes(configured, patch_id, {"LC_FUEL_MODE": "off", "LC_IGN_ANGLE": "0"})
    assert restored == source
    assert configured[0x5CD5:0x5F8B] == source[0x5CD5:0x5F8B]
    assert checksum.verify_checksum(bytearray(configured))[0]


@pytest.mark.parametrize("requested", ["", "NaN", "Infinity", "-1", "8161"])
def test_quantization_keeps_invalid_numeric_inputs_rejected(requested):
    spec = patch_service._EDITABLE_PARAMETER_FAMILIES["ignition_cut_v10"][1]
    with pytest.raises(patch_service.PatchError):
        patch_service._encode_parameter(spec, requested)


def test_numeric_normalization_uses_declared_step():
    parameter = dict(patch_service._EDITABLE_PARAMETER_FAMILIES["ignition_cut_v10"][1],
                     step="16")
    assert patch_service.normalize_parameter_value(parameter, "4200") == "4208"


@pytest.mark.parametrize("variant,patch_ids,_expected", CASES)
def test_ignition_retard_controls_are_independent_and_validate_quantized_band(
        variant, patch_ids, _expected):
    source = _built(variant, patch_ids)
    original = source
    for patch_id, angle, width, limit in (
            (patch_ids[0], "CUT_IGN_ANGLE", "CUT_RETARD_RANGE", "CUTRPM"),
            (patch_ids[1], "LC_CUT_IGN_ANGLE", "LC_RETARD_RANGE", "LC_MAXRPM")):
        cals = patch_service.definitions()[patch_id]["cave"]["cals"]
        assert source[cals[width]] == 6 and source[cals[angle]] == 63
        arm = ({"CUTSW": "always"} if angle == "CUT_IGN_ANGLE" else
               {"LC_SW": "always", "LC_CUTTYPE": "ignition", "LC_ARMSPEED": "1", "LC_MAXSPEED": "10"})
        mode = angle.split("_")[0] + "_MODE"
        arm[mode] = "absolute"
        configured, _ = patch_service.apply_parameter_changes(source, patch_id, {
            **arm, limit: "4000", width: "200", angle: "-10",
        })
        assert configured[cals[width]] == 6  # 200 RPM rounds to 192.
        assert configured[cals[angle]] == 36  # -10.125 degrees BTDC.
        assert checksum.verify_checksum(bytearray(configured))[0]
        assert configured[0x5CD5:0x5F8B] == original[0x5CD5:0x5F8B]
        if "LC_IGN_ANGLE" in cals:
            assert configured[cals["LC_IGN_ANGLE"]] == source[cals["LC_IGN_ANGLE"]] == 63
        for bad_range in ("0", "15", "3984", "4000", "4032"):
            with pytest.raises(patch_service.PatchError, match=width):
                patch_service.apply_parameter_changes(source, patch_id, {
                    **arm, limit: "4000", width: bad_range, angle: "0",
                })
        with pytest.raises(patch_service.PatchError, match=width):
            patch_service.apply_parameter_changes(configured, patch_id, {limit: "192"})
        disabled, _ = patch_service.apply_parameter_changes(configured, patch_id, {
            mode: "off", width: "32",
        })
        assert disabled[cals[mode]] == 255 and disabled[cals[width]] == 1
        source = configured


@pytest.mark.parametrize("variant,patch_ids,_expected", CASES)
def test_launch_fuel_and_off_preserve_inactive_ignition_band(variant, patch_ids, _expected):
    launch = patch_ids[1]
    cals = patch_service.definitions()[launch]["cave"]["cals"]
    source, _ = patch_service.apply_parameter_changes(_built(variant, patch_ids), launch, {
        "LC_SW": "always", "LC_CUTTYPE": "ignition", "LC_ARMSPEED": "1", "LC_MAXSPEED": "10",
        "LC_MAXRPM": "4512", "LC_MODE": "absolute", "LC_RETARD_RANGE": "3200", "LC_CUT_IGN_ANGLE": "-5.25",
    })
    updated, _ = patch_service.apply_parameter_changes(source, launch, {
        "LC_CUTTYPE": "fuel", "LC_MAXRPM": "3008",
    })
    for name in ("LC_RETARD_RANGE", "LC_CUT_IGN_ANGLE"):
        assert updated[cals[name]] == source[cals[name]]
    with pytest.raises(patch_service.PatchError, match="LC_RETARD_RANGE"):
        patch_service.apply_parameter_changes(updated, launch, {"LC_CUTTYPE": "ignition"})

    malformed = bytearray(source)
    malformed[cals["LC_RETARD_RANGE"]] = 0
    malformed = checksum.correct_checksums(malformed)[0]
    disabled, _ = patch_service.apply_parameter_changes(malformed, launch, {"LC_SW": "off"})
    assert disabled[cals["LC_SW"]] == 255 and disabled[cals["LC_RETARD_RANGE"]] == 0


@pytest.mark.parametrize("variant,patch_ids,_expected", CASES)
def test_launch_fuel_needs_one_reachable_recovery_path(variant, patch_ids, _expected):
    launch = patch_ids[1]
    image = bytearray(_built(variant, patch_ids))
    native = patch_service._NATIVE_FUEL_HYSTERESIS[variant]
    for name, raw in (("LC_FUEL_HYST_A", 125), ("LC_FUEL_HYST_B", 0)):
        image[(0x10000 + native[name]) ^ 0x4000] = raw
    source = checksum.correct_checksums(image)[0]
    settings = {"LC_SW": "always", "LC_CUTTYPE": "fuel", "LC_ARMSPEED": "1",
                "LC_MAXSPEED": "10", "LC_MAXRPM": "4000"}
    for a, b in (("4000", "4000"), ("@stock", "4032")):
        with pytest.raises(patch_service.PatchError, match="one fuel hysteresis"):
            patch_service.apply_parameter_changes(source, launch, {
                **settings, "LC_FUEL_HYST_A": a, "LC_FUEL_HYST_B": b})
    for a, b in (("3968", "4000"), ("4000", "@stock")):
        updated, _ = patch_service.apply_parameter_changes(source, launch, {
            **settings, "LC_FUEL_HYST_A": a, "LC_FUEL_HYST_B": b})
        assert checksum.verify_checksum(updated)[0]


def test_fresh_patch_parameters_expose_current_numeric_values_and_named_modes():
    source = _built("MS41.3", ["ignition_cut_v33", "launch_control_v30"])
    values = {parameter["id"]: parameter for group in patch_service.editable_parameters(source)
              for parameter in group["parameters"]}
    assert all(value["current"] and value["current_display"] for value in values.values())
    assert values["CUT_HYST"]["current"] == "@legacy_zero"
    assert values["CUT_HYST"]["current_display"] == "Legacy zero hysteresis"
    assert values["CUT_FUEL_PCT"]["current"] == "0"
    assert values["LC_HARDRPM"]["current"] == "@auto"
    for name in ("LC_FUEL_HYST_B", "LC_FUEL_HYST_A"):
        assert values[name]["current"] == "@stock"
        assert values[name]["current_display"] == "Follow stock"


@pytest.mark.parametrize("variant,patch_ids,_expected", CASES)
@pytest.mark.parametrize("native_a,native_b", [(3, 7), (0, 255)])
def test_stock_hysteresis_display_uses_loaded_native_scalars_and_keeps_sentinels(
        variant, patch_ids, _expected, native_a, native_b):
    native_addresses = {
        "MS41.0": (0x01D2, 0x01D1),
        "MS41.1": (0x02DA, 0x02D9),
        "MS41.2": (0x02BA, 0x02B9),
        "MS41.3": (0x02BA, 0x02B9),
    }
    # Exact family-native MOVBZ consumers and definition xrefs resolve these
    # low tune SAs at file 14000+SA, not CPU 10000+SA.
    native_offsets = [0x14000 + address for address in native_addresses[variant]]
    source = bytearray(ref(variant))
    for offset, value in zip(native_offsets, (native_a, native_b)):
        source[offset] = value
    source = bytes(checksum.correct_checksums(source, correct_program=False)[0])
    patch_id = next(name for name in patch_ids if name.startswith("launch_control_"))

    for image in (source, patch_service.build_image(source, patch_ids)[0]):
        original = bytes(image)
        group = next(group for group in patch_service.editable_parameters(image)
                     if group["patch_id"] == patch_id)
        values = {parameter["id"]: parameter for parameter in group["parameters"]}
        for name, native in zip(("LC_FUEL_HYST_A", "LC_FUEL_HYST_B"), (native_a, native_b)):
            parameter = values[name]
            assert parameter["label"] == "Fuel hysteresis " + name[-1]
            assert parameter["current"] == "@stock"
            assert parameter["specials"] == [{
                "value": "@stock", "label": "Follow stock",
                "display_value": str(native * 32),
                "display_text": f"Stock: {native * 32} RPM",
            }]
        assert bytes(image) == original

    built = patch_service.build_image(source, patch_ids)[0]
    custom = patch_service.apply_parameter_changes(built, patch_id, {
        "LC_FUEL_HYST_A": "64", "LC_FUEL_HYST_B": "96",
    })[0]
    restored = patch_service.apply_parameter_changes(custom, patch_id, {
        "LC_FUEL_HYST_A": "@stock", "LC_FUEL_HYST_B": "@stock",
    })[0]
    assert restored == built  # Following stock stores FF, not the displayed number.
    assert [restored[offset] for offset in native_offsets] == [native_a, native_b]


@pytest.mark.parametrize("variant,patch_ids,_expected", CASES)
def test_special_display_distinguishes_dynamic_logic_from_numeric_values(
        variant, patch_ids, _expected):
    values = {parameter["id"]: parameter
              for group in patch_service.editable_parameters(_built(variant, patch_ids))
              for parameter in group["parameters"]}
    for name in ("CUT_FUEL_PCT", "LC_FUEL_PCT"):
        assert values[name]["specials"] == []
        assert values[name]["minimum"] == "-80"
        assert values[name]["maximum"] == "80"
        assert "Zero keeps native fuel" in values[name]["description"]
    for name in ("CUT_HYST", "LC_HYST"):
        assert values[name]["specials"][0]["display_value"] == "0"
        assert values[name]["specials"][0]["display_text"] == "Zero hysteresis"
    assert values["LC_HARDRPM"]["specials"] == [{
        "value": "@auto", "label": "Automatic",
        "display_text": "Soft cut + 96 RPM, capped by native hard cut",
    }]
    if "VANOSRPM" in values:
        assert values["VANOSRPM"]["specials"] == [{
            "value": "@stock", "label": "Stock behavior",
            "display_text": "Original VANOS logic",
        }]
