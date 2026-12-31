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

## Session 6 SenseFX MQTT, recorder and log cleaner

Session 6 offers the MQTT dashboard at `/session/6` and USB-serial/local-bridge
recording with CSV cleaning at `/session/6/recorder`. Install dependencies with
`python -m pip install -r requirements.txt`.

Before connecting SenseFX, confirm the controller's baud rate, message format,
sensor ranges and sampling interval with the hardware or firmware team. The
serial recorder does not send controller commands or generate production
readings. The ESP32-S3 firmware and MQTT topic setup are documented in
`firmware/esp32s3_sensefx_mqtt/README.md`.
Recording and cleaning outputs are stored under `datasets/session06/recordings/`
and `exports/session06/`, which are excluded from Git. A single Flask process is
required for recorder state; the app runs threaded with the debug reloader off.
