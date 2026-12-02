# BimmerStein ECU Tool — Beta 21

Version 0.1.0b21

## Changes since Beta 20

- **Language selection.** In Settings, choose **English**, **Spanish**, or **French**. The selection covers menus, workflows, dialogs, built-in fault descriptions and the bundled manuals. A change requested during an operation takes effect once the application is idle.
- **BIN and XDF editing.** The editor respects the decimal precision declared in the XDF and accepts a French decimal comma. Imported names, descriptions, identifiers and formulas retain their original values. Equivalent edits in the three languages produce identical BIN files. The MS41 RPM preview now updates when using the spinner arrows.
- **Bins and diagnostics.** Folder and file actions keep their meaning when the interface language changes. Saved notes and filenames retain their original spelling. Diagnostic charts, live-data controls and recovery prompts follow the selected language. If a completed read cannot be archived in Bins, the app offers another save location.
- **MS42/MS43 ECU Config.** On supported revisions, the app can read configuration from the connected ECU, review requested changes against a fresh read and select the required write scope. MS43 also retries the first resident identification request once after a validated B4 response. This retry applies only to initial identification.
- **Reconnect after programming.** After a successful MS42/MS43 write, you can disconnect and connect to the same ECU or a different one without an ignition-cycle confirmation.
- **MS41 full-write verification.** With verification enabled after a full write over the standard 9,600-baud connection, the app now checks the entire 64 KiB calibration sector, including the last 40 KiB that earlier versions skipped.
- **ECU Config.** File actions and guidance keep the selected language when you open a BIN. Long filenames and transmission settings fit at the default window width, and French distinguishes manual-only and automatic-only transmission settings.
- **MS41 limiters.** Ignition Cut V23 fixes the crankshaft position sensor fault (BMW DTC 83) that could occur when the limiter engaged. It also preserves the battery-voltage averaging count when the ADC restarts. Launch Control V20 uses the matching ignition-cut revision on a clean image. Existing installations must match a supported revision before upgrading.

## Before using it

**Coding and guided transmission conversion are HIGHLY EXPERIMENTAL. We do not recommend either feature because testing is incomplete.** If you use either one, save the original coding and a full backup. Have spare modules or a way to recover the modules you plan to code.

**Ignition Cut and Launch Control are HIGHLY EXPERIMENTAL.** Vehicle validation is incomplete. Do not rely on these features for engine protection or use ignition cut with catalytic converters fitted. Unburned fuel can damage the exhaust. Check the validation status shown for the exact patch and firmware.

Use stable power during ECU operations. Follow the recovery instructions shown by the app if a write is interrupted.

## Windows downloads

Installers and complete portable ZIPs are available for Windows 10/11 and Windows 7 SP1, each in x64 and x86. Choose the package for your operating system and architecture. Extract the entire portable ZIP before starting the application. Verify the file against `SHA256SUMS.txt`. Testing on Windows 7 SP1 itself remains pending.

The packages include the user manuals and place `BimmerStein MS41 Patch Definitions.xml` beside the executable. Compatible community XDF lists are supplied separately.

**OFF-ROAD, COMPETITION, RESEARCH, AND BENCH USE ONLY.**

Copyright (C) 2026 CAATZ. GNU GPL version 3 (GPL-3.0-only).
