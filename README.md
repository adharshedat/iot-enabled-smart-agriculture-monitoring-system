# Android Smart Agriculture IoT Simulation (OPPO A6 / Android 16)

This project runs a virtual smart farm on an Android phone using Termux, Python,
Flask and a local Mosquitto MQTT broker. It does not require ESP32 hardware,
physical sensors, relays, a pump, or a computer.

## Features

- Simulated temperature, humidity, soil moisture and light readings.
- Sensor MQTT messages every 5 seconds.
- Automatic virtual irrigation with soil-moisture hysteresis:
  - Pump ON below 30%.
  - Pump OFF at or above 45%.
- Virtual fan control:
  - Fan ON above 32°C.
  - Fan OFF at or below 29°C.
- Virtual grow-light control:
  - Grow light ON below 300 lux.
  - Grow light OFF above 420 lux.
- Automatic and manual modes.
- Mobile-friendly live dashboard with a soil moisture trend.

## 1. Install Termux

Install Termux from the official F-Droid listing:
https://f-droid.org/packages/com.termux/

Avoid mixing Termux and its add-ons from different sources. Open Termux and run:

```bash
pkg update && pkg upgrade -y
pkg install python mosquitto nano -y
```

## 2. Create the project folder

```bash
mkdir -p ~/smart-agriculture
cd ~/smart-agriculture
```

Copy `app.py`, `requirements.txt` and `mosquitto.conf` into this folder.
If you extracted the ZIP in Android's Downloads folder, use your file manager
to copy the three files into `~/smart-agriculture`, or use Termux storage access:

```bash
termux-setup-storage
```

Then, for example, if the ZIP was extracted under Downloads:

```bash
cp ~/storage/downloads/android_smart_agriculture/app.py .
cp ~/storage/downloads/android_smart_agriculture/requirements.txt .
cp ~/storage/downloads/android_smart_agriculture/mosquitto.conf .
```

The exact extracted folder name may differ. Adjust the `cp` path if needed.

## 3. Create and activate a Python virtual environment

```bash
cd ~/smart-agriculture
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

When the environment is active, Termux usually shows `(.venv)` in the prompt.

## 4. Start the MQTT broker

Open a second Termux session (swipe from the left edge and choose New session).
In that second session:

```bash
cd ~/smart-agriculture
mosquitto -c mosquitto.conf -v
```

Keep this session running. It is the local MQTT broker. The configuration
binds only to 127.0.0.1 and is intended for local testing, not internet access.

## 5. Start the simulator and dashboard

Return to the first Termux session:

```bash
cd ~/smart-agriculture
source .venv/bin/activate
python app.py
```

When Flask starts, open Chrome on the same phone and visit:

http://127.0.0.1:5000

The dashboard refreshes every 2 seconds; simulated sensor values update every
5 seconds.

## 6. Test the project

1. Watch soil moisture decrease gradually.
2. When soil moisture falls below 30%, the virtual pump switches ON.
3. Irrigation increases the simulated soil moisture.
4. At 45% or above, the virtual pump switches OFF.
5. Temperature and light changes can switch the virtual fan and grow light.
6. Select Manual mode to test the actuator buttons.
7. Select Automatic mode to return control to the rules.

## MQTT topics

- `smartfarm/android/sensors` — virtual sensor JSON messages.
- `smartfarm/android/control` — virtual pump/fan/grow-light commands.
- `smartfarm/android/status` — application online status.

Example sensor message:

```json
{
  "device_id": "android-virtual-farm",
  "timestamp": "2026-12-21T17:30:00+05:30",
  "temperature": 29.1,
  "humidity": 62.4,
  "soil_moisture": 54.7,
  "light_intensity": 630,
  "rain_detected": false
}
```

## Stop and restart

- Stop Flask/simulator: press `CTRL+C` in its Termux session.
- Stop Mosquitto: press `CTRL+C` in its Termux session.
- Restart later: open Termux, start Mosquitto, then activate `.venv` and run
  `python app.py`.

## Android reliability tips

- Keep both Termux sessions alive while testing.
- In Android Settings, allow Termux to run in the background and set its battery
  usage to Unrestricted / Don't optimize if that option is available.
- Avoid force-stopping Termux.
- Keep the phone charged during long tests.
- If the dashboard stops updating, check that both Termux processes are still
  running and reload the page.

## Troubleshooting

**`Connection refused` / MQTT offline**
- Start Mosquitto first using `mosquitto -c mosquitto.conf -v`.
- Confirm the broker session remains open.
- Restart `python app.py`.

**`No module named flask` or `paho`**
- Activate `.venv` and run `pip install -r requirements.txt`.

**Port 5000 is already in use**
- Close the older Flask session, or change `port=5000` at the bottom of `app.py`
  and open the matching URL.

**Termux says package not found**
- Run `pkg update`; confirm Termux came from F-Droid or the official Termux GitHub
  releases, not an outdated Play Store build.

## Project limitation

This is a virtual software model. It validates MQTT messaging, dashboard display
and automation logic, but it does not measure real field conditions or prove
physical sensor accuracy, pump flow, electrical safety, or hardware reliability.
