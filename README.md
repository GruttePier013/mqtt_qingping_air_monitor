<p align="center">
  <img src="custom_components/qingping_cgdn1/brand/icon@2x.png" alt="QingPing CGDN1" width="140">
</p>

<h1 align="center">QingPing CGDN1 for Home Assistant</h1>

<p align="center">
  Local, cloud-free integration for the <b>Qingping Air Monitor Lite (CGDN1)</b> over your own MQTT broker.<br>
  Set the monitor up over Bluetooth, get realtime readings every few seconds, and change its settings from Home Assistant.
</p>

<p align="center">
  <a href="https://github.com/GruttePier013/mqtt_qingping_air_monitor/releases"><img src="https://img.shields.io/github/v/release/GruttePier013/mqtt_qingping_air_monitor" alt="Release"></a>
  <a href="https://github.com/hacs/integration"><img src="https://img.shields.io/badge/HACS-Custom-41BDF5.svg" alt="HACS Custom"></a>
  <a href="https://github.com/GruttePier013/mqtt_qingping_air_monitor/actions/workflows/validate.yml"><img src="https://github.com/GruttePier013/mqtt_qingping_air_monitor/actions/workflows/validate.yml/badge.svg" alt="Validate"></a>
  <a href="https://github.com/GruttePier013/mqtt_qingping_air_monitor/actions/workflows/tests.yml"><img src="https://github.com/GruttePier013/mqtt_qingping_air_monitor/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
  <img src="https://img.shields.io/badge/Home%20Assistant-2026.2%2B-blue.svg" alt="Home Assistant 2026.2+">
  <img src="https://img.shields.io/badge/IoT%20class-local%20push-green.svg" alt="Local push">
  <a href="https://analytics.home-assistant.io/custom_integrations.json"><img src="https://img.shields.io/badge/dynamic/json?url=https://analytics.home-assistant.io/custom_integrations.json&query=$.qingping_cgdn1.total&label=Usage&suffix=%20installs&cacheSeconds=15600" alt="Installs"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/GruttePier013/mqtt_qingping_air_monitor" alt="MIT"></a>
</p>

<p align="center">
  🇳🇱 <a href="docs/HANDLEIDING.md"><b>Nederlandstalige handleiding</b></a> ·
  📋 <a href="CHANGELOG.md">Changelog</a> ·
  🪟 <a href="tools/qingping-provision/README.md">Bluetooth setup app</a> ·
  📡 <a href="docs/PROTOCOL.md">Protocol notes</a> ·
  🔒 <a href="docs/PRIVACY.md">Privacy &amp; security</a>
</p>

<p align="center">
  <a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=GruttePier013&repository=mqtt_qingping_air_monitor&category=integration"><img src="https://my.home-assistant.io/badges/hacs_repository.svg" alt="Open in HACS"></a>
</p>

---

## Features

- 📶 **Bluetooth setup, no cloud**: point a new or reset monitor at your broker straight from Home Assistant
  (local adapter or ESPHome proxy), or with the Windows app or command-line tool. No account, no app, no
  Qingping servers.
- 🔍 **Zero-config discovery**: monitors that publish on `qingping/<MAC>/up` show up under *Discovered*.
- ⚡ **Realtime readings**: temperature, humidity, CO₂, PM2.5, PM10 and battery every 5–120 s (your choice;
  the stock firmware reports every 15 minutes).
- 🟢 **Connectivity status**: `realtime` / `online` / `offline`, with the last report, report type and
  expected interval as attributes.
- 🛠️ **On-device settings from HA**: offsets (absolute and %), screen mode, night mode, auto power-off,
  clock format, temperature unit, CO₂ automatic calibration, sampling intervals and timezone.
  Every write is read back from the device and verified.
- 🕒 **Automatic timezone and DST** on the device clock.
- 🌡️ **Temperature filter**: removes the CGDN1's artificial jumps and spikes (self-heating
  compensation switching). A jump is only corrected after it has held for a minute, and the correction
  clears itself when the device jumps back. The raw value stays available as a separate sensor.
- 🩺 **Repairs** with a link to the device: offline, sensor fault, and temperature step corrected.
- 🧾 **Diagnostics download**, with secrets and Wi-Fi identifiers removed.
- 📉 **Recorder and logbook friendly**: slow values are throttled, noisy attributes are not recorded, and
  there is no logbook entry per message.
- 🔒 **Privacy by design**: the HomeKit salt, SSID and BSSID that the device broadcasts are never stored
  (see [PRIVACY.md](docs/PRIVACY.md)).
- 🌍 English and Dutch translations.
- ✅ Test suite (pytest-homeassistant-custom-component), hassfest and HACS validation in CI.

## Contents

- [Why this integration](#why-this-integration)
- [How it works](#how-it-works)
- [Requirements](#requirements)
- [Step 1: Prepare the MQTT broker](#step-1-prepare-the-mqtt-broker)
- [Step 2: Install the integration](#step-2-install-the-integration)
- [Step 3: Point the monitor at your broker](#step-3-point-the-monitor-at-your-broker)
  - [Recommended: over Bluetooth, no cloud](#recommended-over-bluetooth-no-cloud)
  - [Alternative: Qingping developer portal](#alternative-qingping-developer-portal)
- [Step 4: Add the device](#step-4-add-the-device)
- [Entities](#entities)
- [Update speed and realtime reporting](#update-speed-and-realtime-reporting)
- [Temperature filter](#temperature-filter)
- [Repairs](#repairs)
- [Recorder and logbook](#recorder-and-logbook)
- [Privacy and security](#privacy-and-security)
- [HomeKit](#homekit)
- [Troubleshooting](#troubleshooting)
- [FAQ](#faq)
- [Development](#development)
- [Credits](#credits)
- [Disclaimer](#disclaimer)
- [License](#license)

---

## Why this integration

The Air Monitor Lite can reach Home Assistant in several ways, and each has a catch:

| Route | Catch |
|---|---|
| **HomeKit Controller** | Users report Wi-Fi drop-outs after a few days. Every sensor becomes a separate device. No settings. |
| **Core `qingping` (Bluetooth)** | Read-only, depends on BLE advertisements and a nearby adapter or proxy. No settings, no realtime control. |
| **Qingping cloud API** | Your readings go through Qingping's servers. Polling with a delay. |
| **Hand-written MQTT YAML** | Works, but no device registry, no settings, no availability, no acks: the device stops sending without type-11/18 answers. |

This integration talks to the monitor **directly over your local MQTT broker** using Qingping's
"Private Access" (self-built MQTT) feature. Set up over Bluetooth, the device never needs the internet.

## How it works

```mermaid
sequenceDiagram
    participant D as CGDN1
    participant B as MQTT broker (Mosquitto)
    participant H as Home Assistant (qingping_cgdn1)
    D->>B: qingping/<MAC>/up  type 10 (hello, "which sub-devices?")
    B->>H: type 10
    H->>B: qingping/<MAC>/down  type 11 (answer, required)
    H->>B: type 12 request: realtime every N s for 1 h
    loop every N seconds
        D->>B: type 12 sensorData (realtime)
        B->>H: readings → entities
    end
    D->>B: type 17 (history, hourly)
    H->>B: type 18 ack
    D->>B: type 13 (device info, every minute)
    H->>B: type 28 query / type 17 write settings
    D->>B: type 28 current settings (verification)
```

Details are in [docs/PROTOCOL.md](docs/PROTOCOL.md).

## Requirements

- Home Assistant **2026.2** or newer (tested on 2026.2 and 2026.11).
- The **MQTT** integration and a broker. The official Mosquitto add-on is fine.
- A Qingping Air Monitor Lite **CGDN1** with stock firmware 4.x (tested with 4.8.5), on 2.4 GHz Wi-Fi.
- Once, for the setup, **one** of:
  - Bluetooth in Home Assistant: a local adapter or an ESPHome Bluetooth proxy with active connections
    near the monitor (recommended);
  - a PC with Bluetooth (Windows 11 app, or the command-line tool on Windows, macOS or Linux);
  - a Qingping account for the developer portal (alternative, uses the Qingping cloud).

## Step 1: Prepare the MQTT broker

Give the monitors their **own broker user** with the minimum rights:

| Who | Topic | Right |
|---|---|---|
| monitor user (e.g. `qingping`) | `qingping/+/up` | write |
| monitor user | `qingping/+/down` | read |
| Home Assistant user | `qingping/#` | read + write |
| **everybody else** | `qingping/+/down` | **no write** |

> [!WARNING]
> The stock firmware accepts a firmware-update command (type 23) on the down topic and **does not verify
> signatures**. Anyone who can write to `qingping/<MAC>/down` can replace the firmware. Keep write access
> to the down topics limited to Home Assistant, and never expose the broker to the internet.

For the Mosquitto add-on, see [`examples/mosquitto/`](examples/mosquitto/) for a ready-to-adapt ACL
and the add-on `customize` options.

## Step 2: Install the integration

### HACS (custom repository)

1. Click **Open in HACS** at the top of this page, or: HACS → ⋮ → **Custom repositories** → add
   `https://github.com/GruttePier013/mqtt_qingping_air_monitor`, category *Integration*.
2. Search for **QingPing CGDN1** → *Download*.
3. Restart Home Assistant.

### Manual

Download `qingping_cgdn1.zip` from the [latest release](https://github.com/GruttePier013/mqtt_qingping_air_monitor/releases/latest),
unzip it into `<config>/custom_components/qingping_cgdn1/` and restart Home Assistant.

## Step 3: Point the monitor at your broker

> [!TIP]
> **Already publishing to this broker**, for example after moving to a new Home Assistant instance with the same
> broker? Skip this step: go to [step 4](#step-4-add-the-device). **On your Wi-Fi, but still set to an old
> broker?** Use *push new MQTT settings* below; you don't need the Wi-Fi password.

The monitor has to learn your Wi-Fi network and broker once. Except for a try at pushing only
new MQTT settings, this needs the monitor in **pairing mode**: hold the top bar about 8 s until the large Wi-Fi icon appears.

### Recommended: over Bluetooth, no cloud

The integration and the setup app talk to the monitor directly over Bluetooth. You need **no Qingping
account, no app and no internet**; your Wi-Fi and broker passwords never leave your network.

**From Home Assistant** (easiest, needs a Bluetooth adapter or an ESPHome Bluetooth proxy with active
connections near the monitor):

1. *Settings → Devices & services → Discovered → QingPing (MQTT) …* → *Add*. The monitor is discovered in and
   outside pairing mode.
2. Choose:
   - **Already on my Wi-Fi: push new MQTT settings** to change only the broker. This is first tried without
     pairing mode. If the monitor refuses or stays silent, put it in pairing mode and choose *Write again*.
   - **Reset Wi-Fi and MQTT settings all together** for a new or reset monitor, or another Wi-Fi network. Put
     the monitor in pairing mode first.
3. Enter the broker **LAN IP**, port and the monitor's MQTT user from step 1 (the host is prefilled from your
   MQTT integration), and for a full reset also the Wi-Fi network.
4. The integration writes the settings over BLE, waits until the monitor publishes on
   `qingping/<MAC>/up`, and adds it. Done: you can skip step 4.

The passwords are only used during the flow: they are not stored in the config entry and not logged.
This is deliberately a config flow and **not an action**: action data is fired as a `call_service`
event, which the recorder stores, so a password in an action would end up in plain text in the
database and in automation traces.

**From a PC** (when Home Assistant has no Bluetooth near the monitor): the
[setup app and command-line tool](tools/qingping-provision/README.md) use the same protocol code.

- **Windows 11 app:** download `QingpingProvision.exe` from the
  [releases](https://github.com/GruttePier013/mqtt_qingping_air_monitor/releases) (no Python needed), or
  run `start_gui.bat` from the repository. Scan, pick the monitor, enter Wi-Fi and broker, **Write to monitor**.
  It checks the Bluetooth state, explains what went wrong, and ends with a checklist.
- **Command line** (Windows, macOS, Linux):

  ```text
  pip install -r tools/qingping-provision/requirements.txt
  python tools/qingping-provision/qingping_provision.py scan
  python tools/qingping-provision/qingping_provision.py provision --address 7C:C2:94:00:BE:F1 \
      --ssid MyIoTNetwork --mqtt-host 192.168.1.10 --mqtt-user qingping
  ```

The Wi-Fi MAC used in the topics is the **Bluetooth MAC minus 2** (confirmed on the CGDN1); all tools
derive it automatically.

<details>
<summary>Original Linux tool</summary>

[`tools/qingping-ble-setup`](tools/qingping-ble-setup/README.md) holds
[bitrate16/qingping](https://github.com/bitrate16/qingping) (AGPL-3.0, unmodified), the
reverse-engineering work this setup is based on. It needs Linux with `gatttool`.

</details>

### Alternative: Qingping developer portal

Use this if you can't use Bluetooth. The portal sends the configuration through Qingping's cloud, so
**Qingping stores your broker address and the monitor's MQTT user and password**, and the monitor needs
internet during the setup.

1. Add the monitor to the **Qingping+** or **Qingping IoT** app once, so it is linked to your account.
2. Log in with the same account at <https://developer.qingping.co> (use a desktop browser).
3. **Private Access Config → Configurations → Add configuration**:
   - Device model: *Qingping Air Monitor Lite*
   - Private type: **Self-built MQTT**
   - Host / port: your broker's **LAN** IP and port (e.g. `1883`)
   - User name / password: the monitor's MQTT user from step 1
   - Up topic: `qingping/{mac}/up`, down topic: `qingping/{mac}/down`
4. **Push configuration** → link the configuration to your device.
5. Put the monitor in pairing mode and set up Wi-Fi again in the app. The monitor fetches the MQTT
   config and starts publishing.
6. Recommended: block the monitor's internet access afterwards (see [PRIVACY.md](docs/PRIVACY.md)).

## Step 4: Add the device

Check that messages arrive first: **Settings → Devices & services → MQTT → Configure → Listen to a
topic** → `qingping/#`. You should see a type 13 message about every minute.

- **Automatic:** publishing monitors appear under **Settings → Devices & services → Discovered**. Click
  *Add* and give it a name.
- **Manual:** *Add integration* → **QingPing CGDN1**. The flow listens on MQTT for 10 seconds and offers
  the monitors it hears. Otherwise, enter the 12-character MAC address used in the topic.

Each monitor is a separate config entry. The realtime **update interval** is the *Update interval*
number entity on the device page (5–120 s, default 15 s).

## Entities

Entity IDs are `<domain>.<device_name>_<key>`. Names are translated (English/Dutch).

### Measurements

| Entity | Unit | Notes |
|---|---|---|
| Temperature | °C | **Filtered** (see [Temperature filter](#temperature-filter)) |
| Temperature unfiltered | °C | Raw device value, *disabled by default* |
| Humidity | % | |
| CO2 | ppm | entity ID `…_carbon_dioxide` |
| PM25 / PM10 | µg/m³ | |
| Battery | % | Diagnostic, updated at most hourly |

### Diagnostics

| Entity | Description |
|---|---|
| Status | `realtime` (realtime reports arrive) / `online` (messages, but no realtime) / `offline` (5 min without any message). Attributes: `last_report`, `report_type`, `report_type_code`, `expected_every_s`, `device_timestamp`. Its `last_reported` is the exact time of the last message |
| Battery state | `discharging` / `charging` / `full` |
| Firmware, MAC address | Also written to the device registry |
| WiFi signal | RSSI in dBm (SSID/BSSID deliberately **not** exposed) |
| Sensor status | `OK` or `Fault: co2, pm25 …` from the per-sensor status flags |
| CO2 calibration state | As reported by the device |
| Extra data | Count of undocumented fields; the fields themselves are attributes (not recorded) |

### Configuration (written to the device)

| Entity | Range | Device key |
|---|---|---|
| Temperature offset | −10 … +10 °C | `temperature_offset` (×100) |
| Temperature offset % | −10 … +10 % | `temperature_zoom` (×10) |
| Humidity offset | −20 … +20 % | `humidity_offset` (×10) |
| CO2 offset | −500 … +500 ppm | `co2_offset` |
| CO2 offset % | −50 … +50 % | `co2_zoom` (×10) |
| PM2.5 / PM10 offset | −500 … +500 µg/m³ | `pm25_offset`, `pm10_offset` |
| Auto power-off | 0–60 min (battery only, 0 = never) | `power_off_time` |
| Screen off after | 0–600 s ¹ | `display_off_time` |
| Screensaver delay | 0–600 s | `auto_slideing_time` |
| Timezone | −12 … +14 h, slider, step 1 h (auto-managed, DST aware) | `timezone` (×10) |
| PM / CO2 sampling interval | raw value ², *disabled by default* | `pm_sampling_interval`, `co2_sampling_interval` |
| Screen mode | rotating / current / time + rotating / time + current | `screensaver_type` |
| Display temperature unit | °C / °F | `temperature_unit` |
| Clock format | 24h / 12h | `is_12_hour_mode` |
| CO2 automatic calibration | on/off | `co2_asc` |
| Night mode start / end | time | `night_mode_start_time`, `night_mode_end_time` (minutes) |
| Update interval | 5–120 s, slider, step 5 s | integration-side (realtime interval) |
| Temperature step correction | −5 … +5 °C | integration-side correction (restored after restart) |

¹ Qingping itself has called `display_off_time` "useless" and it has no visible effect on recent firmware.
² The unit of the sampling intervals is undocumented for the CGDN1.

## Update speed and realtime reporting

By default the CGDN1 reports every 15 minutes. The integration:

1. Asks for **realtime** reports (type 12) at your *update interval* (default 15 s) for one hour, and
   re-arms that request every 55 minutes. A watchdog re-arms it sooner if realtime data stops.
2. Sets the device's own history `report_interval` and `collect_interval` to one hour, so the stored
   history (type 17) is uploaded rarely and quickly acknowledged.
3. Ignores stale history entries (older than 2 minutes) for the live state.

Lower intervals mean more Wi-Fi traffic and a little more self-heating of the device.

## Temperature filter

The CGDN1 corrects its temperature for internal heating (screen, Wi-Fi, charging). When that
compensation switches, the reported temperature **jumps** by one or more degrees within seconds,
which is physically impossible in a room. The filter has three layers:

1. **Step correction**: a change of ≥ 1.0 °C between two samples less than 120 s apart (device clock)
   is a *candidate*. While it is verified the output stays at the old level.
   - Back at the old level (within 0.4 °C) before it is confirmed: a transient, ignored. No repair.
   - Relaxing back towards the old level (below 75 % of the jump): a self-heating transient. It is
     **never corrected**; the old level is held until the reading is back (within 0.2 °C, or flat within
     0.4 °C for 10 min), at most 2 h, then the raw value is released uncorrected.
   - Flat at the new level for 2 min (spread ≤ 0.2 °C, no drift back): a real step. It is absorbed into a
     *correction* (max ±5 °C) and a repair issue is raised. A drop gives a positive correction, a rise a
     negative one.
   - A jump back to a level that was stable for ≥ 15 min in the last 6 h (after a slow drift): the device
     recovered, so the jump is not corrected.
   - A correction is **provisional**. It is removed when the raw value relaxes back within 2 h (the old
     level is then held as above), when it is back at least halfway to the old level for 10 min, and it
     expires after 6 h unless you keep it in the repair. The correction, its state and the 6 h level
     history survive a restart.
   - Duplicate or out-of-order samples (e.g. history after realtime) are not compared.
2. **Outlier removal**: a sample more than 0.5 °C away from the median of the last 6 samples is dropped.
3. **Low-pass** with a time constant of about 4 samples.

The **Temperature unfiltered** sensor (disabled by default) always shows the raw value. The repair asks
which level is right: *the old level is correct* keeps the correction (no expiry), *the new level is
correct* sets it to 0. The *Temperature step correction* number can also be set by hand (no expiry).

## Repairs

| Issue | When | Clears |
|---|---|---|
| **Offline** | No message for > 5 min (also for a device that was never seen) | automatically on the next message |
| **Sensor fault** | A sensor reports a non-zero status | automatically when all report OK |
| **Temperature step corrected** | A jump stayed flat for 2 min and was corrected | automatically when the device returns (also gradually) or after 6 h; or choose keep / reset |

Every issue starts with a link to the device page, and uses the device name as shown in Home Assistant
(a name you gave the device or the integration entry, otherwise the name from setup).

All issues of a device are removed when its config entry is deleted.

## Recorder and logbook

- Diagnostic sensors that change rarely (battery) are throttled to hourly, and
  *Extra data* to 5 minutes.
- Bulky attributes (Wi-Fi details, sensor flags, extra fields) are marked **unrecorded**.
- **Last message without logbook noise.** There is no separate "Last seen" sensor (a timestamp that
  changes on every message is a logbook entry per message, and `logbook: exclude` does **not** apply on
  the device page). Instead the **Status** sensor:
  - only changes state on a real transition (`realtime` / `online` / `offline`);
  - rewrites its `last_report` attribute at most once a minute (not recorded);
  - is re-reported on every message, so Home Assistant updates `last_reported`: no event, no logbook
    entry, no new database row.

  Show the last message time in a dashboard with a Markdown card:

```yaml
type: markdown
content: >-
  Last message: {{ relative_time(states.sensor.woonkamer_status.last_reported) }} ago
```

A full example that records only temperature, humidity and CO₂ is in
[`examples/recorder.yaml`](examples/recorder.yaml).

## Privacy and security

Short version, with the full analysis in [docs/PRIVACY.md](docs/PRIVACY.md):

- **At runtime nothing leaves your LAN.** The integration only talks to your broker.
- **Bluetooth setup** keeps everything local. The **developer portal** stores your broker address and the
  monitor's MQTT credentials at Qingping.
- The **device** contacts Qingping/Xiaomi endpoints while it has internet: firmware checks, weather by
  public-IP location, and pairing status. Block its internet after setup and answer its DNS lookups
  locally to avoid a DNS storm.
- The device's MQTT is **plain TCP**. Keep it on a trusted or IoT VLAN.
- Type 13 contains your **SSID, router BSSID and a HomeKit salt**. This integration drops them on
  arrival: they are not in entities, attributes, the database or diagnostics.
- **Firmware updates over MQTT are unsigned.** Restrict write access to the down topics (see step 1).

## HomeKit

HomeKit is **not a switch** on this device: it is a different pairing route. The monitor is set up
either through the Apple Home app / HomeKit Controller, or through the Qingping apps or MQTT
provisioning. Neither the developer portal, MQTT nor the BLE tool can enable HomeKit. To move back to
HomeKit, reset the network settings (hold the top bar ~8 s) and add the device in the Home app with
the code on the device.

## Troubleshooting

| Symptom | Check |
|---|---|
| Monitor not found over Bluetooth | Is it in pairing mode (large Wi-Fi icon)? Pairing mode ends after a few minutes. For an ESPHome proxy, *active connections* must be on. |
| *No message from the monitor yet* after pushing new MQTT settings | Put the monitor in pairing mode and write again. If it lost its Wi-Fi connection, reset Wi-Fi and MQTT together. |
| Nothing under *Discovered* after setup | Listen to `qingping/#` in the MQTT settings. No messages means the broker address, user or ACL is wrong, or the device has no Wi-Fi (2.4 GHz only). The Mosquitto log shows `not authorised` for a wrong user or password. |
| Messages arrive but entities stay *unavailable* | The device waits for the type-11 answer. Check that the HA MQTT user may **write** `qingping/+/down`. |
| Updates only every 15 min | The realtime request is not arriving: same ACL check. The *Status* shows `online` instead of `realtime`; see its `report_type` attribute and the debug log. |
| Settings don't stick | Open diagnostics: `settings.raw` shows what the device reported last. Some keys (`display_off_time`) are ignored by the firmware. |
| Wrong clock | The timezone is managed automatically. Make sure the HA timezone is right. |
| Offline repair after a restart | Normal until the first message. It clears itself. |
| Temperature jumps | The filter handles them; compare with *Temperature unfiltered*. See [Temperature filter](#temperature-filter). |

Debug logging:

```yaml
logger:
  logs:
    custom_components.qingping_cgdn1: debug
```

Download the **diagnostics** (Settings → Devices → your monitor → ⋮ → *Download diagnostics*; secrets and
Wi-Fi identifiers are removed) and open an
[issue](https://github.com/GruttePier013/mqtt_qingping_air_monitor/issues).

## FAQ

**Do I need a Qingping account?**
No, not with the Bluetooth setup. Only the developer portal needs one.

**Does it work with the CGS1 / CGS2 / CGP22C?**
Not yet. The CGS1 and CGS2 use the same JSON protocol with extra fields (tVOC, noise), so support is
feasible. The CGP22C uses a binary protocol. Pull requests are welcome.

**Can I use MQTT over TLS, or HTTPS push?**
Not locally. The Bluetooth setup protocol only carries `host port username password`, with no TLS
flag, and nothing points to TLS support for self-built MQTT on the CGDN1. Qingping's HTTPS data
push runs from **their cloud** to your server, so it doesn't keep data local. Isolate the monitors on an
IoT VLAN instead (see [PRIVACY.md](docs/PRIVACY.md)).

**Why a config flow and not an action for Bluetooth setup?**
Action data is stored in the database as a `call_service` event, and would include the Wi-Fi and MQTT passwords.

**Can I turn off the LED or Bluetooth?**
There is no MQTT setting for either. The device only exposes LED *thresholds*, and there is no
BLE-related key in its settings.

**Is there a CO₂ calibration button?**
Only the automatic calibration (ASC) switch is exposed. A forced calibration command has not been
confirmed for this firmware.

**Qingping is building an official integration. Why this one?**
Their `qingpingiot` integration was not in Home Assistant core at the time of writing. This one focuses
on the CGDN1: local Bluetooth setup, the temperature filter, write verification, repairs and privacy redaction.

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements_test.txt
pytest
```

GitHub Actions run on every push and pull request: hassfest, the HACS validation and the test suite.
Changes to the setup tool also build the Windows app.

### Releasing

1. Raise `version` in `custom_components/qingping_cgdn1/manifest.json`.
2. Rename `## Unreleased` in `CHANGELOG.md` to `## <version>` (or add that section).
3. Push to `main`, then run **Actions → Make release → Run workflow**.

The workflow runs the tests, creates tag `v<version>` and a release with the changelog section as text,
and attaches `qingping_cgdn1.zip` (what HACS installs), its `.sha256` checksum and `QingpingProvision.exe`
(the Windows setup app). A release published by hand in the GitHub web interface gets the ZIP and checksum
from *Release assets*; run that workflow by hand to add them to an older release.

Repository layout:

```
custom_components/qingping_cgdn1/   the integration (MIT)
tests/                              pytest suite
docs/                               protocol, privacy, Dutch guide
examples/                           Mosquitto ACL, recorder/logbook, automation
tools/qingping-provision/           Bluetooth setup: Windows 11 app and CLI (Windows/macOS/Linux, MIT)
tools/qingping-ble-setup/           original Linux BLE tool (bitrate16, AGPL-3.0, unmodified)
.github/workflows/                  validation, tests, one-click release, Windows app build
```

## Credits

- [mash2k3/qingping_cgs1](https://github.com/mash2k3/qingping_cgs1) (MIT): the original code base this integration grew from.
- [titovskiy/qingping_air_monitor_lite_CGDN1](https://github.com/titovskiy/qingping_air_monitor_lite_CGDN1): CGDN1 fork.
- [GreyEarl/qingping-air-monitor-mqtt](https://github.com/GreyEarl/qingping-air-monitor-mqtt): Private Access instructions.
- Kevin6872/qingping-air-monitor-lite: ideas for verified settings writes and device value scaling (no code copied).
- [bitrate16/qingping](https://github.com/bitrate16/qingping): BLE provisioning protocol and tool.
- [nemethhh/esphome-qingping-cgdn1](https://github.com/nemethhh/esphome-qingping-cgdn1): stock firmware analysis (OTA over MQTT).

## Disclaimer

This is an unofficial, community-made integration. It is not affiliated with or endorsed by Qingping
Technology (Beijing) Co., Ltd. "Qingping" is a trademark of its owner. The integration icon shows the
Qingping Air Monitor Lite product and is used only to identify the supported device; all rights to that
image remain with Qingping. The integration comes without any warranty.

## License

- Integration, tests, docs and examples: **MIT** (see [LICENSE](LICENSE)).
- `tools/qingping-provision/` and `custom_components/qingping_cgdn1/ble_provision.py`: **MIT**, an independent
  implementation of the documented setup protocol.
- Third-party notices (AGPL tool, product image): [NOTICE.md](NOTICE.md).
- `tools/qingping-ble-setup/`: **AGPL-3.0-or-later**, © bitrate16. It is a separate program, shipped
  unmodified for convenience (see its [LICENSE](tools/qingping-ble-setup/LICENSE) and
  [UPSTREAM.md](tools/qingping-ble-setup/UPSTREAM.md)). The integration does not import it.
