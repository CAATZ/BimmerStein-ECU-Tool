# BimmerStein ECU Tool — Beta 23

Version 0.1.0b23

## What changed since Beta 22

On MS41 you can now tune how the engine approaches the rev limit, set up Launch separately and select the logging channels for both limiters in one click. Dual-bank 29F400 owners can also recover the working bank from Golden TOP.

> **Ignition Cut and Launch Control are HIGHLY EXPERIMENTAL.** Vehicle testing is incomplete. Neither feature replaces engine protection. Do not use ignition cut with catalytic converters fitted. Unburned fuel can damage the exhaust.
>
> **Coding and guided transmission conversion are HIGHLY EXPERIMENTAL. We do not recommend either feature.** Testing is incomplete. If you proceed, save the original coding and a full backup. Have spare modules or a way to recover the ones you plan to code.

## MS41 · Ignition Cut V33 and Launch Control V30

- **Progressive spark cut.** Choose where to start skipping sparks and how many to skip. With a 6,816 RPM limit and a 192 RPM ramp, partial cut starts at 6,624 RPM. Set the range to zero for hard cut only.
- **Fuel.** Each limiter now uses a percentage correction (−80% to +80%) instead of a fixed injector pulse width. It applies only during full spark cut. Check injector duty cycle before adding fuel.
- **Timing.** Retard timing by a set number of degrees or cap advance at a specific angle. In ignition mode, apply the change immediately or ramp it in with RPM.
- **Launch release.** Choose whether Launch ends when you release the switch or stays armed through rollout (default).
- **Coolant limits.** Each spark limiter has its own temperature cutoff. If Launch disarms at its cutoff, **RPM can rise above the Launch target**. Fuel-cut Launch ignores this setting.
- **Live Data.** The new **Limiter** preset groups RPM, Launch status, cut requests, fuel correction, timing source and coolant protection. Available channels depend on the installed patches.

**Upgrading a tune from Beta 22?** Save your full BIN and settings first. Selecting Launch also selects the required Ignition Cut patch. Old fixed pulse widths reset to 0% correction, so the ECU calculates fuel as usual. Progressive cut and coolant limits default to off when upgrading from versions without those controls. Edit progressive cut in the app so it rebuilds the curve. Review both limiters before a full write with verification enabled.

## MS41 · Flashing and recovery

- **Recover BOTTOM bank** is new for switched 29F400 ECUs. Start on Golden TOP to restore an erased working bank from TOP or a compatible full BIN. The file keeps its own ECU identity unless you choose the one from TOP.
- **Write TOP backup bank** starts on the working BOTTOM bank. The app checks the switch position, verifies the write and confirms the return to BOTTOM.
- **BSL-Unbricker** records the chip, bank and region in partial backups. Checksum verification now includes the program data that stays on the ECU.

Keep power stable and move the switch only when prompted. **End recovery** abandons the retry and releases the adapter. Your backups and logs remain available, but the write may be incomplete.

## MS41 · Faults and adaptations

- **Shadow faults.** The app shows both fault counts and opens Shadow automatically when Stored is empty and Shadow has entries. Shadow can include faults the ECU hasn’t confirmed yet. You can now see their debounce counter. Clearing engine faults clears both memories and reads them back.
- **Ignition faults.** BMW 210 refers to ignition-current measurement on more than two cylinders. BMW 56 is the open feedback resistor fault.
- **Fuel trims.** After a fuel or full adaptation reset, the app reads the trims again and warns if they’re still nonzero. If a reading fails, the app clears the old value from the screen. After clearing faults or adaptations, switch off the ignition and wait for full ECU shutdown. Switch on and read again before starting or flashing.
- **Door Magic V4 is experimental on MS41.2 and MS41.3.** Normal Soft-BSL entry (0x2A) saves and verifies pending fuel-trim and fault clears in EEPROM before restarting. Direct loader entry bypasses this step. Other adaptations still need a full shutdown. Bench and vehicle testing are pending.

Updating the Windows app alone leaves the ECU unchanged. For a complete V2 or V3 installation, save a verified full backup and use the guided Soft-BSL installer to upgrade. A partial or mixed installation needs a known-good full BIN.

## Other fixes

- **MS41.** ECU Config writes only the fields you edit. The app warns if keeping the boot sector would skip a patch removal. If a checksum fails, you get a warning and keep the original read.
- **MS42/MS43.** Storage backups reopen with their recorded software revision. Diagnostic reads with missing boot data still work for program and calibration writes. Boot replacement requires a raw RAM or hardware BSL read.
- **Windows.** Patch and XDF editors keep pending changes during validation. Diagnostics, Live Data, EEPROM and recovery screens fit smaller windows more reliably.

## Updating the Windows app

Back up your files first. In Beta 22, open **Settings → Software updates**. For a manual update, choose the x64 or x86 package for Windows 10/11 or Windows 7 SP1. Verify your download against `SHA256SUMS.txt`, then run the installer or extract the entire portable ZIP into a new folder. Testing on Windows 7 SP1 itself remains pending.

The packages include the user manuals and place `BimmerStein MS41 Patch Definitions.xml` beside the executable. Compatible community XDF lists are supplied separately.

**OFF-ROAD, COMPETITION, RESEARCH, AND BENCH USE ONLY.**

Copyright (C) 2026 CAATZ. GNU GPL version 3 (GPL-3.0-only).
