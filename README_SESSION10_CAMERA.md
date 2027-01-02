# Session 10 box inspection

Session 10 follows the simple ITI box-inspection flow. The VisionFX camera watches the LineFX belt, the included TFLite model labels each passing box as Perfect or Damaged, and the page updates the two totals and recent results. It does not include production charts, MQTT configuration, manual quality entries, or a reject actuator.

## Run on the Pi

Install the project requirements in the AIPA virtual environment, then restart the dashboard:

```bash
cd /home/edgeai/Downloads/AIPA/session_01
source .venv/bin/activate
python -m pip install -r requirements.txt
./start-dashboard.sh
```

Open Session 10 from the dashboard. Choose USB/VisionFX or CSI camera and camera index, then select **Start inspection**. Keep the camera still and the belt area clear while the page sets its reference. Move one box through the view at a time. Select **Stop** to end the inspection.

The model is `models/session10_box_model.tflite`, shared with the ITI box-inspection practical. The page uses its Perfect/Damaged classification and shows low-confidence results as **Check box**. The count cards include only confident Perfect and Damaged results.

## Camera notes

- USB cameras use V4L2 on Linux. Camera index `0` is the first camera by default.
- CSI cameras require Picamera2 and a working Raspberry Pi camera setup in the project's Python environment.
- Close a camera preview in another AIPA session before starting Session 10.
- Place one box in view at a time and keep the camera and lighting steady.

No reject command is sent to the ESP32-S3. This page only displays the camera classification and counts.
