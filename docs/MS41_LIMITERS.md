# MS41 quick guide · Ignition Cut V33 and Launch Control V30

**Windows Beta 23 · MS41.0, MS41.1, MS41.2 and MS41.3 SS1v2**

> **HIGHLY EXPERIMENTAL.** Vehicle testing is incomplete. Keep the ECU’s normal protection in place. **Do not use ignition cut with catalytic converters fitted.** Injection can continue while spark is cut. Unburned fuel can damage the exhaust. The examples below illustrate the controls. They are not recommended settings for your engine.

## Choose what you want to limit

| Goal | In Patches |
| --- | --- |
| Main rev limiter only | Select **Ignition Cut**. Choose **Always on (RPM limiter)** or a verified switch input. Leave Launch off. |
| Launch only | Select **Launch Control**. The app selects Ignition Cut as well. Leave its independent **Switch input** set to **Off**. Choose the Launch mode and cut type. |
| Both | Configure each patch separately. Check both RPM targets and both switch assignments. One switch can activate both. |

1. Save a verified full backup and a copy of your current settings. In **Patches**, use **Load Base .bin…** or **Read Base from ECU** with a supported full 256 KiB image. Check the firmware and revision in **Details**.
2. Select the patches and choose **Configure** for each. **Review Changes** shows the rounded values. Confirm the settings, then use **Save to Bins…** to build a separate image. A star beside Configure means edits are still pending.
3. Review the build log and the saved BIN. Installing or upgrading these patches needs a full write with verification. On MS41.1 the writer must also cover the extended low program area. A valid checksum alone cannot confirm that the patch was written.

**Upgrading?** Launch and its shared Ignition Cut patch upgrade together. Old fixed injector pulse widths become **0% correction**. Progressive cut and coolant limits start off when missing from the old revision. Check both limiters before writing. To remove both, remove Launch first.

## Set up spark cut

These controls apply to the main limiter and to Launch with **Cut type → Ignition cut**. Each has its own values. RPM settings use 32 RPM steps.

| Control | What changes |
| --- | --- |
| **Switch input** | For the main limiter, choose **Off**, **Always on** or a switch on pin 80, 81 or 82. Check the actual signal before using a pin. Use Off to disable it. Zero RPM is a threshold. |
| **RPM limit** / **Soft cut RPM** | Full spark cut starts here. On Launch the field is called Soft cut RPM even in ignition mode. **Hard cut RPM** has no effect in this mode. |
| **Progressive cut range** | How far below the limit partial cut begins. A wider range starts earlier. Choose 32–512 RPM, less than the limit. Zero goes straight to full cut. |
| **Maximum progressive cut** | Peak share of sparks skipped one step before full cut. Choose 1/17 to 16/17 of eligible firings. The default is 6/17 (35.3%). Higher values skip more sparks. Full cut still starts at the limit. |
| **RPM hysteresis** / **Ignition RPM hysteresis** | Full cut ends strictly below the limit minus this offset. A larger offset holds full cut longer. Zero or an offset at least as large as the limit gives zero hysteresis. Partial cut can still apply on the way down. |
| **Spark-cut fuel correction** | Adds or subtracts up to 80% of each bank’s calculated fuel demand before injector opening delay. Zero keeps normal fueling. Applies only during full spark cut. The patch adds no pulse-width cap. Check injector capacity and duty cycle before adding fuel. |
| **Maximum coolant temperature** | Off by default, or 0–135 °C in 0.75 °C steps. At the threshold or on a detected coolant fault, that limiter stops requesting spark cut, timing changes and fuel correction. Fuel-cut Launch ignores this setting. |

**Example.** With a 6,816 RPM limit, a 192 RPM range and a 6/17 maximum, partial cut starts at 6,624 RPM with 1/17 skipped. It reaches 6/17 at 6,784 RPM and full cut at 6,816 RPM. With 96 RPM hysteresis, full cut ends **below 6,720 RPM**. The first possible 32 RPM step is 6,688 RPM.

Edit the progressive curve in the app. If it reports a mismatch, open **Review Changes** without other edits and confirm the repair. The bundled XML omits the curve. If both spark limiters qualify, the lower target controls the ramp. The main limiter wins a tie. Launch takes priority for full-cut fuel correction. Active fuel-cut Launch suspends both corrections.

## Set up Launch

| Control | What changes |
| --- | --- |
| **Switch / mode** | **Off** disables Launch. **Always (no switch)** still checks speed and throttle. Otherwise choose the wired pin, 80, 81 or 82. |
| **Clutch polarity** | For a physical input, choose **Active-high** if pressing the clutch reads 5 V or **Active-low** if it reads 0 V. Verify both pedal positions. |
| **Launch release** | **Hold through rollout** (default) keeps Launch armed after switch release. **Release with switch** disarms at the next input check. Releasing the switch can end optional Launch timing in either mode. Fuel recovery can continue. |
| **Arm speed** | Launch can arm or rearm only **below** this speed. Set to 1 km/h to require a reported 0 km/h. |
| **Maximum speed** | Must exceed Arm speed. Launch disarms **at or above** this speed. Between the two speeds it can stay armed but cannot arm again. |
| **Minimum throttle** | Throttle must reach this reading to arm. Lifting below it disarms Launch. Compare it with the throttle percentage the ECU actually reports. |
| **Cut type** | **Ignition cut** uses the spark settings above. **Fuel cut** uses the ECU’s staged injector limiter and the controls below. |

**If Launch drops out, RPM can climb past the Launch target.** A diagnosed speed fault can disarm Launch, even during a stationary hold. A coolant trip disarms ignition-based Launch even with rollout hold. The independent main limiter or the ECU’s normal limit may still apply. After a temperature trip, coolant must fall at least 3 °C below the threshold and RPM must fall below all active ranges. Startup and sensor fault recovery require two valid samples. Launch must meet its arming conditions again.

### Fuel-cut Launch only

- **Soft cut RPM** starts staged fuel cut. The lower of the Launch setting and the ECU’s normal soft limit applies.
- **Hard cut RPM** speeds up the staged cut. **Automatic** requests soft RPM plus 96 RPM. The normal hard limit caps it independently. A lower hard setting does not move the soft threshold or cut every cylinder instantly.
- **Fuel hysteresis B** begins gradual fuel return below effective soft RPM minus B. **Fuel hysteresis A** clears any remaining stages below effective soft RPM minus A. **Follow stock** uses the corresponding setting in your tune. A takes priority. A separate gradual return needs B smaller than A. Keep at least one offset below effective soft RPM.

**Example.** With an effective soft limit of 4,000 RPM, B of 64 starts gradual return below 3,936 RPM. A of 160 clears remaining stages below 3,840 RPM. The ECU’s normal limiter can take over recovery.

## Adjust timing separately

| Control | What changes |
| --- | --- |
| **Spark-cut timing** / **Fuel-cut timing** | **Off** leaves timing alone. **Relative** subtracts from the ECU’s protected angle. **Absolute** sets a ceiling on advance. Fuel-cut timing acts immediately at the first eligible soft or hard threshold. Arming alone does not change timing. |
| **Relative retard** | Subtract 0.375° to 24°. With 18° advance, 6° retard requests 12°. |
| **Absolute cap** | −23.625° to +24° before top dead center. A negative value is after top dead center. A 12° cap reduces 18° to 12° but leaves 9° alone. |
| **Timing range** | How far below full spark cut the timing change begins. Choose at least 32 RPM and less than the cut RPM. This range is independent of progressive spark cut. |
| **Transition** | **Immediate** applies the full timing request on entry. **Progressive** ramps it in by RPM and reaches the full request 32 RPM below cut. A 32 RPM range acts immediately. |

## Check a log

In **Live Data**, choose the bundled MS41 definition and select **Limiter**. This replaces the channel selection, so add any extras afterward. Enable **Log to CSV**, choose **Start Polling**, then **Stop** when finished.

- **Won’t arm?** Compare switch state, speed and throttle with the three arming conditions. Check Launch status, speed faults and coolant protection.
- **Unexpected cut or release?** Compare RPM, both cut requests, fuel stages and coolant status. Check which limiter is active before changing hysteresis.
- **Timing or fuel looks unchanged?** Inspect the timing source and fuel correction status. Partial cut alone leaves fuel correction inactive. Sampled channels show ECU decisions. They cannot confirm actual spark timing or count every skipped spark.

**OFF-ROAD, COMPETITION, RESEARCH, AND BENCH USE ONLY.**

Copyright (C) 2026 CAATZ. GNU GPL version 3 (GPL-3.0-only).
