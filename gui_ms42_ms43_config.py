"""MS42/MS43 stock configuration in the existing file/ECU editor."""

from operator_text import OperatorText
import gui_language as ui_language
from pathlib import Path

from PyQt5.QtCore import QEvent, Qt
from PyQt5.QtWidgets import (
    QAbstractItemView, QGroupBox, QHeaderView, QLabel,
    QMessageBox, QFileDialog, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

import ms42_ms43_image as images
from gui_controls import ConfigValueCombo


class MS42MS43ConfigDesktop:
    def _ms42_ms43_build_config(self, layout, introduction, footnote):
        class SettingsTable(QTableWidget):
            def resizeEvent(table, event):
                super().resizeEvent(event)
                table.resizeRowsToContents()

            def changeEvent(table, event):
                super().changeEvent(event)
                if event.type() == QEvent.LanguageChange:
                    for row in range(table.rowCount()):
                        item = table.item(row, 0)
                        if item is not None and (source := item.data(Qt.UserRole)):
                            name, note = source
                            item.setText(ui_language.tr(name))
                            item.setToolTip(ui_language.tr(note))
                    table.resizeRowsToContents()

        self._ms42_ms43_config_file_identity = None
        self._ms42_ms43_config_combos = {}
        self._ms42_ms43_config_key = None
        self._ms42_ms43_config_notes = (introduction, footnote)
        self._ms41_config_tooltips = {button: button.toolTip() for button in (
            self.btn_config_read_ecu, self.btn_config_copy_ecu, self.btn_config_write_ecu)}
        self._ms42_ms43_config_group = ui_language.caption(QGroupBox("ECU settings"), "title")
        body = QVBoxLayout(self._ms42_ms43_config_group)
        body.setContentsMargins(12, 14, 12, 12)
        body.setSpacing(8)
        self._ms42_ms43_config_mode = QLabel()
        self._ms42_ms43_config_mode.setWordWrap(True)
        body.addWidget(self._ms42_ms43_config_mode)
        self._ms42_ms43_config_table = SettingsTable(0, 2)
        table = self._ms42_ms43_config_table
        ui_language.headers(table, ["Setting", "Value"])
        table.verticalHeader().hide()
        table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setAlternatingRowColors(True)
        body.addWidget(table)
        self._ms42_ms43_config_detected = ui_language.caption(QLabel("Read from ECU to show reported configuration."))
        self._ms42_ms43_config_detected.setWordWrap(True)
        body.addWidget(self._ms42_ms43_config_detected)
        layout.addWidget(self._ms42_ms43_config_group)
        self._ms42_ms43_config_group.hide()

    def _ms42_ms43_config_context(self):
        if self._config_data is not None:
            return self._ms42_ms43_config_file_identity
        if self._is_ms42_ms43():
            return {"family": self._ds2.family, "software_id": self._ecu_cal_id}
        return None

    def _ms42_ms43_update_config(self):
        if not hasattr(self, "_ms42_ms43_config_group"):
            return False
        from ms42_ms43_config import FULL_IMAGE_REQUIRED
        from ms42_ms43_config_patches import PatchSetting, features_for

        context = self._ms42_ms43_config_context()
        active = context is not None
        live_layout = self._config_live_actions.layout()
        live_layout.setDirection(live_layout.TopToBottom)
        self.chk_config_backup.setVisible(active and self._config_data is None)
        self._ms42_ms43_config_group.setVisible(active)
        layout = self._ms42_ms43_config_group.parentWidget().layout()
        layout.setStretch(layout.indexOf(self._ms42_ms43_config_group), int(active))
        layout.setStretch(layout.count() - 1, int(not active))
        for widget in (*self._config_section_groups.values(), *self._ms42_ms43_config_notes):
            widget.setVisible(not active)
        if not active:
            self.chk_config_fix.show()
            for button, tooltip in self._ms41_config_tooltips.items():
                button.setToolTip(tooltip)
            return False
        family, software = context["family"], context["software_id"]
        key = (family, software, self._config_path,
               None if self._config_data is not None else id(self._ds2))
        features = features_for(family, software)
        if key != self._ms42_ms43_config_key:
            self._ms42_ms43_config_key = key
            self._ms42_ms43_config_combos = {}
            self._ms42_ms43_config_original_values = {}
            table = self._ms42_ms43_config_table
            table.setRowCount(len(features))
            for row, feature in enumerate(features):
                item = QTableWidgetItem(ui_language.tr(feature.name))
                item.setToolTip(ui_language.tr(feature.note))
                item.setData(Qt.UserRole, (feature.name, feature.note))
                table.setItem(row, 0, item)
                combo = ConfigValueCombo()
                if feature.full_file_only and (
                        (self._config_data is None and not isinstance(feature, PatchSetting)) or
                        (self._config_data is not None and len(self._config_data) != images.FULL_SIZE)):
                    combo.addItem(FULL_IMAGE_REQUIRED)
                else:
                    combo.addItem("Read current value…")
                    combo.addItems([label for label, _value in feature.options])
                ui_language.bind(combo, "toolTip", feature.note)
                combo.setEnabled(False)
                table.setCellWidget(row, 1, combo)
                self._ms42_ms43_config_combos[feature.name] = combo
                combo.currentTextChanged.connect(self._update_config_buttons)
            table.resizeRowsToContents()
            row_height = max(table.fontMetrics().lineSpacing() + 14, 28)
            table.setMinimumHeight(table.horizontalHeader().height() + row_height * min(len(features), 4) + 4)
            self._ms42_ms43_config_detected.setText(
                "Read from ECU to show reported configuration." if features else
                f"Stock settings are not mapped for {family} software {software}.")
            self._ms42_ms43_config_detected.setVisible(self._config_data is None or not features)
        idle = not self._task_busy and not self._actuator_cleanup_pending
        loaded = self._config_data is not None
        self.chk_config_fix.setVisible(loaded)
        mode = "File mode — close file for ECU operations" if loaded else "ECU settings"
        self._ms42_ms43_config_group.setTitle(f"{family} {software}")
        ui_language.bind(self._ms42_ms43_config_mode, "text", mode)
        connected = self._is_ms42_ms43() and not self._ms42_ms43_link_unavailable()
        same_family = connected and self._ds2.family == family
        self.btn_config_load.setEnabled(idle)
        self.btn_config_close.setEnabled(idle and loaded)
        self.btn_config_save.setEnabled(idle and loaded and bool(features))
        self.btn_config_flash.setEnabled(self.btn_config_save.isEnabled())
        self.btn_config_copy_ecu.setEnabled(idle and loaded and same_family and bool(features))
        self.btn_config_read_ecu.setEnabled(idle and not loaded and connected and bool(features))
        self.btn_config_get_file.setEnabled(idle and not loaded and connected and bool(features))
        self.btn_config_write_ecu.setEnabled(
            idle and not loaded and connected and bool(self._ms42_ms43_config_changes()))
        self.chk_config_keep.setEnabled(self.btn_config_write_ecu.isEnabled())
        self.chk_config_backup.setEnabled(idle)
        for button in (self.btn_config_read_ecu, self.btn_config_copy_ecu):
            ui_language.bind(button, "toolTip", "Read calibration settings, supported program options and ECU-reported configuration.")
        if loaded:
            ui_language.bind(self.btn_config_read_ecu, "toolTip", "Close the loaded file to read directly from the ECU. "
                "To copy ECU settings into this file, use Copy flags from ECU.")
        ui_language.bind(self.btn_config_write_ecu, "toolTip",
            "Apply settings with the Flash tab's checksum and verification options. "
            "Program options require program and calibration writing.")
        return True

    def _ms42_ms43_config_values(self, values, *, remember=True):
        from ms42_ms43_config import FULL_IMAGE_REQUIRED
        from ms42_ms43_config_patches import PatchSetting, features_for

        context = self._ms42_ms43_config_context()
        if context is None:
            return
        features = {feature.name: feature for feature in features_for(context["family"], context["software_id"])}
        skipped = []
        for name, value in values.items():
            combo = self._ms42_ms43_config_combos.get(name)
            if combo is None:
                if not remember:
                    skipped.append(f"{name}: unavailable on {context['software_id']}")
                continue
            feature = features[name]
            if value == FULL_IMAGE_REQUIRED or (feature.full_file_only and (
                    (self._config_data is None and not isinstance(feature, PatchSetting)) or
                    (self._config_data is not None and len(self._config_data) != images.FULL_SIZE))):
                if not remember:
                    skipped.append(f"{name}: full ROM required")
                continue
            if not remember and (value not in dict(feature.options) or
                    self._ms42_ms43_config_original_values.get(name) == "Custom / unsupported bytes"):
                skipped.append(f"{name}: {value} cannot be applied to the target")
                continue
            if combo.findData(value) < 0:
                combo.addItem(value)
            combo.select_source(value)
            combo.setEnabled(not (isinstance(feature, PatchSetting) and value == "Custom / unsupported bytes"))
            if remember:
                self._ms42_ms43_config_original_values[name] = value
        self._update_config_buttons()
        if skipped:
            for line in skipped:
                self._log(OperatorText('  Not copied: {0}', line), "warn")
            QMessageBox.warning(self, ui_language.tr("Configuration Copy"), ui_language.tr(self._config_transfer_details(skipped).strip()))

    def _ms42_ms43_config_changes(self):
        return {name: combo.currentData() for name, combo in self._ms42_ms43_config_combos.items()
                if combo.isEnabled() and combo.currentData() != "Read current value…"
                and combo.currentData() != self._ms42_ms43_config_original_values.get(name)}

    def _ms42_ms43_config_load(self, path, data):
        from ms42_ms43_config_patches import read_config

        identity = images.image_identity(data)
        values = read_config(data, identity["family"], identity["software_id"])
        if not self._confirm_discard_config():
            return False
        self._config_source_loaded(path)
        self._config_data, self._config_path = bytes(data), str(path)
        self._ms42_ms43_config_file_identity = identity
        self._ms42_ms43_config_key = None
        self._reset_live_config_state()
        self._update_config_buttons()
        self._ms42_ms43_config_values(values)
        self._saved_config_selection = self._config_selection()
        self.lbl_config_file.setText(f"{Path(path).name} ({identity['family']} {identity['software_id']})")
        self._log(OperatorText('Configuration loaded: {0}', Path(path).name), "ok")
        return True

    def _ms42_ms43_config_read(self, copy=False):
        from ms42_ms43_config_patches import read_live_config
        from ms42_ms43_diagnostics import read_learned_config

        def task(log_fn, progress_fn):
            values = read_live_config(self._ds2, self._ecu_cal_id)
            try:
                learned = read_learned_config(self._ds2)
            except Exception as error:
                log_fn(OperatorText('Reported configuration unavailable: {0}', error), "warn")
                learned = {}
            return values, learned

        def done(result):
            values, learned = result
            self._ms42_ms43_config_values(values, remember=not copy)
            self._ms42_ms43_config_detected.setText(
                "Reported configuration: " + "; ".join(
                    f"{key}: {'Yes' if value is True else 'No' if value is False else value}"
                    for key, value in learned.items())
                if learned else "Reported configuration unavailable.")
            self._ms42_ms43_config_detected.setVisible(not copy or bool(learned))
            self._log("Configuration copied from ECU." if copy else "Configuration read.", "ok")

        self._run_task(task, on_success=done)

    def _ms42_ms43_config_get_file(self):
        from ms42_ms43_config_patches import read_config

        path, _ = QFileDialog.getOpenFileName(self, ui_language.tr("Get settings from image"), "", ui_language.file_filters("Binary Files (*.bin)"))
        if not path:
            return
        try:
            data = Path(path).read_bytes()
            identity = images.image_identity(data)
            if identity["family"] != self._ds2.family:
                raise ValueError("The configuration image belongs to another ECU family.")
            self._ms42_ms43_config_values(
                read_config(data, identity["family"], identity["software_id"]), remember=False)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, ui_language.tr("Configuration Unavailable"), ui_language.operator_message(error))

    def _ms42_ms43_config_file_image(self):
        from ms42_ms43_config_patches import apply_config

        identity = self._ms42_ms43_config_file_identity
        data = apply_config(self._config_data, self._ms42_ms43_config_changes(),
                            identity["family"], identity["software_id"])
        fix = self.chk_config_fix.isChecked()
        context = None
        if identity["family"] == "MS43" and identity["partial"] and (fix or self._config_file_in_bins):
            context = self._backup_mgr.checksum_context(self._config_data)
            if fix and context is None:
                full_path, _ = QFileDialog.getOpenFileName(
                    self, ui_language.tr("Matching MS43 full image for checksum context"), "", ui_language.file_filters("Binary Files (*.bin)"))
                if not full_path:
                    return None, None
                context = Path(full_path).read_bytes()
                full_identity = images.image_identity(context, "MS43")
                if full_identity["partial"] or full_identity["software_id"] != identity["software_id"]:
                    raise ValueError("Checksum context must be a matching MS43 full image.")
        if fix:
            data, _details = images.correct_checksums(data, identity["family"], context=context)
        return bytes(data), context

    def _ms42_ms43_config_write(self):
        from ms42_ms43 import ConfigBackupCandidate
        from ms42_ms43_config_patches import apply_config, features_for, read_config, requires_full_write

        changes = self._ms42_ms43_config_changes()
        if not changes:
            return
        ecu, software = self._ds2, self._ecu_cal_id
        family = ecu.family
        read_full = requires_full_write(changes, self._ms42_ms43_config_original_values, family, software)
        force_slow = self.chk_force_slow_ds2.isChecked()
        keep_copy = self.chk_config_keep.isChecked()
        correct_checksum = self.chk_correct_cksum.isChecked()
        if not self._confirm_family_ram_read(force_slow):
            return

        def task(log_fn, progress_fn):
            with ecu.read_transfer(force_slow=force_slow, log_fn=log_fn, use_agent=True) as reader:
                read = reader.read_full if read_full else reader.read_tune
                current = bytes(read(progress_cb=progress_fn, log_fn=log_fn))
                expected_size = images.FULL_SIZE if read_full else images.PROFILES[family].partial_size
                if len(current) != expected_size:
                    raise ValueError(f"Configuration read returned {len(current):,} bytes, expected {expected_size:,}")
                capture = ConfigBackupCandidate.from_read(ecu, reader, current)
            target = apply_config(current, changes, family, software)
            if target == current:
                return None
            before = read_config(current, family, software)
            after = read_config(target, family, software)
            review = [(feature.name, before[feature.name], after[feature.name], feature.full_file_only)
                      for feature in features_for(family, software)
                      if before[feature.name] != after[feature.name]]
            original = current
            # A requested program option may already match the freshly read ECU.
            if read_full and not requires_full_write(changes, before, family, software):
                original = images.extract_calibration(current)
                target = images.extract_calibration(target)
            context = None
            if correct_checksum:
                if len(target) != images.FULL_SIZE and family == "MS43":
                    context = (bytes(images._monitor_context(original, current)) if read_full else
                               images.ms43_tune_read_context(original, software, ecu.read_memory))
                target, _ = images.correct_checksums(target, family, context=context)
            return target, original, context, review, capture

        def done(result):
            if self._ds2 is not ecu or self._ecu_cal_id != software:
                self._log("Configuration write cancelled because the ECU connection changed.", "warn")
                return
            if result is None:
                self._ms42_ms43_config_values(changes)
                self._log("Selected settings already match the ECU.")
                return
            target, original, context, review, capture = result
            if not capture.is_current(ecu):
                self._log("Configuration write cancelled because the ECU session changed. Read the settings again.", "warn")
                return
            if keep_copy and not self._keep_config_image(
                    target, family, original, checksum_context=context,
                    diagnostic=len(target) == images.FULL_SIZE and capture.source == "diagnostic-ds2"):
                return
            mode = "full" if len(target) == images.FULL_SIZE else "tune"
            self._ms42_ms43_write(target, "ECU configuration", mode,
                                  live_config_checksum=correct_checksum, checksum_context=context,
                                  config_changes=review, config_keep_copy=keep_copy, config_backup=capture)

        self._run_task(task, on_success=done)
