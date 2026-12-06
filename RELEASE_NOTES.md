# BimmerStein ECU Tool — Beta 22

Version 0.1.0b22

## Changes since Beta 21

- **MS41.1 program writes.** Earlier versions could skip part of Ignition Cut V23 or Launch Control on firmware 1437806, even when the checksum passed. Beta 22 writes the extended program area. If you used an earlier version to flash either patch, review your BIN and repeat the full write with verification enabled.
- **MS41.1 Launch Control V21.** Save your settings, remove the older Launch Control patch, install V21 and check your settings before writing. V20 remains available for detection and removal on MS41.1. MS41.0, MS41.2 and MS41.3 continue to use V20. Ignition Cut remains V23.
- **MS41 write verification.** Optional readback now checks both complete program regions, including bytes that should remain erased. The app stops before erasing if the selected write cannot reproduce the image.
- **Consecutive high-speed reads.** Starting a read soon after switching on the ignition could make the next read time out. The app now waits for the ECU to be ready before switching speed. If it is already ready, the read starts immediately.
- **Windows updates.** Install Beta 22 manually. For future releases, open **Settings → Software updates**. Daily checks and automatic downloads are optional. The app verifies the signed update list and checks the download. You decide when to install. Portable users receive a ZIP to extract into a new folder.

## Before using it

**Coding and guided transmission conversion are HIGHLY EXPERIMENTAL. We do not recommend either feature because testing is incomplete.** If you use either one, save the original coding and a full backup. Have spare modules or a way to recover the modules you plan to code.

**Ignition Cut and Launch Control are HIGHLY EXPERIMENTAL.** Vehicle validation is incomplete. Do not rely on these features for engine protection or use ignition cut with catalytic converters fitted. Unburned fuel can damage the exhaust. Check the validation status shown for the exact patch and firmware.

Use stable power during ECU operations. Follow the recovery instructions shown by the app if a write is interrupted.

## Windows downloads

Installers and complete portable ZIPs are available for Windows 10/11 and Windows 7 SP1, each in x64 and x86. Choose the package for your operating system and architecture. Extract the entire portable ZIP before starting the application. Verify the file against `SHA256SUMS.txt`. Testing on Windows 7 SP1 itself remains pending.

The packages include the user manuals and place `BimmerStein MS41 Patch Definitions.xml` beside the executable. Compatible community XDF lists are supplied separately.

**OFF-ROAD, COMPETITION, RESEARCH, AND BENCH USE ONLY.**

Copyright (C) 2026 CAATZ. GNU GPL version 3 (GPL-3.0-only).
