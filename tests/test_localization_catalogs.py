"""Focused coverage and data-integrity checks for the shipped language catalogs."""
import json
import re
from collections import Counter
from pathlib import Path

import pytest

from dtc import DS2_DTC_DB
from vehicle_coding_profiles import _CATALOG

ROOT = Path(__file__).resolve().parents[1]
TAGS = ("es-MX", "fr-FR")
FIELDS = re.compile(r"\{\d+\}|WRITE (?:EEPROM|BOOT|VIN)|0x[0-9a-fA-F]+")
MARKUP = re.compile(r"</?[a-zA-Z][^<>]*>")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("tag", TAGS)
def test_dynamic_fields_codes_and_technical_descriptions(tag):
    catalog = load(ROOT / "assets/i18n" / f"{tag}.json")
    for source, localized in catalog.items():
        assert localized.strip(), source
        assert Counter(FIELDS.findall(source)) == Counter(FIELDS.findall(localized)), source
        assert Counter(MARKUP.findall(source)) == Counter(MARKUP.findall(localized)), source
        assert "⟨" not in localized and "�" not in localized, source
    records = load(ROOT / "data/ms42_ms43/diagnostics.json")
    descriptions = {name for name, _ in DS2_DTC_DB.values()}
    descriptions.update(row["text_en"] for family in ("MS42", "MS43")
                        for row in records[family]["faults"].values() if row.get("text_en"))
    descriptions.update(setting["description"] for profile in _CATALOG["profiles"]
                        for setting in profile["settings"])
    assert not descriptions.difference(catalog)
