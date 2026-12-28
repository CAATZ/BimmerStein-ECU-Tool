# Changelog

All notable changes to this project are documented in this file.

Release numbers use a `major.minor.patch` base and the compact `bN` beta suffix
shared by BimmerStein applications.

## [0.1.0b23]

- **MS41 diagnostics.** Select **Stored** or **Shadow** to see each fault memory. Shadow includes faults below the logging threshold. The same code can appear in both. Clearing engine faults clears both memories and reads them back.
- **MS41 adaptations.** The app refreshes readings after a reset and warns if fuel trims remain nonzero after a fuel or full reset. An unavailable reading no longer leaves an old value on screen.
- **MS41.2 and MS41.3 Soft-BSL.** The persistent 0x2A entry (Door Magic V4) saves and verifies pending fuel-trim and fault clears before a normal Soft-BSL restart. Other adaptation groups still need a full shutdown. Bench and vehicle validation are pending.
- **MS41 recovery.** Use **Flash → End recovery** only to abandon a live retry. This releases the adapter and keeps saved backups and logs. The write can still be incomplete.
- **Dual-bank recovery.** On a switched 29F400, **Write TOP backup bank** now checks the selected bank, verifies the write and checks the return to BOTTOM. Start from the intact BOTTOM bank to write TOP, or from Golden TOP to recover BOTTOM. Move the switch only when prompted.
- **MS42/MS43.** The app identifies known diagnostic reads with missing boot bytes. Use a raw RAM or hardware BSL read for boot replacement. You can still use a diagnostic read for program and calibration writes.
- **Windows interface.** Patch settings retain pending edits more reliably. Diagnostics, Live Data and recovery controls adapt to narrower windows. If an MS41 checksum fails, the app warns you and preserves the original read.
- **MS41 Ignition Cut V33 and Launch Control V30.** The four supported MS41 variants gain progressive spark cut, separate timing and fuel controls, and optional coolant limits. The editor preserves supported settings, checks imported curves and previews changes to fuel correction. Both patches remain HIGHLY EXPERIMENTAL.
- **Live Data.** Supported limiter channels report cut requests and coolant protection. Historical patch revisions remain identifiable for migration and removal.

## [0.1.0b22]

- **MS41.1 program writes.** Earlier versions could skip part of Ignition Cut V23 or Launch Control on firmware 1437806, even when the checksum passed. Beta 22 writes the extended program area. If you used an earlier version to flash either patch, review your BIN and repeat the full write with verification enabled.
- **MS41.1 Launch Control V21.** Save your settings, remove the older Launch Control patch, install V21 and check your settings before writing. V20 remains available for detection and removal on MS41.1. MS41.0, MS41.2 and MS41.3 continue to use V20. Ignition Cut remains V23.
- **MS41 write verification.** Optional readback now checks both complete program regions, including bytes that should remain erased. The app stops before erasing if the selected write cannot reproduce the image.
- **Consecutive high-speed reads.** Starting a read soon after switching on the ignition could make the next read time out. The app now waits for the ECU to be ready before switching speed. If it is already ready, the read starts immediately.
- **Windows updates.** Install Beta 22 manually. For future releases, open **Settings → Software updates**. Daily checks and automatic downloads are optional. The app verifies the signed update list and checks the download. You decide when to install. Portable users receive a ZIP to extract into a new folder.

## [0.1.0b21]

- Added Settings language selection for English, Spanish and French, including localized fault descriptions and user manuals.
- Improved XDF precision and regional numeric entry, native RPM previews, library actions and recovery messages.
- Updated MS42/MS43 live ECU Config and the MS43 initial resident identification retry.
- After a successful MS42/MS43 flash, you can disconnect and connect to any supported ECU without confirming an ignition cycle in the app.
- Fixed optional readback verification after an MS41 full write at 9,600 baud. It now compares all 212,992 bytes covered by the write, including the last 40 KiB of the calibration sector.
- Kept ECU Config actions and help in the selected language when opening a BIN. Long filenames and transmission settings fit the default window width. Corrected the French manual-only transmission label.
- MS41 Ignition Cut V23 fixes the crankshaft position sensor fault (BMW DTC 83) that could occur when the limiter engaged. It also preserves battery-voltage averaging across ADC restarts. Launch Control remains V20.

## [0.1.0b20]

### Patches and edited files

- Import separately distributed community XDFs. Compatible lists contain 22 patch entries in MS42 v1.7.1, 27 in MS43 430069 v2.9.2 and 28 in its Extended Load edition. The native patch layout supports settings, prerequisites, compatible presets and tables, selective removal and whole-build undo. Recognized features remain associated across compatible list updates. Older rollback records continue to use their original XDF.
- Configure settings before installing their patch. Edit compatible CAN initialization and message-ID tables. BIN comparisons can show installed patches from an imported list.
- Name patched and configured BINs in their own folders. Open the saved result directly in Bins, export immediately, or review a temporary image for flashing. XDF records are kept for exported or submitted temporary images.
- Ignition Cut and Launch Control V20 improve cut timing and recovery on supported MS41.0/.1/.2/.3 firmware. Launch releases on a diagnosed speed fault. Compatible V18/V19 settings carry over. Very closely spaced crank events during coil activity remain a timing limitation in software tests. Physical timing and on-car behavior still need testing.
- MS41.3 AlphaN MAF-failsafe V4 uses measured airflow to detect MAF recovery and corrects the RPM lookup during a simultaneous throttle-sensor fault. Exact V1 through V3 installations can upgrade. MS41.3 Soft-BSL installation detects an incomplete AlphaN installation that still has an active hook.
- The VANOS minimum RPM patch now follows the stock solenoid command with **Original VANOS logic** through the 8,160 RPM bin on MS41.0 1429861 (V3) and MS41.1 1437806 (V2). Upgrades preserve the numeric setting and support removal.

### Recovery, coding and files

- MS42/MS43 gain a separate hardware BSL recovery workflow for full flash and tune reads and writes. It backs up the original, preserves existing identity by default and checks the write by readback. Physical ECU recovery awaits qualification.
- With backup enabled, MS42/MS43 boot writes through the normal RAM agent save the raw original before erase and stop if saving fails. Unsaved storage edits survive a cancelled or unsuccessful save. MS41 offline checksum correction refuses to report success when the calibration checksum cannot be verified.
- Corrected E38/E39 cluster coding flags and checksums, and E46 automatic/manual climate-module identification. Supported clusters verify requested settings by readback and offer original-coding recovery after an interrupted write.
- Guided transmission conversion protects independent coding changes during rollback. MS41 rechecks the automatic/manual selector when starting or finishing a conversion. Restoring original coding can be verified with either physical transmission-controller layout.
- Bins keeps older MS42/MS43 entries visible and preserves changes across two open library instances. Completed ECU reads can be saved separately if archiving fails. The library shows filename endings and searches the full name.

### Live Data, diagnostics and display

- Unavailable selected channels show a reason and are checked again on the next capture. MS41.3 patch channels are recognized even when the ECU reports the stock software number. Live Data can identify AlphaN failsafe V3 or V4 and show extended model-load channels on supported configurations. An unreadable wideband selector leaves its voltage unavailable.
- Failed readings leave gaps. Graphs and instruments keep channel colors after filtering. Long CSVs page through every original sample. Playback uses the captured units, including the MS42/MS43 fan request, and leaves ambiguous units blank in older logs.
- ROM Analyzer recognizes matching MS43 43X001 XDF definitions. Smaller windows keep review actions accessible, and scrolling patch or polling controls no longer changes a setting by accident.
- Support bundles include more information about transfer timing and failures. Exported diagnostic and native-fast journals omit raw message payloads.

Coding and guided transmission conversion remain highly experimental and are not recommended until further vehicle testing.

## [0.1.0b19]

### Added

- MS42/MS43 full and calibration reads/writes with temporary high-speed RAM
  agents, stock DS2 fallback and retained-session recovery.
- Supported MS42/MS43 ECU configuration, VIN/history editing, optional
  virginizing, identity-preserving boot writes and storage backup/editing.
- Firmware-specific live data, adaptations and passive roughness monitoring.
- English fault descriptions and supported engine, transmission and ABS
  freeze-frame details.
- Separate Faults, Actuator Tests and Roughness views, customizable Live Data
  instruments and CSV review.

### Improved

- Explicit typed approval before MS42/MS43 boot writes.
- Fault clear acceptance is reported separately from refresh failures; only
  reads are retried and stale results are removed.
- Faster transfer setup and RAM-agent finalization, live baud reporting, and
  the shared 125,000-baud compatibility option.
- EEPROM read alignment, identity display and programming-history decoding.
- Storage values with established units, exact-revision editing and
  calibration-dependent fields.
- Layout scaling, adjustable panels and configuration controls protected
  against accidental mouse-wheel edits.
- Ignition Cut and Launch Control V18, preserving compatible settings during
  upgrade and correcting timing and injection-recovery behavior.
- Existing MS41 flashing, Soft-BSL, hardware recovery and patch migration.

### Use limits

- Coding and transmission conversion remain HIGHLY EXPERIMENTAL and are not
  recommended until further testing.
- Ignition Cut and Launch Control remain HIGHLY EXPERIMENTAL and require
  vehicle testing. Other patches keep their individual tested/untested status.
- Windows packages use Nuitka for x64/x86 and separate Windows 7 profiles.
- See RELEASE_NOTES.md for the short overview and the user manual for
  operation-specific limits.

## [0.1.0b18] - 2026-10-01

### Fixed

- Restored boot-owned CalGuard recovery and calibration compatibility checks,
  with a shared 40 ms startup wait that is restored when CalGuard is removed.
- Corrected Launch Control arming, speed and throttle release conditions,
  independent cut thresholds, and configurable fuel hysteresis A/B.
- Avoided reading the full CalGuard patch before normal Soft-BSL entry while
  retaining exact installed-patch checks for direct recovery.
- Aligned ECU Info actions and corrected their hover descriptions.

### Changed

- Includes Launch Control V11, Ignition Cut V11 on MS41.3 and V10 on MS41.0/.1/.2,
  CalGuard V6, Soft-BSL V12 and AMD flash driver V4.
- Added numeric patch controls, explicit stock and automatic modes, loaded stock
  hysteresis values, compact descriptions and aligned patch-table headers.
- Preserved historical patch detection, migration, removal and boot-write checks.

## [0.1.0b17] - 2026-09-21

### Fixed

- Improved interrupted-write recovery and return to slow communication.
- Preserved the selected boot and identity options throughout full-write recovery.
- Rejected unsupported TOP-bank DS2 full writes earlier, with a clear explanation.
- Prevented stalled serial adapters from freezing connection attempts and app closure.
- Removed obsolete operation-record blocking of a deliberately started new write.
- Fixed brief blank windows during startup and updated the AMD flash driver.

### Changed

- Verification now reports continuous progress across the entire write.
- Windows releases use one compiled edition, with x64 and x86 installers and
  portable packages. New installations use a simple application name for the
  folder and shortcuts; updates retain their existing location.

## [0.1.0b16] - Release candidate

### Fixed

- MS41.3 Ignition Cut V11 replaces the defective V10 splice in SS1v2's scheduled
  wideband routine. The splice overwrote native instruction operands and wrote
  RPM into Port 3, disabling K-line transmit even with cut off. Fresh installs
  and V10 upgrades restore the original instructions and preserve calibrations.
  MS41.3 Launch V7 now requires V11; MS41.0/.1/.2 retain V10.
- Ignition Cut V10 for MS41.0/.1/.2 and V11 for MS41.3 correct the V8/V9
  return-stack defect. They restore the native software-stack saves that V8/V9
  incorrectly replaced with hardware pushes, corrupting the later return even
  with cut disabled.
- Cut guards now cover paired fuel-trim updates, learning/mixture qualifiers,
  accepted oxygen samples and incomplete catalyst observation windows. Recovery
  uses fresh bank samples and the late-family native misfire recovery counters.
  Genuine electrical faults, fallback resets and prior fault evidence remain.
- Corrected DTC100 reason 0x1000's description to include its separate ASC1
  command 0x103 timeout producer. DTC100 remains enabled.
- Patch dependencies are validated against the finished image after upgrades.
- Soft-BSL V11 preserves the supported MS41.2 identity-history storage; CalGuard
  V5 preserves the native startup branch and the recovery path after ordinary
  program replacement. Both revisions still require bench validation.

### Changed

- Expanded exact-byte admission through native callers and final returns,
  including SP/R0, both banks, delayed misfire counting and cut-to-release cases.
  Retained defective predecessor bytes as negative regression fixtures.
- Updated patch controls, definitions and the read-only cut diagnostic capture
  for MS41.3 V11 and MS41.0/.1/.2 V10. The capture distinguishes V9, defective
  V10, and V11, and reports recovery state only for a matching hook profile.
  The current revisions require on-car validation.

## [0.1.0b14] - 2026-08-23

### Added

- Added a PC EEPROM workspace for reading, reviewing, writing, seeding, and
  restoring complete images with guarded backups and verification.
- Expanded diagnostics and self-contained vehicle coding for reviewed E36,
  E38, E39, and E46 modules, with everyday settings shown in plain language.
- Added guided manual and automatic transmission conversion for reviewed
  MS41-, MS42-, and MS43-family vehicles, including backup and recovery steps.
- Expanded ECU Info and added a clear battery-voltage warning before writes.

### Fixed

- Fixed **Restore Pre-Seed State** after disconnecting and reconnecting the
  programmer, or after restarting the app. Restore uses only the exact saved
  original; missing or conflicting backups remain blocked.
- Made the Bins catalogue safer when older entries are upgraded or a stored
  file no longer matches its record.
- Tightened tune, full-image, and conversion compatibility checks so a
  different or malformed image cannot be presented as compatible.
- Improved cleanup and recovery after interrupted reads, writes, coding, and
  conversion operations.

### Changed

- Refreshed the experimental firmware options and made their test status clear
  in the app and release notes.
- Refreshed the Windows x64 manual and release packaging for Beta 14.

## [0.1.0b13] - 2026-07-27

### Added

- Added Ignition Cut V9 and Launch Control V7 for MS41.0, MS41.1, MS41.2,
  and MS41.3, with independent standalone and launch requests, separate RPM
  hysteresis and fixed injector-pulse-width settings, and matching bundled
  patch definitions.
- Added exact-image exact-byte execution admission to release preparation for the
  supported patch suite and Intel/AMD flash drivers; missing private reference
  inputs now fail the release gate instead of skipping it.
- Restored AlphaN MAF-failsafe V2 with the historical A14-XOR transfer error
  corrected. It remains **UNTESTED** for physical/on-car behavior.
- Added read-only comparison of two Bins with SHA-256 catalog identity,
  variant/checksum and installed-patch summaries, and changed-byte ranges.
- Added packaged build identity/About information and privacy-scoped support
  ZIP export without raw ROMs; session logs require explicit opt-in.

### Fixed

- Corrected MS41.0 cut-switch inputs and MS41.0/MS41.1 launch-speed sources,
  and added cut-active adaptation and diagnostic cleanup guards while retaining
  O2-heater electrical monitoring.
- Hid Ignition Cut and Launch Control diagnostic rows unless the V9 runtime
  marker is active, and completed the Live Data calibration snapshot with
  clutch polarity, arm/max speed, minimum TPS, and hard-cut RPM.
- Hardened Soft-BSL Phase 1 startup with bounded normal-DS2 identity retries
  and no unsafe fallback after an indeterminate native-fast start.
- Kept provisional Connect transports worker-owned through setup and cleanup,
  reported slow adapter/ECU responses, and prevented a second transport or
  application close from racing an active connection attempt.
- Enforced installed patch dependencies during composition and removal,
  including deprecated-loader migration, and added the checksum-correct MS41.0
  VANOS minimum-RPM V2 upgrade.

### Changed

- Updated the persistent Soft-BSL loader to bounds-checked V10 and retained DS2
  command `0x2A` as the normal-mode entry path. Soft-BSL V10 and the
  MS41.2/MS41.3 entry patch are **TESTED**; CalGuard V4 remains
  **BENCH PROVEN**.
- Reused connection-matched full ECU reads for Soft-BSL preparation and
  shortened Patches-tab dependency badges while preserving complete details in
  tooltips. A selected full-ROM Bin can now be opened directly in Patches.
- Shortened Bins toolbar labels and made single-Bin actions unambiguous when
  two rows are selected for comparison.
- Ignition Cut V9 and Launch Control V7 are offline exact-byte verified but still require
  on-car testing; AlphaN MAF-failsafe remains untested.

## [0.1.0b12] - 2026-07-26

### Added

- Added the bench-proven CalGuard V4 boot-recovery guard, including a
  bounded key-on recovery window and a retained Soft-BSL session for recovery
  reads and writes.
- Added automatic and explicit CalGuard recovery routing without reopening the
  port or falling back to DS2 after the recovery agent owns the session.

### Fixed

- Corrected MS41.0 transmission control-bit decoding and limited transmission
  edits to Byte 5 bits 0-5, preserving unrelated bit 6 and knock-detection bit 7.
- Corrected firmware-specific live-data addresses for throttle position and
  battery voltage, removed an unsupported lambda display, and identified the
  VANOS channel as measured angle.
- Tightened CalGuard recovery handoff, firmware evidence, and retained-session
  cleanup behavior.

### Changed

- Simplified transfer and recovery labels, patch test-status wording, and the
  matching user manual without weakening the underlying safety prompts.

## [0.1.0b11] - 2026-07-25

### Added

- Added automatic and forced Soft-BSL recovery routing, plus a built-in
  Adaptations tab for knock, fuel-trim, idle-fuel-trim, throttle, and related
  MS41 values.

### Fixed

- Tightened exact firmware compatibility and coding-family handling across
  flashing, Soft-BSL installation, CalGuard, live data, and patch migration.
- Added a safe pre-erase ignition-cycle Retry/Cancel path when Soft-BSL
  installation encounters ambiguous stock DS2 write authorization.

### Changed

- Expanded Ignition Cut warnings to state its early-stage status, aggressive
  behavior, expected DTC and fuel-trim effects, and catalytic-converter hazard.

## [0.1.0b10] - 2026-07-23

### Fixed

- Revved MS41.3 Launch Control to V5 and relocated its controls to the dedicated
  `0x47E0-0x47E7` calibration block, allowing Launch and boost control together.
  Released V4 remains detectable and remove-only for migration, and the bundled
  Calibration definitions now expose the V5 addresses.

## [0.1.0b9] - 2026-07-23

### Added

- Ported persistent Soft-BSL installation and its firmware-specific normal-mode
  entry hooks to MS41.0 and MS41.1.
- Ported Ignition Cut V7 and Launch Control V4 to MS41.0 and MS41.1, with
  firmware-specific splice sites, collision checks, and offline verification gates.
- Added the closed-throttle VANOS minimum-RPM retrofit to MS41.1 and expanded
  the bundled patch definitions for MS41.0 and MS41.1 partial and
  full-ROM images.

### Fixed

- Applied the correct program-checksum policy when composing patches for all
  supported MS41.0, MS41.1, MS41.2, and MS41.3 images.
- Preserved each firmware's native boot layout and selected variant-specific
  Soft-BSL hooks instead of reusing MS41.2 code locations.

## [0.1.0b8] - 2026-07-22

### Fixed

- Hardened stock-DS2 write recovery so retry behavior remains phase-aware after
  erasure and finalization, with explicit slow-DS2 and bench recovery guidance.
- Normalized mixed coding-family images before partial, full, conversion, and
  offline-merge writes, including the matching checksum updates.
- Disconnected after a successful patch flash and required an ignition cycle
  before the next ECU operation.

### Changed

- Increased native DS2 program payloads to 243 data bytes for both supported
  flash families while preserving exact final-frame handling.
- Marked AlphaN MAF-failsafe as untested in the patch catalog and documentation.
- Unified the installed application, Start Menu, and desktop shortcut names
  across both Windows packaging backends.

## [0.1.0b7] - 2026-07-21

### Fixed

- Corrected the EWS alignment generation label to EWS2 in the application,
  implementation documentation, and user manual. Protocol behavior is unchanged.

### Changed

- Aligned the README hero and release links with the BimmerStein presentation.

## [0.1.0b6] - 2026-07-21

### Added

- Bundled the standalone BimmerStein MS41 patch definition in both Windows
  packaging backends for compatible calibration editors.
- Added explicit slow-DS2 ECU recovery selection and complete cross-variant
  identity grafting for full-ROM conversion.

### Fixed

- Enabled program checksum correction for MS41.3 and removed obsolete MS41.0
  operation gates.
- Preserved a usable patched build when removing patches and offered the
  required boot-sector write path when boot-region patch bytes change.
- Restored deterministic UI fitting without changing the established window
  proportions.

### Changed

- Promoted the compiled installer and portable ZIP to a supported packaging
  option alongside the standard edition.
- Kept the Soft-BSL-only loader patch out of the general Patches tab.

## [0.1.0b5] - 2026-07-21

### Added

- Patched full-ROM builds are still archived automatically to Bins and now also
  offer an optional additional copy in a user-selected location.

### Fixed

- Extracting or merging a Partial / Full image no longer switches to the Flash
  tab after the offline operation completes.
- Flash-tab option checkboxes now use even vertical spacing.

### Changed

- Reused the canonical VIN decoder and shared source-GUI startup path without
  changing their public interfaces or behavior.

## [0.1.0b4] - 2026-07-19

### Added

- Added a compiled Windows installer and portable ZIP as a second packaging
  option with a distinct installer identity.

### Fixed

- A Soft-BSL temporary Phase 1 program-only write that times out waiting for
  the ECU-owned `E659=0xCC` readiness marker now closes and releases the serial
  transport before offering an ignition-cycle retry or safe pre-erase cancel.
- Repeated marker timeouts require a new explicit operator decision, reuse the
  same validated prepared images and flash family, and never silently fall back
  to the legacy writer; unrelated pre-erase errors still fail closed and
  post-erase recovery behavior is unchanged.

## [0.1.0b3] - 2026-07-18

### Fixed

- Successful Soft-BSL installation now intentionally leaves the application
  disconnected instead of reopening DS2, so the next manual connection detects
  the installed loader and enables automatic Soft-BSL transfer routing.
- Stock DS2 writes started immediately after a native-fast read now recover from
  the ECU's temporary seed-unavailable state with one 10-second zero-traffic
  interval, qualified twice on hardware, and one refreshed-preamble retry
  instead of rapid challenge polling that kept the ECU from becoming ready.
- Normal 9,600-baud fallback retries only an exact empty `0x90/A1` after
  `E658/E74B` prove the ECU remained safely locked; malformed responses and
  timeouts fail closed, and Soft-BSL bootstrap installation no longer repeats a
  seed-unavailable failure through the legacy writer.
- Active live-data polling is stopped before an ECU task begins, preventing
  background DS2 traffic during authorization, baud transitions, and port
  handoffs.

## [0.1.0b2] - 2026-07-17

### Fixed

- Soft-BSL installation now confirms that normal DS2 communication has returned
  after the required ignition cycle before entering the destructive hook-write
  phase, with an explicit retry or safe cancellation path when the ECU is not
  ready.
- Failed Soft-BSL entry and serial-open paths now release their D2XX/COM handle,
  so a missed ignition cycle no longer requires restarting the application to
  reconnect.
- Soft-BSL hook-write progress now reports its authorization and pre-program
  work instead of appearing frozen on the completed base read.
- Replaced the approximate ECU Tool artwork with an exact white-and-black color
  variant of the canonical BimmerStein vector, including transparent corners
  and matching multi-resolution Windows icon frames.

## [0.1.0b1] - 2026-07-17

First public beta for BMW MS41.1, MS41.2, and MS41.3 programming, diagnostics,
configuration, patching, and recovery workflows.

### Added

- Full-ROM (256 KB) and tune-region (24 KB calibration) read/write over DS2,
  with the bootloader region left intact.
- Checksum verification, correction, and configurable disable options across
  the program, calibration, and boot regions.
- Hybrid-ROM detection and variant-conversion warnings before a full flash.
- DTC read and clear with MS41-specific fault descriptions.
- Live-data monitoring, fast telegram mode, and adaptation reset workflows.
- Offline ROM Analyzer for variant, ECU ID, CAL ID, VIN, checksum state, and
  user-supplied XML calibration definitions.
- Backup cataloguing with automatic VIN and CAL-ID naming.
- Collision-safe firmware patch composition with checksum recomputation and
  deprecated-patch detection/removal.
- Soft-BSL install/read/write workflows and in-circuit hardware-BSL recovery
  for Intel 28F200 and AMD/JEDEC 29F200/29F400 flash chips.
- ECU identity and ISN reading plus EWS2 alignment helpers.
- Desktop interface for live ECU operations and offline analysis.
- Stock native-fast DS2 reads and writes with direct 187,500 baud operation,
  pre-erase stability checks, and safe fallback to normal DS2.
- Optimized Intel and AMD/JEDEC Soft-BSL RAM agents with retained-session
  recovery after post-erase failures.
- D2XX-preferred hardware-BSL transport with compatible standard serial fallback.
- BimmerStein ECU Tool product identity, application artwork, illustrated user
  manual, reproducible synthetic screenshots, and release-package verification.
- Ignition Cut V7 at the proven six-channel P1L coil final-stage charge commands,
  plus Launch Control V4 definitions updated to require V7. Field-failed V6 is
  retained as a deprecated remove-only migration target.
- Complete 24-slot DS2 live-data profiles with operating-state decoding, raw
  front-O2/MAF voltages, and automatic MS41.3 wideband AFR/target selection.
- A branded, per-user Windows installer with Start Menu integration, an optional
  desktop shortcut, and matching portable and installer checksums.

### Changed

- Relicensed the public project from MIT to GNU GPL version 3 and designated the
  current release track as beta, with the GPLv3 dependency distribution path.
- Added a persistent off-road-use-only notice to the application, README,
  release notes, user manual, and release metadata.
- ECU Config live writes now keep calibration-only edits on the 24 KB path while
  program-region edits reuse a matching archived full read, or read and archive
  the current ECU before routing the patched image through the guarded full writer.
- Simplified production read/write policy to single-pass dumps, optional
  backups, and optional host read-back verification.
- Standardized ECU-side DS2 write finalization independently of the host Verify
  choice.
- Improved Flash-tab route reporting, recovery prompts, dependency handling,
  checksum language, and hardware-BSL controls.

### Removed

- Obsolete enforced double-read, mandatory-backup, and research-only release
  policy text.
- Public reverse-engineering notes and deprecated patch sources; valuable
  engineering history remains preserved in the private project repository.
