# AIPA Pi · Sessions 13, 14 & 15
Integration patch for the existing 26-session AIPA Flask dashboard, not a replacement project. Session numbers follow the supplied catalog. SenseFX is the input kit; no database, motor, GPIO, camera, cloud service, external model downloads or fabricated live data are used.

## Installation (Vishal / integrator)

1. Copy this ZIP into the Pi's Downloads directory. Stop the AIPA app normally when ready to install (and stop any active capture first). Do not change the system Python or reset Git.
2. Confirm the current Flask project and its existing virtual environment are at `/home/edgeai/Downloads/AIPA/session_01`. The project needs Flask, NumPy, pandas, scikit-learn, paho-mqtt and the existing dependencies. scikit-learn provides joblib and threadpoolctl. No new requirement is added. If necessary, install the existing project requirements in its own virtual environment:
   `/home/edgeai/Downloads/AIPA/session_01/.venv/bin/python -m pip install -r /home/edgeai/Downloads/AIPA/session_01/requirements.txt`.
3. Extract and run:

   ```bash
   cd ~/Downloads && unzip -o aipa_sessions13_14_15_pi.zip -d aipa_sessions13_14_15_pi && bash aipa_sessions13_14_15_pi/install_sessions_13_15.sh /home/edgeai/Downloads/AIPA/session_01
   ```

   The installer validates the existing 26-session-style catalog and anchors for the Session 6 blueprint; it preserves existing catalog entries and only adds missing routes. It uses the project's .venv. It copies session-specific files and the shared SenseFX ML modules; it adds Session 11 DS-04 helper modules only if absent, without changing the existing Session 11 page, routes or helpers. Existing incompatible or differently structured projects fail verification rather than guessing. Existing files that differ are backed up outside the project at `../.aipa_session_backups/<project>/<timestamp>/`, with manifest of changed/added files. Running twice is idempotent. No Git commit/push/reset, no credential changes, no data deletion, no sudo. If post-install verification fails, read the exact traceback and restore only the changed existing files from the identified backup as needed before restarting; newly added files are not automatically deleted.
4. Restart the AIPA dashboard using the normal existing launcher. Or, for local testing only when the original server is stopped, run:

   ```bash
   cd /home/edgeai/Downloads/AIPA/session_01
   .venv/bin/python -m flask --app app routes
   .venv/bin/python app.py
   ```

   Open the usual dashboard address (the existing app's port, often 8101), and select 13, 14, 15; routes `/session/13`, `/session/14`, `/session/15`. Each has back-to-dashboard navigation. The application runs within the existing Flask process.

## Data acquisition shared by all three pages

- Connect SenseFX through its existing approved setup. Verify the precise MQTT broker address, topic, payload structure, fitted sensor names, units, device timestamps and actual publishing/sample interval with the hardware team. The attached earlier firmware is not proof of a working sensor stream. No actual topic is assumed. The recorder offers explicit JSON event, readings-object and flat-field adapters. Use only the format that matches the actual firmware. Confirm clock/timezone, broker credentials if required, and units. MQTT is a **read-only subscription**, not commands to hardware.
- The same recorder is shared with the newer Session 11 implementation when its recorder is available; otherwise the suite uses the bundled equivalent recorder. Stop Session 6 capture before starting another recording; it is not edited. Session 6 finished raw logs and Session 11 stopped/failed-but-nonempty raw logs can be registered. Existing Session 11 pages are preserved. If older Session 11 has no DS-04 helpers the missing helper modules from the updated Session 11 package are included.
- Record real values via Start/Stop. Fresh status only indicates recent receipt, not verification of physical conditions. Input rate depends on hardware and MQTT; it cannot be increased by browser configuration. Stop, refresh, and register a separate independent run with the observed reference condition, or select unknown if not recorded. Do not change equipment from this app. Only trainer-approved operating/fault conditions are allowed; use actual supplied fault recordings if unsafe/unavailable.
- Alternative: upload actual CSV logs, one independent acquisition period per registration. Required long-format columns: `time,sensor_name,value` (timestamp, sensor aliases supported), optional `unit`. Timestamp ISO 8601 recommended, offset or timezone specified. Uploads are explicitly operator-supplied/unverified provenance, not claimed as live. No sample or fabricated sensor files are shipped. Reject malformed values and conflicting timestamps; remove exact duplicates, retain originals and rejects. Registered run conditions are immutable reference metadata. Do not relabel or combine separate acquisitions. Dates must be non-overlapping for ML to guard against reuse. Dedicated storage: `datasets/sensefx_ml/`, `exports/session13/`, `exports/session14/`, `exports/session15/`. Existing raw logs remain unchanged.
- Data limits: 32 MiB per run, 64 MiB total normalized selected inputs, up to 60 runs and 20,000 complete feature windows per model. Up to 12 sensors. For 200 readings select a recording long enough to actually contain 200 valid readings of each sensor. Select consistent sensor names and confirmed units across runs.

## Session 13 — ML-02 · Statistics (12 h, exercises 71–72)
Record two sensors in a baseline run, one steady and one changing. Record a later run of the disturbed sensor. Select roles and recordings. The analysis uses the first 200 validated chronological samples of each sensor, not fabricated or interpolated values. The first 20 are displayed for manual mean, median and mode; enter your calculations and check against Python (mean/median tolerance 0.005; modes exact, comma-separated, or "none"). Display all five statistics; population variance/standard deviation (division by N) is explicitly used. If all readings unique, there is no exact mode by convention. Histograms use shared bin edges for before/after comparisons and mark mean/median. After data must occur after baseline, use the same sensor and same units, and include 200 valid samples. Write two observations for each sensor. Export a worksheet, actual selected readings, statistics, histogram bins and standalone statistics Python code. Hand answers are reported honestly, including incorrect answers.
Standalone code from the project: `.venv/bin/python services/session13_statistics.py --input path/to/normalized.csv --sensor ACTUAL_SENSOR_NAME`.

## Session 14 — ML-04 · Clustering (14 h, exercise 74)
Capture independent runs under idle, normal and overload/load conditions using only approved safe operating conditions. Keep reference labels solely for post-fit checking. Select raw runs and matching DS-04 parameters: sensor names, time step, spike handling, short-gap filling, moving-average and feature window. The numerical feature pipeline reuses Session 11 preprocessing; complete windows with adequate measured coverage are retained. Mean, absolute peak, spread (standard deviation and range) are used; standard scaling is fitted for K-means. K=2–6 elbow (inertia) and silhouette are calculated when mathematically valid, with up to 2,500 deterministic sampled points for silhouette. Choose K or use maximum silhouette; three clusters are not guaranteed. Plot two selected features; view cluster typical values in original units and name each cluster. Compare names with reference conditions only after fitting, record mismatches and reasons. The post-fit same-recording agreement is descriptive, not independent prediction accuracy. Evidence includes K evaluation, cluster centres, assignments, names, mismatches, evaluation and trained model (joblib). If no reference labels are known, clustering still works but the comparison step needs confirmed observations.

## Session 15 — ML-06 · Classification (16 h, exercise 76)
Record several independent labelled runs per condition: normal, imbalance, overload or another actual safe fault; supplied actual logs permitted. Minimum three non-overlapping runs per class including normal and at least one fault; more is strongly recommended. Every acquisition stays fully in one split (training, validation, held-out test); no random row split or leakage from fitting across them. Reuse DS-04 features with fixed configuration, per-recording smoothing/resampling. Train Decision Tree and Random Forest on train runs. Display evaluation (accuracy, precision, recall, F1, support and confusion matrix). Identify the largest confused pair from validation baseline winner; if none, report zero confusions. Rank extra candidate features RMS, mean absolute delta and crest factor using training runs only; add one, retrain both classifiers, select by validation macro-F1, then evaluate all candidates on untouched test data. Improvement is not guaranteed. Decision trees do not require feature scaling. Save selected trained model, split table, features, per-fault metrics, confusion matrices and actual test predictions. Model scores are not calibrated safety confidence. Use fresh recording (registered independent run, not any earlier split) or start MQTT capture and test the latest complete feature window; predictions below the selected score threshold are Unknown. This is a training tool, not industrial fault protection. No equipment control or automatic fault creation. Real models are trained locally from recordings; none are supplied with the package. Joblib loading is limited to locally created, checksum-verified model files and matching scikit-learn version; never load externally supplied pickles.

## Files and maintenance
- `services/session13.py`, `session13_statistics.py`, `session14.py`, `session15.py`: Flask routes and numeric workflows.
- `services/sensefx_ml_data.py`, `sensefx_ml_export.py`: shared actual run library, DS-04 feature reuse and evidence export.
- `shared_dependencies/`: fallback Session 11 helpers (only installed if missing).
- `templates/session13.html`, `session14.html`, `session15.html`; shared base/config; matching `static/session13.js`, `session14.js`, `session15.js`; shared JS/CSS.
- `tests/test_sensefx_ml_suite.py`: automated temporary synthetic fixtures (test code only, no fake production streams).
- Minimal integration: `app.py`, `dashboard/app.js`, `.gitignore`; no replacement catalog or requirements.
- Run tests after install: `.venv/bin/python -m unittest discover -s tests -p test_sensefx_ml_suite.py -v`; JS: `for f in static/sensefx_ml.js static/session{13,14,15}.js; do node --check "$f" || exit; done`.

## Troubleshooting
- No samples: check hardware setup, actual topic/payload, credentials, broker connection, selected keys and publishing rate. Use a real saved CSV if connection unavailable. Do not interpret idle/empty UI as zero production or normal health.
- 200 rows not available: increase real recording duration, check timestamp collisions and sensor names.
- Empty feature windows: adjust time step to measured sensor rate; inspect duration, exact names, measured coverage and gap settings. Avoid filling long missing data. Verify units.
- Classification insufficient runs or overlapping dates: record separate runs; do not duplicate/rename input data to satisfy counts.
- Model unavailable/version mismatch: retrain on actual labelled recordings. If fresh prediction has stale data, wait for a new complete window.
- Installation route errors: inspect exact failure and backup, verify correct current catalog/Flask project/environment. Do not overwrite existing sessions manually.
- Actual hardware acquisition and actual machine-state model accuracy must be checked on the Pi with the trainer. Automated tests exercise logical behavior only.

## Build verification
- Installed into clean extracted source archive and into a test copy with existing Sessions 7–12 and the newer Session 11 pipeline. On the latter, each page /session/6 through /session/15 returned HTTP 200 with exactly one route; existing catalog unchanged.
- 14/14 suite tests passed, including statistics and worksheet export, input validation and duplication, K=2–6 evaluation, grouped classifier training, model integrity checks, fresh-run export and mocked live-window inference.
- 25/25 existing Session 11 pipeline and recorder tests passed.
- Four new JavaScript files and integrated dashboard/app.js passed Node syntax checks; installer shell syntax passed. Re-running installer with unchanged package produced no file changes.
- Tests ran in a local test environment, not on actual Raspberry Pi or SenseFX hardware. Real sensor protocol, MQTT connectivity and model performance on actual machine recordings remain to be confirmed.
