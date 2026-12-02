"""Read-only identity, metadata, and byte comparison for catalogued ECU images."""

from __future__ import annotations

import hashlib

from checksum import checksum_status
from ms41 import MS41ECU
import ms42_ms43_image as images
import patch_service


_MAX_DISPLAY_RANGES = 200


def analyze_image(data: bytes, stored_sha256: str = "", *, checksum_context=None) -> dict:
    """Inspect current bytes without updating the catalogue baseline."""
    data = bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    stored = str(stored_sha256 or "").strip().lower()
    if not stored:
        identity = "NOT RECORDED (legacy entry)"
    elif stored == digest:
        identity = "VERIFIED"
    else:
        identity = "REPLACED OR MODIFIED"

    common = {
        "size": len(data),
        "sha256": digest,
        "catalog_sha256": stored,
        "identity": identity,
        "checksum": checksum_status(data),
        "patch_base": None,
        "installed_patches": None,
        "program_variant": None,
        "calibration_variant": None,
        "hybrid": None,
    }
    profile = images.image_profile(data)
    if profile:
        status = images.checksum_status(data, context=checksum_context)
        info = {**common, "checksum": {**status, "prog_disabled": False, "cal_disabled": False},
                "type": "Full ROM" if len(data) == images.FULL_SIZE else "Tune",
                "program_variant": profile.name if len(data) == images.FULL_SIZE else None,
                "calibration_variant": profile.name, "hybrid": None, "analysis_error": ""}
        if len(data) == images.FULL_SIZE:
            from external_patch_library import ExternalPatchLibrary
            from ms42_ms43_xdf_patches import inspect
            library = ExternalPatchLibrary()
            try:
                chosen = library.preferred(data)
                if chosen:
                    catalog = library.catalog(chosen)
                    history = library.receipt(data)
                    rows = inspect(catalog, data, history if history and history["operations"] else None)
                    info["patch_base"] = catalog.title
                    info["installed_patches"] = [
                        {"id": row["id"], "title": row["title"], "version": catalog.version}
                        for row in rows if row["state"] in ("applied", "configured")]
                    info["xdf_matches"] = [row["title"] for row in rows if row["state"] == "matching"]
            except (ValueError, OSError) as exc:
                info["patch_catalog_error"] = str(exc)
        return info
    ms41_sizes = {MS41ECU.TUNE_SIZE, MS41ECU.FULL_ROM_SIZE}
    if len(data) not in ms41_sizes:
        later_sizes = {images.FULL_SIZE} | {p.partial_size for p in images.PROFILES.values()}
        if len(data) in later_sizes:
            error = "unrecognized MS42/MS43 hardware identifier"
        else:
            sizes = ", ".join(str(n // 1024) for n in sorted(ms41_sizes | later_sizes))
            error = f"unsupported Bin size {len(data):,} bytes (supported sizes in KiB: {sizes})"
        return {**common, "type": "Unknown", "analysis_error": error}
    if len(data) == MS41ECU.FULL_ROM_SIZE and MS41ECU.looks_cpu_order(data):
        return {
            **common,
            "type": "Full ROM (CPU order)",
            "analysis_error": (
                "CPU-order full ROM; use standard file order for detailed comparison"
            ),
        }

    if len(data) == MS41ECU.FULL_ROM_SIZE:
        resolved = MS41ECU.resolve_version(data)
        base_version = patch_service.base_version(data)
        patches = None if base_version is None else [
            {
                "id": item["id"],
                "title": item.get("title", ""),
                "version": item.get("version", ""),
            }
            for item in patch_service.available_patches(data)
            if item.get("installed")
        ]
        program = resolved["program"]
        cal = resolved["cal"]
        hybrid = resolved["hybrid"]
        image_type = "Full ROM"
    else:
        base_version = None
        patches = None
        program = None
        cal = MS41ECU.detect_variant(data)
        hybrid = None
        image_type = "Tune"

    return {
        **common,
        "type": image_type,
        "program_variant": program,
        "calibration_variant": cal,
        "hybrid": hybrid,
        "patch_base": base_version,
        "installed_patches": patches,
        "analysis_error": "",
    }


def support_metadata(entry) -> dict:
    """Return selected-Bin metadata with no filename, identity, notes, or raw bytes."""
    with open(entry.path, "rb") as stream:
        data = stream.read()
    result = analyze_image(data, getattr(entry, "sha256", ""),
                           checksum_context=_entry_context(entry, data))
    source = str(getattr(entry, "source", "") or "").strip()
    if source:
        result["catalog_source"] = source
    return result


def _entry_context(entry, data):
    read_context = getattr(entry, "read_checksum_context", None)
    return read_context(data) if read_context is not None else None


def compare_entries(first, second, *, context_provider=None) -> str:
    """Build a bounded plain-text report for two catalogue entries."""
    with open(first.path, "rb") as stream:
        first_data = stream.read()
    with open(second.path, "rb") as stream:
        second_data = stream.read()

    first_context = context_provider(first_data) if context_provider else _entry_context(first, first_data)
    second_context = context_provider(second_data) if context_provider else _entry_context(second, second_data)
    return compare_images(first_data, second_data,
                          getattr(first, "filename", "First Bin"), getattr(second, "filename", "Second Bin"),
                          getattr(first, "sha256", ""), getattr(second, "sha256", ""),
                          first_context=first_context, second_context=second_context)


def compare_images(first_data, second_data, first_name, second_name, first_sha="", second_sha="",
                   *, first_context=None, second_context=None) -> str:
    """Compare the original images, restricting byte differences to their shared scope."""
    if first_data == second_data and first_context is not None and second_context is not None and first_context != second_context:
        first_context = second_context = None
    first_info = analyze_image(first_data, first_sha, checksum_context=first_context)
    second_info = analyze_image(second_data, second_sha, checksum_context=second_context)
    lines = [
        "BIN COMPARISON (READ-ONLY)",
        "",
        f"A: {first_name}",
        f"B: {second_name}",
        "",
        "IDENTITY",
    ]
    lines.extend(_identity_lines("A", first_info))
    lines.extend(_identity_lines("B", second_info))
    lines.extend(["", "IMAGE DETAILS"])
    lines.extend(_detail_lines("A", first_info))
    lines.extend(_detail_lines("B", second_info))
    errors = [
        f"{label}: {info['analysis_error']}"
        for label, info in (("A", first_info), ("B", second_info))
        if info["analysis_error"]
    ]
    lines.extend(["", "BYTE DIFFERENCES"])
    if errors:
        lines.append("Unavailable: " + "; ".join(errors))
        return "\n".join(lines)

    left, right, base, scope = _comparison_bytes(first_data, second_data)
    if len(first_data) != len(second_data):
        lines.insert(1, "Calibration-only comparison. Boot and program regions are excluded.")
    changed, range_count, ranges = _changed_ranges(left, right, base)
    lines.extend([
        f"Scope: {scope}",
        f"Changed bytes: {changed:,} of {len(left):,}",
        f"Changed ranges: {range_count:,}",
    ])
    if not ranges:
        lines.append("  None")
    else:
        lines.extend(f"  {item}" for item in ranges)
        if range_count > len(ranges):
            lines.append(
                f"  ... {range_count - len(ranges):,} more ranges omitted from display"
            )
    return "\n".join(lines)


def _comparison_bytes(first: bytes, second: bytes):
    first_profile = images.image_profile(first)
    second_profile = images.image_profile(second)
    if first_profile or second_profile:
        if first_profile is None or first_profile != second_profile:
            raise ValueError("Both images must identify the same ECU family")
        if len(first) == len(second) == images.FULL_SIZE:
            return first, second, 0, "Full-ROM file offsets"
        base = first_profile.calibration_offset
        size = first_profile.partial_size
        left = first[base:base + size] if len(first) == images.FULL_SIZE else first
        right = second[base:base + size] if len(second) == images.FULL_SIZE else second
        return left, right, base, "Calibration file offsets"
    full = MS41ECU.FULL_ROM_SIZE
    tune = MS41ECU.TUNE_SIZE
    sizes = {len(first), len(second)}
    if not sizes <= {full, tune}:
        raise ValueError("both Bins must be recognized 24 KB tunes or 256 KB full ROMs")
    if sizes == {full}:
        return first, second, 0, "Full-ROM file offsets"
    if sizes == {full, tune} and not all(MS41ECU.detect_variant(data) for data in (first, second)):
        raise ValueError("Both images must identify as MS41 for a calibration-only comparison")
    left = MS41ECU.tune_from_full(first) if len(first) == full else first
    right = MS41ECU.tune_from_full(second) if len(second) == full else second
    note = (
        "Calibration DS2 addresses (full ROM reduced to its tune region)"
        if sizes == {full, tune}
        else "Calibration DS2 addresses"
    )
    return left, right, MS41ECU.TUNE_DS2_BASE, note


def _changed_ranges(first: bytes, second: bytes, base: int):
    changed = 0
    range_count = 0
    displayed = []
    start = None
    last = None

    def finish_range():
        nonlocal range_count
        if start is None:
            return
        range_count += 1
        if len(displayed) < _MAX_DISPLAY_RANGES:
            begin = base + start
            end = base + last
            displayed.append(
                f"0x{begin:05X}" if begin == end else f"0x{begin:05X}-0x{end:05X}"
            )

    for offset, (left, right) in enumerate(zip(first, second)):
        if left == right:
            finish_range()
            start = last = None
            continue
        changed += 1
        if start is None:
            start = offset
        last = offset
    finish_range()
    return changed, range_count, displayed


def _identity_lines(label: str, info: dict):
    baseline = info["catalog_sha256"] or "not recorded"
    return [
        f"{label} current SHA-256: {info['sha256']}",
        f"{label} catalog SHA-256: {baseline}",
        f"{label} identity status: {info['identity']}",
    ]


def _detail_lines(label: str, info: dict):
    checksum = info["checksum"]
    checksum_text = ", ".join(
        f"{name}={_result(value)}"
        for name, value in (
            ("boot", checksum["boot"]),
            ("program", checksum["program"]),
            ("cal", checksum["cal"]),
        )
    )
    if checksum["prog_disabled"]:
        checksum_text += ", program-check=disabled"
    if checksum["cal_disabled"]:
        checksum_text += ", cal-check=disabled"

    patches = info["installed_patches"]
    if patches is None:
        patch_text = (
            "unavailable in a tune"
            if info["type"] == "Tune"
            else (
                "unavailable (patch base not recognized)"
                if info["type"] == "Full ROM"
                else "unavailable for this image"
            )
        )
    elif not patches:
        patch_text = "none detected"
    else:
        patch_text = ", ".join(
            (item["title"] if "xdf_matches" in info else item["id"]) + (f" {item['version']}" if item["version"] else "")
            for item in patches
        )

    lines = [
        (
            f"{label}: {info['type']}, {info['size']:,} bytes, "
            f"program={info['program_variant'] or 'N/A'}, "
            f"calibration={info['calibration_variant'] or 'Unknown'}"
        ),
        f"{label} hybrid: {info['hybrid'] or 'none detected'}",
        f"{label} checksums: {checksum_text}",
        f"{label} installed patches: {patch_text}",
    ]
    if info["analysis_error"]:
        lines.append(f"{label} analysis: {info['analysis_error']}")
    if info.get("xdf_matches"):
        lines.append(f"{label} XDF results already present: " + ", ".join(info["xdf_matches"]))
    if info.get("patch_catalog_error"):
        lines.append(f"{label} XDF catalog: {info['patch_catalog_error']}")
    return lines


def _result(value):
    if value is None:
        return "N/A"
    return "OK" if value else "MISMATCH"
