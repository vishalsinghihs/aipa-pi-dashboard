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

The VisionFX golden-image check reads a local file and compares its SHA-256
with the trainer-approved reference. Put the image in `golden_images/`, enter
the approved version and checksum in Session 2, and run the check. It does not
flash the device. Firmware writing and live LineFX controller validation still
require the trainer-approved firmware reference and the connected controller.
