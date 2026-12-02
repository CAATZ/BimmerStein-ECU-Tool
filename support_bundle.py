"""Privacy-scoped support bundle."""

from __future__ import annotations

import datetime
import json
import os
from pathlib import Path
import tempfile
import zipfile


def latest_file(directory, patterns):
    paths = []
    root = Path(directory)
    for pattern in patterns:
        paths.extend(root.glob(pattern))
    files = [path for path in paths if path.is_file()]
    try:
        return str(max(files, key=lambda path: path.stat().st_mtime)) if files else ""
    except OSError:
        return ""


def ms42_ms43_journals(backups):
    backups = Path(backups)
    paths = list((backups / "ms42_ms43" / "journals").glob("*.jsonl"))
    paths.extend((backups / "bsl").glob("bsl_MS4[23]_*.jsonl"))
    return sorted(paths)


def _write_redacted_operation_journal(archive, source, member, *, diagnostic=False, family=False):
    with open(source, "r", encoding="utf-8", errors="replace") as stream:
        with archive.open(member, "w") as target:
            for line in stream:
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if isinstance(record, dict):
                    if diagnostic and record.get("event") == "owner_log":
                        continue  # Free text can contain filenames or ECU identity.
                    fields = record.get("fields", {})
                    record = {
                        key: record[key]
                        for key in (
                            "sequence", "utc", "operationId", "operation", "phase",
                            "destructiveStarted", "terminal", "transportRoute",
                            "schema", "operation_id", "event",
                        )
                        if key in record
                    }
                    if diagnostic and isinstance(fields, dict):
                        record["fields"] = {
                            key: fields[key] for key in (
                                "source", "protocol", "command", "subcommand",
                                "address", "data_length", "baud", "parity", "stopbits",
                                "request_length", "frame_length", "phase", "write_length", "echo_length",
                                "echo_complete", "echo_mismatch_offset", "response_length",
                                "declared_response_length",
                                "expected_response_length",
                                "status", "write_duration_s", "echo_duration_s",
                                "response_duration_s", "duration_s", "elapsed_s",
                                "error_type", "outcome", "dropped_events",
                                "state", "link", "length", "count", "destructive",
                                "destructive_started", "retry_allowed", "retry_supported",
                                "safe_legacy_fallback", "transport_retained", "power_cycle_required",
                                "verify_requested", "verified_bytes", "final_link",
                                "program_blocks", "program_payload_bytes",
                                "usb_packets", "usb_raw_bytes", "usb_payload_bytes",
                                "usb_status_only_packets", "usb_overrun_packets",
                                "usb_parity_error_packets", "usb_framing_error_packets",
                                "usb_break_packets", "usb_read_gap_max_us",
                            ) if key in fields
                        }
                        if family:
                            record["fields"].update({
                                key: fields[key] for key in (
                                    "route", "bytes_written", "verified", "programming_completed",
                                    "ignition_cycle_required", "attempt",
                                ) if key in fields
                            })
                            metadata = fields.get("metadata")
                            if record.get("event") == "journal_started" and isinstance(metadata, dict):
                                record["fields"]["metadata"] = {
                                    key: metadata[key] for key in (
                                        "family", "route", "verify", "write_boot", "preserve_identity",
                                        "image_length", "baud",
                                    ) if key in metadata
                                }
                    target.write(
                        (json.dumps(record, sort_keys=True) + "\n").encode("utf-8")
                    )


def create_support_bundle(
        destination, build_info, *, bin_metadata=None, live_csv="",
        native_journal="", operation_journal="", session_log="",
        native_journals=(), operation_journals=(), diagnostic_journals=(),
        family_journals=()):
    """Write a privacy-scoped support ZIP atomically and return its member names."""
    destination = os.path.abspath(destination)
    os.makedirs(os.path.dirname(destination), exist_ok=True)
    temp = tempfile.NamedTemporaryFile(
        prefix=".bimmerstein-support-", suffix=".tmp",
        dir=os.path.dirname(destination), delete=False)
    temp_path = temp.name
    temp.close()
    members = ["build-info.txt"]
    try:
        with zipfile.ZipFile(
                temp_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("build-info.txt", build_info.rstrip() + "\n")
            if bin_metadata is not None:
                archive.writestr(
                    "selected-bin.json",
                    json.dumps(bin_metadata, indent=2, sort_keys=True) + "\n")
                members.append("selected-bin.json")
            if live_csv and os.path.isfile(live_csv):
                archive.write(live_csv, "live-data.csv")
                members.append("live-data.csv")
            for prefix, sources in (
                    ("native-fast-journal", (native_journal, *native_journals)),
                    ("operation-journal", (operation_journal, *operation_journals)),
                    ("diagnostic-journal", diagnostic_journals),
                    ("ms42-ms43-journal", family_journals)):
                paths = dict.fromkeys(str(path) for path in sources if path)
                for index, source in enumerate(path for path in paths if os.path.isfile(path)):
                    member = (f"{prefix}.jsonl" if index == 0
                              else f"{prefix}s/{index:04d}.jsonl")
                    _write_redacted_operation_journal(
                        archive, source, member,
                        diagnostic=prefix != "operation-journal",
                        family=prefix == "ms42-ms43-journal",
                    )
                    members.append(member)
            if session_log and os.path.isfile(session_log):
                archive.write(session_log, "session-log.txt")
                members.append("session-log.txt")
            manifest = {
                "schema": 1,
                "created_utc": (
                    datetime.datetime.now(datetime.timezone.utc)
                    .replace(microsecond=0).isoformat().replace("+00:00", "Z")
                ),
                "contents": members + ["manifest.json"],
                "raw_rom_included": False,
                "session_log_included": "session-log.txt" in members,
                "privacy": (
                    "Raw ROMs, Bin filenames, VIN, ISN, notes, and ECU identifiers "
                    "are excluded. Session logs are included only by explicit opt-in."
                ),
            }
            archive.writestr(
                "manifest.json",
                json.dumps(manifest, indent=2, sort_keys=True) + "\n")
            members.append("manifest.json")
        os.replace(temp_path, destination)
    finally:
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass
    return members
