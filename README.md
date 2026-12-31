# aipa-pi-dashboard

## Session 2 workstation setup

Install the workstation packages in the project virtual environment with
`python -m pip install -r requirements.txt`. This installs the Flask,
OpenCV, NumPy, PySerial, pandas and scikit-learn packages checked by Session 2.

The optional AI model check also needs Ultralytics and a trainer-approved
local `.pt` model. Install the optional package with
`python -m pip install -r requirements-model.txt`, then place the approved
weights at `models/yolo11n.pt` or set `AIPA_MODEL_PATH` to the model file.
Weights are excluded from Git.

Firmware writing and live LineFX controller validation still require the
trainer-approved firmware reference and the connected controller.

## Session 6 SenseFX recorder and log cleaner

Session 6 is available at `/session/6` from the dashboard. It subscribes to
ESP32-S3 MQTT messages, records them as CSV, and cleans uploaded or saved logs.
The firmware starter publishes real ESP32 device-health values for connection
testing. Add the actual SenseFX sensor driver before treating its data as
physical sensor readings. Install dependencies with
`python -m pip install -r requirements.txt`.

Run an MQTT broker on the Raspberry Pi and enter its host, port and topic filter
on the Session 6 page. The default subscription is `aipa/session06/+/logs` and
the default broker is `127.0.0.1:1883`. The ESP32-S3 must publish the configured
JSON or CSV format to that broker. Confirm the actual sensor wiring and payload
with the hardware or firmware team. The recorder only subscribes and does not
publish commands or generate production readings. Recording and cleaning
outputs are stored under `datasets/session06/recordings/` and
`exports/session06/`, which are excluded from Git. A single Flask process is
required for recorder state. The app runs threaded with the debug reloader off.

For a new Pi broker, install Mosquitto, create a broker account, and configure
`/etc/mosquitto/conf.d/aipa-session06.conf` with a LAN listener, anonymous access
disabled, and that account's password file. Restart Mosquitto and keep port 1883
limited to the lab network. Use `127.0.0.1` as the dashboard broker host on the
Pi, and the Pi's LAN IP as `MQTT_HOST` in the ESP32-S3 sketch.
