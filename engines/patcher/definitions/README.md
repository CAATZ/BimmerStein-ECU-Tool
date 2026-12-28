# MS41 patch calibration definitions

`BimmerStein MS41 Patch Definitions.xml` contains the calibration controls added
by the current BimmerStein patches:

- Ignition Cut V33 and Launch Control V30 on all four targets.
  Launch Release selects Hold through rollout (default) or Release with switch for physical inputs.
  Edit progressive cut range and maximum in the app. The XML omits these
  controls because changing either requires regenerating the 16-byte curve.
- Independent spark-cut fuel correction from -80% to +80%. The two-byte
  Q12 multiplier replaces fixed pulse width. Only raw 4096 means exactly zero percent.
  Launch spark takes priority over standalone spark. Active Launch fuel cut
  keeps native fueling. The correction applies before injector latency.
  Partial spark omissions alone leave fuel unchanged. V33 and Launch V30
  do not limit injector duty cycle or pulse width. Excess demand can
  keep injectors open across cycles. Verify duty cycle and injector sizing.
- Relative retard or an absolute advance cap. Spark-cut timing can apply
  immediately or progress over the RPM range. Fuel-cut timing is immediate.
- Minimum-RPM VANOS controls for the supported MS41.0 and MS41.1 retrofits.
- Independent maximum coolant temperatures for Ignition Cut and for Launch in
  ignition mode. Both default to Off (raw 0xFF, displayed as 143.25 in XML).
  Choose 0 to 135 °C in 0.75 °C steps. At the limit or on a coolant fault,
  the affected intervention stops. Launch loses its lower RPM ceiling.
  The other intervention can still operate if eligible. Otherwise the stock
  limiter applies. Launch fuel mode is unchanged.

Both 24 KB calibration files and 256 KB full images are covered. Install the
matching firmware patch before editing its controls. Calibration bytes alone do
not identify an installed patch revision. Historical fragments are retained for
their matching older revisions.

**Ignition Cut and Launch Control are HIGHLY EXPERIMENTAL. Vehicle validation
is incomplete.** Software verification does not establish safe combustion, exhaust
or drivetrain behavior. Do not use ignition cut with catalytic converters.

The definition format retains the existing XML elements, scaling and inheritance
rules. Rebuild the standalone file from this directory:

```powershell
python build_patch_definitions.py --standalone
```

The builder remaps each family's calibration addresses. Use its complete output
for the target firmware; an MS41.2 fragment is not interchangeable with another
family's addresses. Code-only patches have no added calibration tables.

On MS41.3, current Launch and boost control may be configured together because
their calibration storage is separate. The old V4 launch revision reused part
of the boost table: review or restore that table when removing V4 and configure
Launch again with the matching current definition.
This boost-table restriction does not apply to V7, V8, V9, V10, or V11.
