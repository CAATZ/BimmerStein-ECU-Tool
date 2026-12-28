"""Focused draft-preservation and file-browser checks from the Windows audit."""

from io import BytesIO
from pathlib import Path

import pytest
from PyQt5.QtCore import QPoint, QPointF, Qt
from PyQt5.QtGui import QWheelEvent
from PyQt5.QtWidgets import QApplication, QFileDialog, QMessageBox

import ms42_ms43_image as images
from external_patch_library import ExternalPatchLibrary
from library_browser import LibraryBrowser
from tests.test_ms42_ms43_desktop import window  # noqa: F401
from tests.test_ms42_ms43_image import synthetic_image
from tests.test_ms42_ms43_xdf_patches import fixture


def _populated_panel(window, tmp_path):
    data = images.correct_checksums(synthetic_image("MS42"), "MS42")[0]
    path = fixture(tmp_path, [("Sample patch", [(0x48111, data[0x48111:0x48112], b"\x08")])], fields=True)
    panel = window._external_patches
    panel.library = ExternalPatchLibrary(tmp_path / "library")
    panel.library.import_file(path)
    window._set_patch_base(data, "source.bin")
    panel.drafts = {("pending-field", "z", 0, 0): "42"}
    panel.actions = {"0x1": "install"}
    panel.reference = b"reference"
    return panel


@pytest.mark.parametrize("operation", ["select", "open"])
def test_failed_patch_catalog_load_preserves_current_image_and_draft(window, monkeypatch, tmp_path, operation):
    panel = _populated_panel(window, tmp_path)
    snapshot = (panel.image, panel.catalog, panel.history, panel.rows, dict(panel.drafts),
                dict(panel.actions), panel.reference, panel.sources.currentData())
    monkeypatch.setattr(QMessageBox, "question", lambda *_a, **_k: QMessageBox.Yes)
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *_args: warnings.append(_args))
    monkeypatch.setattr(panel.library, "catalog", lambda *_: (_ for _ in ()).throw(ValueError("Invalid patch list")))
    if operation == "select":
        panel.sources.addItem("Broken patch list", "broken")
        panel.sources.setCurrentIndex(panel.sources.findData("broken"))
        assert len(warnings) == 1
    else:
        with pytest.raises(ValueError, match="Invalid patch list"):
            panel.open_image(panel.image)
        assert not warnings
    assert (panel.image, panel.catalog, panel.history, panel.rows, panel.drafts,
            panel.actions, panel.reference, panel.sources.currentData()) == snapshot


@pytest.mark.parametrize("operation", ["record", "undo"])
@pytest.mark.parametrize("allow", [False, True])
def test_patch_rollback_replacement_respects_discard_choice(window, monkeypatch, tmp_path, operation, allow):
    panel = _populated_panel(window, tmp_path)
    original = dict(panel.drafts), dict(panel.actions), panel.reference
    confirmations, replacements, imports = [], [], []
    monkeypatch.setattr(window, "_confirm_discard_patches", lambda: confirmations.append(True) or allow, raising=False)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_a: (str(tmp_path / "receipt.json"), ""))
    monkeypatch.setattr(panel.library, "import_receipt", lambda *_a, **_k: imports.append(True))
    monkeypatch.setattr(panel.library, "previous", lambda *_: panel.image)
    monkeypatch.setattr(panel, "open_image", lambda *_: replacements.append("record"))
    monkeypatch.setattr(window, "_patch_output", lambda *_a, **_k: replacements.append("undo"))
    panel.record(False) if operation == "record" else panel.undo()
    assert confirmations == [True]
    assert replacements == ([operation] if allow else [])
    assert imports == ([True] if allow and operation == "record" else [])
    assert (panel.drafts, panel.actions, panel.reference) == original


@pytest.mark.parametrize("fail", [False, True])
def test_library_export_is_atomic_on_read_failure(window, monkeypatch, tmp_path, fail):
    source, target = tmp_path / "source.csv", tmp_path / "export.csv"
    source.write_bytes(b"complete exported log")
    target.write_bytes(b"previous export")
    browser = LibraryBrowser(window, "Logs", [tmp_path])
    monkeypatch.setattr(browser, "selected_path", lambda: source)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_a: (str(target), ""))
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *_a: warnings.append(_a))
    if fail:
        original_open = Path.open

        class FailedRead(BytesIO):
            def read(self, size=-1):
                if self.tell():
                    raise OSError("Source became unavailable")
                return super().read(size)

        monkeypatch.setattr(Path, "open", lambda path, *a, **k:
                            FailedRead(b"partial") if path == source and a == ("rb",)
                            else original_open(path, *a, **k))
    browser.export_copy()
    assert target.read_bytes() == (b"previous export" if fail else b"complete exported log")
    assert bool(warnings) is fail


def test_library_wheel_preserves_location_and_full_filter_hint(window, tmp_path):
    roots = [tmp_path / "first", tmp_path / "second"]
    for root in roots:
        root.mkdir()
    browser = LibraryBrowser(window, "Logs", roots)
    browser.show()
    QApplication.processEvents()
    before = browser.location.currentIndex()
    point = browser.location.rect().center()
    event = QWheelEvent(QPointF(point), QPointF(browser.location.mapToGlobal(point)),
                        QPoint(), QPoint(0, -120), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    QApplication.sendEvent(browser.location, event)
    assert browser.location.currentIndex() == before
    assert browser.search.accessibleName() == browser.search.toolTip() == browser.search.placeholderText()
