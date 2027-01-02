# Session 10 · DS-02 · LineFX / VisionFX live production performance

This patch updates **only Session 10** and adds one narrow shared CameraService reservation check to prevent simultaneous AIPA camera ownership. No Git operations, no GPIO/motor/flap commands, no database credential changes, no modification of Session 6 MQTT or Session 8 MySQL. The existing dashboard catalog remains unchanged. Sessions 1–9 and 11–12 remain installed as-is. This package includes the verified ITI box model, but no test images, private credentials, production readings or fabricated live frames.

## Findings from supplied archives

Reviewed `aipa-pi-dashboard-main(main).zip` and `aipa_session10_camera_pi.zip`:
- Original shared camera service opens OpenCV camera index directly; the old Session 10 opened its own separate capture and only checked the other page once. A later concurrent camera start could still cause a conflict. The old code only exposed a general open failure, no Pi CSI adapter, and no distinction between wrong video node, busy device or no frames.
- The previous outline geometry mode could label a contour PASS/REJECT without a quality model. That logic and UI are removed. The old model loader also accepted a generic AIPA_MODEL_PATH fallback, and a missing model could prevent a run from starting.
- The supplied source contains eight active labeled images and eight YOLO annotation text files (four good/four damaged), across parts_dataset, parts_dataset_1 and parts_dataset_2. Images opened successfully at 640×480. Two are hand-held/off-conveyor views; several others depict the same or similar box on the belt. Class directories include good_part, damaged_part, good_class, damaged_class; these are dataset folder names, not proof of a trained model's class names. The eight active images are insufficient to establish production accuracy. A discarded image in review_trash and existing archived exports are not used as training.
- The AIPA repository did not contain quality weights. The ITI Session 11/12 source project includes the 196,656-byte `models/session10_box_model.tflite` model; this update packages that exact file after verifying its SHA-256. The generic COCO YOLO weights are not used for quality.
- The actual Pi's flask.log, camera list, running processes, model files and MQTT topic documentation were not included. The software findings above are confirmed in source; the cause of the actual camera failure cannot be confirmed without Pi diagnostics. No hardware testing was performed here.

## Install on Raspberry Pi

Stop any recording in Sessions 6 and 10, save open work, then stop the running AIPA Flask process using its existing launcher/terminal (Ctrl+C in the terminal that started it). Do not kill an unrelated process on port 8101. Ensure this is the correct AIPA app directory. Put this ZIP in /home/edgeai/Downloads.

```bash
cd /home/edgeai/Downloads
unzip -o aipa_session10_iti_session11_pi.zip -d aipa_session10_verified
bash aipa_session10_verified/install_session10_verified.sh /home/edgeai/Downloads/AIPA/session_01
```

The installer uses the existing app .venv; no sudo, apt, automatic package downloads or system settings. It checks required existing Flask, CV2, NumPy, Pillow and paho-mqtt. It reports when a TFLite interpreter must be installed. It patches the existing app Blueprint and dashboard route map only if missing, adds the narrow shared camera lease, and backs up **every changed existing file** outside the app under `/home/edgeai/Downloads/AIPA/.aipa_session_backups/session_01/<timestamp>/` (manifest.json lists existing and new files). It does not delete/reset files. Existing Session 10 test code is replaced by the updated tests. It refuses unfamiliar integration structures and route conflicts and reports the exact error. An identical second installation makes no file changes. If your original app does not have Sessions 7–9/11–12, this patch does not install them.

**Restart** with the same environment and launcher used in your lab. For the supplied project the normal Flask entrypoint is:

```bash
cd /home/edgeai/Downloads/AIPA/session_01
.venv/bin/python -m flask --app app routes
.venv/bin/python app.py
```

Open http://127.0.0.1:8101/session/10 (or the existing dashboard card). Use the existing launcher only after prior recordings have stopped. For a foreground log capture instead use `.venv/bin/python app.py 2>&1 | tee -a flask.log`. If launched in another terminal use that terminal's Ctrl+C before restarting. The app must use one Flask process (threads allowed); do not use multiple workers or Flask debug reloader because camera ownership/run state is process-local.

## Real camera and run workflow

1. Select USB/V4L2 for an overhead USB camera or CSI/Picamera2 for a Pi ribbon camera. Scan video nodes and enter the camera's real index. The list may include metadata/codec nodes; they are not usable capture cameras. CSI numbering is libcamera's list, not /dev/videoN. Open preview. A busy AIPA shared camera must be stopped on the existing page first. Session 10 never steals it; when Session 10 owns it, the original camera start is blocked until release. Other independent programs/processes must also be closed manually.
2. Adjust belt region percentages, belt direction, entry/count gate positions, foreground threshold and minimum area. Keep the region on the belt and off fixed surrounding objects. Apply setup. On safely stationary empty belt, capture the actual empty reference. Any changed settings or camera loss invalidate it.
3. Place one box in the camera view at a time, matching the ITI Session 11/12 model setup, and use approved physical controls only. Start Run A. Track labels are shown on the camera and in the active track table. Count occurs only for an upstream-observed track crossing both gates in the chosen direction. Stopping the run saves events and releases the run (preview remains until Close Camera). Close camera before using another page; Back to Dashboard offers to stop/release. A frame loss stops the run conservatively; recalibrate/restart once recovered.
4. Run B at a different physically set speed; compare the two completed runs at comparable durations/conditions. Set measured gate separation if you want a camera part-transit estimate (metres/second); this is a part speed estimate, not verified belt speed. Belt speed remains unavailable unless actual controller telemetry is configured.
5. Stop the run; choose recorded run, download CSV and ZIP chart pack. Saved runs are in `exports/session10_verified/runs.sqlite3`. Legacy `exports/session10_camera/`, `exports/session10/`, and previous database/export files are not altered or relabeled. New records use explicit PERFECT/DAMAGED/UNKNOWN, and duplicate run+track keys cannot create extra events. History of earlier sessions is not merged into these Session 11-model results.

Counting limitations: fixed overhead camera, good lighting and separated boxes are required. Background subtraction tracks foreground shapes, not semantic proof of a box. Shadows, hands, two touching boxes, occlusions, lighting changes, motion blur, high speed or low frame rate may cause missed/merged tracks. Ambiguous/overlapping or reacquired tracks are marked Unknown. A track counted once stays counted while tracked; if a box leaves and re-enters upstream it is a new passage, not a permanently identified physical item. A merged contour may hide two boxes and cannot reliably be counted as two without better detection. Validate against actual hand-counted batches at both speeds before relying on count accuracy. The inference loop limits work per frame on the Pi; high-speed cases may remain Unknown. No inferred speed is used to control equipment.

## ITI Session 11 / Session 12 Perfect-Damaged model

This update uses the actual `session10_box_model.tflite` file from `Suki_Lab_Dashboard/models`, the same FP32 model selected by the ITI Session 11 conveyor acceptance code and Session 12 damage inspection. Its verified SHA-256 is `1cc3d74555de12d07beeb362012fb999265ec85264f7e6ed60b758586eb86b29`. Its input is RGB float32, resized with the Session 11 48 × 36 preprocessing. Output index 1 is the Perfect score. The ITI rule is kept exactly: confidence is the larger class score, scores below 0.80 are Uncertain, otherwise a Perfect score at least 0.5 is Perfect and below 0.5 is Damaged.

The AIPA adapter runs the same full-camera-frame preprocessing and classifier for each tracked box. To preserve the model input used in ITI, only one box may be in view at a time. Multiple simultaneous boxes stay Unknown. Each box is counted once after crossing the two configured gates. Its stored event contains the prediction, Perfect score/confidence, inference reason and box coordinates. The page displays Perfect, Damaged and Unknown totals. There is no saved photo dataset or user-created reference library in this workflow.

The classifier does not actuate a reject flap or send Session 11/12 ESP32 commands. It records camera-based predictions only. False decisions are possible, especially when lighting, camera distance, belt background or box appearance differs from the model's training setup. Compare predictions with separately held-out, physically verified boxes before using the totals as production quality figures. Hidden or subtle defects may not be visible to the camera. Unknown stays separate from both labels.

### TFLite runtime

The installer checks for `ai_edge_litert`, `tflite_runtime` or TensorFlow Lite in the existing project `.venv`. If none is available, install the included optional runtime requirement after the package installer:

```bash
cd /home/edgeai/Downloads/AIPA/session_01
.venv/bin/python -m pip install -r requirements-session10-model.txt
```

Then restart Flask, open Session 10, click **Load included ITI box model**, and capture the empty-belt reference. Start the run only when the model is shown as loaded. On the Raspberry Pi's 64-bit Python 3.13 setup, PyPI lists an ARM64 `ai-edge-litert` wheel. If pip reports no compatible wheel, use an already installed supported TFLite runtime in that same `.venv`.
## Optional actual LineFX MQTT (read-only)

Leave disconnected if firmware topic/unit information is unavailable. Confirm broker, exact speed/count/reject topics, JSON fields or scalar numeric payloads, and actual speed units with LineFX team. Enter them in telemetry form and confirm. Optional credentials via SESSION10_MQTT_USERNAME / SESSION10_MQTT_PASSWORD / SESSION10_MQTT_TLS=1 in the existing launch environment; do not put credentials in code. This subscriber has an independent client ID, never publishes, ignores retained and stale values, and does not use controller counts to change camera totals. Session 6 MQTT remains untouched. Charts show reported speed separately from measured part transit. No topic or unit is guessed.

## Evidence

CSV contains UTC timestamp, track ID, quality, actual model reason/confidence if available, transit time/estimate and bounding box. ZIP also contains raw telemetry, minute/hour aggregates, run metadata and model SHA/threshold, A/B comparison, seven standalone charts with titles/axes/captions. Damage percentage for all parts is unavailable if any quality is Unknown in that interval. Known damaged counts are not an estimate of total rejects. Data gaps are not fabricated. Model latency and camera interruption can reduce observations.

## Pi troubleshooting

Use only diagnostics while hardware is in a safe lab state:
```bash
cd /home/edgeai/Downloads/AIPA/session_01
tail -n 120 flask.log
ls -l /dev/video*
command -v v4l2-ctl && v4l2-ctl --list-devices
command -v rpicam-hello && rpicam-hello --list-cameras
# Identify camera owners without terminating anything:
fuser -v /dev/video0
.venv/bin/python -c 'import cv2; print(cv2.__version__)'
.venv/bin/python -c 'import picamera2; print("Picamera2 available")'
```
- Busy: Stop the existing AIPA preview. Close another VisionFX or camera process normally. Retry only after release; do not force kill unknown processes.
- Unsupported/wrong node: choose the correct capture /dev/videoN. CSI needs compatible Pi camera/libcamera/Picamera2 in the existing environment. The installer does not change system camera configuration. If the current .venv cannot import Picamera2, ask your administrator to make the approved Pi camera runtime visible in that environment.
- No frames: check camera cable, supported format, power and correct node; choose correct backend. Close and retry. If driver read is blocked the page reports release pending, not falsely released. Restart the app only after safe shutdown if needed.
- Invisible boxes: check camera angle, empty calibration, threshold and ROI; place spaced boxes through both gates. Test at low speed first.
- Unknown quality: confirm the model is loaded, keep one box in the camera view at a time, and use the same camera angle, distance and lighting as the ITI setup. Low-confidence or overlapping boxes intentionally remain Unknown.
- Installer failure: review printed traceback and manifest. Restore changed existing files from backup if necessary after stopping the app; use manifest to distinguish new files. Do not delete exports, database, .env or unrelated files. If post-install verification fails, original files remain in backup.

## Automated checks and remaining hardware verification

Run only the Session 10 tests:
```bash
cd /home/edgeai/Downloads/AIPA/session_01
.venv/bin/python -m unittest discover -s tests -p 'test_session10_camera.py' -v
.venv/bin/python -m flask --app app routes
node --check static/session10.js  # if Node is already installed
```
Mocked frame/model tests never insert test readings into real exports; test DBs use temporary directories. Actual Pi camera, live accuracy at both speeds, Session 11 model classification accuracy, and controller MQTT units/topics require lab verification.

### Package QA result (automated, development environment)

- The installer runs a Flask route/template smoke check after installation. The package includes unit tests for the camera, run records and Session 11 TFLite adapter. Run the documented Session 10 test command on the Pi to verify against the installed virtual environment.
- Python syntax compilation passed in the build environment. Full Flask integration tests were not run here because Flask is absent from the available Windows Python environment.
- Installer tested against the original supplied archive and a disposable copy with Sessions 7–12 installed. Existing route methods/endpoints preserved; dashboard and Sessions 6–12 all rendered HTTP 200 on the integrated copy. Re-running the same installer made no changes. Compared pre-existing file bytes and verified exact originals in the first backup; unrelated project files were unchanged.
- Hardware acceptance still pending: actual Pi camera and FPS, belt tracking at two speeds, included TFLite runtime and actual box-classification accuracy, confirmed MQTT topics/units. These are not part of the automated test result.
