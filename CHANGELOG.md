# Changelog

## 2.6.1
### Windows GUI
- **Fix:** after writing, the window stayed on *Busy…* with all buttons disabled, although everything had been sent. The title of the final message was missing (since 2.3.1), and that error stopped all further screen updates. The message is shown again and the buttons are released.
- An unexpected error while updating the window is now written to the log instead of freezing the window.

## 2.6.0
### Bluetooth discovery
- The first step now offers the two cases that need Bluetooth:
  - **Already on my Wi-Fi: push new MQTT settings.** For a monitor that is still set to an old broker. Asks only for the broker details and leaves the Wi-Fi settings alone. It is first tried without pairing mode; if the monitor refuses, put it in pairing mode and write again without retyping.
  - **Reset Wi-Fi and MQTT settings all together**, in pairing mode, as before.
- A monitor that already publishes on this broker no longer needs a choice (this replaces *just add it* from 2.5.0): its Bluetooth discovery is replaced by the MQTT discovery, which only asks for a name.
- Discovered monitors are listed as *QingPing (MQTT) 29F2*, because MQTT is the connection they will use. The suggested device name stays *Qingping 29F2*.
- If nothing arrives after writing, you can write the same settings again, change them, reset everything, or add the monitor anyway.

## 2.5.0
### Bluetooth discovery
- **New: add a monitor that is already set up, without pairing mode.** A monitor found over Bluetooth now first asks whether it is already on your Wi-Fi and MQTT broker (for example after moving to a new Home Assistant instance). If so, you only enter a name: nothing is written over Bluetooth. Home Assistant asks the monitor for a report over MQTT and adds it as soon as it is heard. If nothing arrives you can listen again, set it up over Bluetooth, or add it anyway.
- **Fix:** the setup text claimed that the monitor *was* in pairing mode. Discovery only means that it is in Bluetooth range; the text now tells you to put it in pairing mode first.
- **Fix:** a pending Bluetooth discovery blocked adding the same monitor by hand (*Setup is already in progress*).
- Retained MQTT messages no longer count as a sign of life during setup.

## 2.4.2
### Temperature step filter
- **Fix:** a jump that relaxes back to the old level (a self-heating/compensation artefact) was confirmed after 4 samples and then kept as a correction. On one night a +3.98 °C jump that relaxed back over ~1.5 h left the temperature ~4 °C too low for almost six hours, while a reference thermometer in the same room did not move. Such transients are now held at the old level until the reading is back, and never corrected. Replaying that night: output stays between 18.3 and 18.8 °C, no correction, no repair.
- A step is only confirmed when the new level stays **flat for 2 minutes** (spread ≤ 0.2 °C, no drift back towards the old level), instead of after 4 samples.
- A jump back to a level that was stable for ≥ 15 min in the last 6 h (after a slow drift) is a recovery and is not corrected.
- Corrections are **provisional**: removed when the reading relaxes back within 2 h or is back at least halfway for 10 min, and they expire after 6 h unless kept in the repair.
- A jump that continues over two samples is followed (the larger level counts), instead of being dropped as unstable.
- The correction state and a 6 h level history are restored after a restart.
### Repairs
- The temperature step repair asks which level is right: **the old level is correct** (keep the correction, no expiry) or **the new level is correct** (correction to 0).

## 2.4.1
### Releases
- One-click **Make release** workflow: runs the tests, takes the version from `manifest.json` and the text from this changelog, creates tag `v<version>` with `qingping_cgdn1.zip` (for HACS), its `.sha256` and `QingpingProvision.exe` attached. *Release assets* adds the ZIP and checksum to a release published by hand.
### Docs
- README and Dutch guide rewritten: Bluetooth setup (from Home Assistant, the Windows app or the CLI) is the recommended route, the Qingping developer portal the alternative; the "ask Qingping support" route is removed. Features above the table of contents, badges, *Open in HACS*, manual install from the release ZIP, a *Releasing* section and a disclaimer.
### Temperature step filter
- A jump of ≥ 1 °C is first a *candidate*: it is only corrected (and a repair raised) when the new level holds for 4 samples. A dip that returns to the old level within that time is ignored, so no repair and no correction that is wrong a minute later. The output is held at the old level while the candidate is being verified.
- A confirmed jump back to the old level clears the correction and the repair automatically.
- Step detection uses the device timestamp; duplicate and out-of-order samples are no longer compared (they could produce false steps in both directions).
- Setting the *Temperature step correction* to 0 also removes the repair.
### Repairs
- Every repair message starts with a link to the device page.
- The name prefers the name you gave the device, then a renamed integration entry, then the device name.
- The temperature step repair shows the levels (`20.04 °C → 18.06 °C`), states that the correction is added to every reading (positive after a drop, negative after a rise), and labels the reset option "The new level is correct".

## 2.4.0
### Integration
- **Status** is now a connectivity sensor with three states: `realtime` (type-12 realtime reports arrive), `online` (messages arrive, but no realtime reports — history/info only) and `offline` (nothing for 5 min). Realtime counts as lost after max(60 s, 4 × update interval) without a type-12 report.
- Status attributes: `last_report` (time of the last message, ISO), `report_type` (`realtime` / `history` / `device_info` / `settings` / `handshake`), `report_type_code` (`12`, `17`, …), `expected_every_s` (update interval in realtime/offline, device report interval when only online) and `device_timestamp`.
- The separate **Last seen** and **Report type** sensors are removed (config entry 1.2 → 1.3 removes them from the entity registry). Status keeps its entity ID and history.
- No logbook noise: the state only changes on a real transition; `last_report` alone is rewritten at most once a minute (one recorder row per minute), while `last_reported` still follows every message. `last_report` and `device_timestamp` are not recorded.
- HACS installs from the release asset `qingping_cgdn1.zip` (`zip_release`); a *Release ZIP* workflow attaches the ZIP and its SHA-256 to every release.
- **Breaking:** `online` used to mean "any message"; it now means "messages, but not realtime". Automations that test `state == 'online'` should test `state != 'offline'`.

## 2.3.1
### Windows GUI
- Bluetooth state next to *Scan* (on / off / disabled / no adapter / no Bluetooth LE), checked before every action.
- Clear messages for: no adapter or no Bluetooth LE (use another computer or a USB adapter), Bluetooth off, airplane mode / adapter disabled, monitor left pairing mode, no connection; a scan that sees nothing at all is told apart from one that sees other devices but no Qingping.
- *Read from device* renamed *Ask device* (NL *Opvragen*), with a tooltip; reports whether the device's Wi-Fi MAC matches the calculated one. Runs automatically when the list has no Wi-Fi MAC (macOS).
- Wi-Fi and MQTT broker are one required block (old steps 2 and 3); missing fields are listed by name. An empty Wi-Fi password needs confirmation (open network).
- Step 1 shows the integration logo, short instructions (USB power, Wi-Fi pairing mode) and an **NL / EN** language switch at the top right (remembered).
- The MQTT password is shown and remembered (it travels to the device in plain text anyway); the Wi-Fi password stays hidden and is never saved.
- No more "Done, the monitor now connects": the tool reports *Transfer complete* and lists what to check (Wi-Fi icon gone, `New client connected … as qingping-<MAC>` in the Mosquitto log, messages on the topic, device in Home Assistant). Same in the CLI.
- Log area with tabs *Log* and *Bluetooth (raw)* (advertisements, GATT services, every packet written and notification, secrets masked unless shown), plus *Copy* and *Clear*.
### Integration
- Repair issues (offline, sensor fault, temperature step) show the device name as it is in Home Assistant, including a name you gave it yourself, instead of the name from setup (e.g. the MAC suffix).
- Test that guards the translation files against frontend ICU errors (`UNCLOSED_TAG` from `<…>`, unbalanced braces) and checks that all languages have the same keys and placeholders.

## 2.3.0
### Added
- **Windows 11 GUI** for Bluetooth provisioning (`tools/qingping-provision/qingping_provision_gui.py`): scan, pick the monitor, Wi-Fi + broker, check, write with progress. Dutch/English following Windows, high-DPI, passwords never saved.
- `start_gui.bat` (first run sets up a venv), `build_exe.bat`, and a *Windows GUI* workflow that smoke-tests the window and the exe on `windows-latest` and attaches `QingpingProvision.exe` to tagged releases.
### CI
- actions/checkout v5, setup-python v6 (no Node 20 deprecation warning).

## 2.2.4
- hassfest: `network` added to `after_dependencies`; no HTML-like `<MAC>` in translations.
- LICENSE is plain MIT (detectable by GitHub/HACS); third-party notices moved to NOTICE.md.
- CI: tests run with the repository root on the Python path.

## 2.2.3
- Integration icon back to the Air Monitor Lite product image (650 ppm display).
- Repository owner and URLs set (GruttePier013/mqtt_qingping_air_monitor).

## 2.2.2
- Use `UnitOfRatio.PARTS_PER_MILLION` / `UnitOfDensity.MICROGRAMS_PER_CUBIC_METER` on newer Home Assistant (no deprecation warnings), with a fallback to the old `CONCENTRATION_*` constants on older cores.
- Device registry lookup is limited to the integration's own config entry.

## 2.2.1
- *Update interval* (step 5 s) and *Timezone* (step 1 h) are now sliders instead of input boxes.

## 2.2.0
### Changed
- **No more "Last seen" logbook spam.** The Status sensor is re-reported on every message with an
  unchanged state, so Home Assistant only bumps `state.last_reported` (no state_changed event, no
  logbook entry, no recorder row). The "Last seen" sensor is now disabled by default; a one-time
  migration (config entry 1.1 → 1.2) disables it on existing installs. It can be re-enabled.
- Docs: `logbook: exclude` is not applied on device pages; a Markdown card example shows the last message time.

## 2.1.0
### Added
- **Bluetooth provisioning from Home Assistant:** a CGDN1 in pairing mode is discovered over BLE
  (local adapter or ESPHome proxy with active connections). A config flow writes Wi-Fi, broker and
  topics to the device, waits for its first MQTT message and adds it. No Qingping account or cloud.
  The Wi-Fi MAC is derived from the Bluetooth MAC (minus 2).
- Secrets are entered in the flow only: never stored in the config entry, never logged. Deliberately
  not an action, because action data is recorded as `call_service` events.
- `tools/qingping-provision`: a cross-platform CLI (Windows, macOS, Linux; bleak) using the same
  protocol module, with `scan`, `provision`, `--dry-run`, hidden password prompts and `--read-wifi-mac` for macOS.
- `ble_provision.py`: an independent MIT implementation of the BLE setup protocol, with no HA imports.
### Docs
- README and Dutch guide: Bluetooth routes, Windows instructions, TLS/HTTPS FAQ.

## 2.0.2
### Privacy
- SSID and BSSID from the device's type-13 `wifi_info` are no longer stored anywhere (not in
  attributes, memory or diagnostics); only RSSI is kept.
- Diagnostics additionally redact `wifi_info`, `ssid` and `bssid`.
### Repository
- First public release layout: docs (protocol, privacy, Dutch guide), examples, CI.
- Bundled the offline BLE provisioning tool (bitrate16/qingping, AGPL-3.0, unmodified) under `tools/`.
- New original icon (no vendor product imagery).

## 2.0.1
- Integration renamed to "QingPing CGDN1".

## 2.0.0
- Rewrite: listener-based client without a polling coordinator.
- MQTT discovery (`qingping/+/up`) and a manual flow with MAC validation.
- Verified settings writes (type 28 read → merged type 17 → type 28 verification).
- Realtime arming with a watchdog; history interval reduced to one hour; stale history ignored.
- Temperature filter (step correction, outlier removal, low-pass) with a repair issue and reset.
- Repairs: offline (also for never-seen devices), sensor fault, temperature step.
- Automatic timezone and DST.
- Diagnostics, recorder hygiene (throttling, unrecorded attributes), Dutch translation.
- Entity ID migrations from 1.x.
