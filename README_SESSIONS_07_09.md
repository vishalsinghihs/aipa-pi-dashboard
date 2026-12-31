# AIPA Pi dashboard — Sessions 07, 08 and 09

## Source and scope

Built against the supplied `aipa-pi-dashboard-main(main).zip`, not a guessed GitHub checkout. The archive has an existing Flask entrypoint (`app.py`), a 26-entry `dashboard/sessions.json` catalog, a routing map in `dashboard/app.js`, the existing services/templates/static directories, and Session 6's MQTT recorder. Sessions 7–9 are already in the catalog; only the route map needs three destinations. Session 1–6 routes and all other cards remain as before.

Session 6 uses MQTT (default topic filter in the supplied code: `aipa/session06/+/logs`), saves daily CSVs and recording event JSONL under `datasets/session06/recordings/<run-id>/`, and writes cleaner outputs to `exports/session06/<run-id>/`. Neither its code nor its credentials, MQTT settings, firmware, recordings or exports is overwritten. Any unrelated files from the supplied archive (including local keys) are not included in this patch ZIP.

## Install on the Raspberry Pi

Transfer `aipa_sessions_07_09_pi.zip` to `/home/edgeai/Downloads/`. Stop any **active lab recording** using the existing UI and arrange a normal app restart after installation. The installer does not kill Flask, open hardware, start databases or change system configuration.

Run:

```bash
pkg_dir="$(mktemp -d)" && unzip -q /home/edgeai/Downloads/aipa_sessions_07_09_pi.zip -d "$pkg_dir" && bash "$pkg_dir/install_sessions_07_09.sh" /home/edgeai/Downloads/AIPA/session_01
```

The installer checks the project shape, existing catalog, Session 6 anchors and existing routes. It requires the actual project's `.venv/bin/python` and uses that interpreter for all Python steps. It checks/installs only the new dependency `PyMySQL>=1.1,<2` (from the configured pip index). It **does not** install/upgrade the original requirements or system Python. If the existing project lacks a working virtual environment or its original dependencies, fix that using the team's documented procedure before retrying. If PyMySQL is not available on the Pi and pip has no network, arrange a compatible wheel in advance via the team's usual pip workflow.

Backups of all changed existing files are made before modification in a time-stamped private folder under the project's parent: `.aipa_session_backups/session_01/<timestamp>/`. The printed manifest records changed and new files. The installer modifies only `app.py`, `dashboard/app.js`, `requirements.txt` and `.gitignore` where needed, plus copies the named new session files. The catalog is unchanged. It does not overwrite `README.md`, `.env`, Session 6, existing sessions, local databases or local data. The new guide is installed beside the old README. No Git reset/clean/push is performed. Re-running the installer leaves matching files and route mappings unchanged. Unexpected preflight structure is reported instead of guessing. If a write or post-install smoke test fails, the error, affected paths and backup location are printed; use the backups to review and restore changed files if necessary, without removing local data.

After a SUCCESS message, restart the existing app using your usual approved launch procedure, with the same existing environment. The three new pages are at:

- `http://127.0.0.1:8101/session/7`
- `http://127.0.0.1:8101/session/8`
- `http://127.0.0.1:8101/session/9`

The app's actual port may be overridden by its existing PORT setting. The existing dashboard's three cards link to these routes, and all three pages have a Back to dashboard link. The app remains a single-process Flask application as in the supplied project. Do not expose these unauthenticated lab endpoints to the public Internet.

## Session 07 — Create SenseFX database, design tables and apply rules

Click **Create / verify tables** to initialize `datasets/session07/sensefx.sqlite3` with the included schema. Repeatable CREATE TABLE IF NOT EXISTS does not delete data. This is a new dedicated training database, not a replacement for any existing SenseFX database. SQLite foreign keys are enabled per connection.

- **sensors**: integer primary key, required unique sensor name, required unit, optional documented min/max checked as a pair.
- **readings**: integer primary key, sensor foreign key, required timestamp and finite numeric value, unique (sensor_id, observed_at), database range triggers.
- Register the actual sensor names/units. Enter actual observed readings manually, or use labelled test values for practice. No live sensor stream is claimed by this page.
- Browse/search the latest 200 matching readings. Constraint tests run in a separate in-memory SQLite database (primary key, foreign key, required, uniqueness, CHECK and range trigger). They show real errors without polluting saved readings.
- Evidence ZIP: schema SQL, sensor/readings CSVs, constraint test results and summary.

Core code: `services/session07.py`, `database/session07_schema.sql`, `templates/session07.html`, `static/session07.css`, `static/session07.js`, `tests/test_session07.py`.

## Session 08 — LineFX MySQL CRUD and transactions

**Hardware unverified.** No serial baud rate, packet format or MQTT topic for LineFX was supplied. The dashboard accepts manually entered test records, actual uploaded CSVs, or incoming messages from an explicitly configured existing local driver. None of these sources is mislabelled as verified live hardware. The dedicated MySQL service is required for Session 8 database operations; Sessions 7 and 9 do not require it.

### MySQL/MariaDB preparation (administrator action, not performed by installer)

Use a running MySQL 8.0.16+ or modern MariaDB with InnoDB and enforced CHECK constraints. On Debian/Raspberry Pi OS MariaDB is a MySQL-protocol-compatible option. Check your existing server first (e.g. `systemctl status mysql` or `systemctl status mariadb`). If no approved service exists, have the administrator arrange installation and startup. For a new MariaDB host, following the team's approved process, an administrator may run `sudo apt update` and `sudo apt install mariadb-server`, then `sudo systemctl enable --now mariadb`. These are optional setup commands, **not** actions taken by the installer. Do not replace an existing SQL service or use guessed passwords.

Using an authorized administrator client (e.g. socket-authenticated `sudo mariadb` only if appropriate, or `mysql -u <admin-user> -p`; enter the actual administrator password when prompted), create a **new dedicated database** and a limited new application account. The following SQL is a template; replace the placeholders with locally chosen values. Use a unique database name, not one containing other projects' tables. If the chosen database or account already exists, inspect it; do not drop it.

```sql
CREATE DATABASE linefx_session08 CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'aipa_session08'@'localhost' IDENTIFIED BY '<YOUR_CHOSEN_STRONG_PASSWORD>';
GRANT SELECT, INSERT, UPDATE, DELETE ON linefx_session08.* TO 'aipa_session08'@'localhost';
USE linefx_session08;
SOURCE /home/edgeai/Downloads/AIPA/session_01/database/session08_schema.sql;
```

Confirm the account host matches the actual connection origin; do not use unrestricted wildcard grants. The application account does not need schema creation or DROP permissions. The supplied DDL uses dedicated tables `inspection_results`, `shift_totals`, and `session08_query_log`, and initializes Shift A (ID 1) idempotently. Do not apply this SQL over an incompatible older schema — choose a fresh DB instead. The dashboard verifies connection, required columns, InnoDB engines and Shift A, but an administrator should still verify the installed constraints.

Use the environment that launches the existing Flask app. For example, **in the same Bash terminal** from which you start `app.py` or the existing launcher, set:

```bash
export SESSION08_DB_HOST=127.0.0.1
export SESSION08_DB_PORT=3306
export SESSION08_DB_NAME=linefx_session08
export SESSION08_DB_USER=aipa_session08
read -r -s -p 'Session 08 MySQL password: ' SESSION08_DB_PASSWORD; echo
export SESSION08_DB_PASSWORD
```

The host/port/database/user above are configurable example settings; choose what your local approved server uses. The password is prompted, not included in code, installer arguments or Git. If you use a service manager, supply variables through an access-restricted environment file/service configuration according to the team's setup, not the repo. The app reads these environment variables, not a guessed .env file. For a TLS database connection set `SESSION08_DB_SSL_CA` to the trusted CA certificate and use a host matching its certificate. PyMySQL supports normal MySQL/MariaDB authentication; MySQL's caching_sha2 RSA authentication without TLS may require the optional `PyMySQL[rsa]` extra. Prefer trusted TLS for a remote database; ask the database administrator which authentication setup is approved. Do not weaken authentication to make the training app work.

Start/restart the app in that environment and click **Check**. The page remains usable for connection status and configuration information even without the database. All write/query actions require the database schema. Session 8 uses per-request connections, parameterized SQL, actual InnoDB transactions, shift locks, and an audit log; it never runs arbitrary SQL from the browser.

### Practice workflow

- Insert a manually labelled test inspection. PASS requires no reason; REJECT requires a reason. The recorded time is provided by the trainee/actual source; manual input uses the Pi local timezone (adjust the browser’s prefilled time if necessary).
- A single transaction inserts the row, updates the appropriate shift, and records the operation. UPDATE adjusts pass/reject counts; DELETE only permits manual test rows and adjusts totals.
- Test COMMIT inserts a uniquely labelled manual test row. Test ROLLBACK inserts and updates totals inside a transaction, calls rollback before commit, then checks that the row is absent and the totals are unchanged. The verification can flag concurrent changes rather than silently claiming success. No USB cable must be pulled for the software rollback demo. Actual controller disconnection tests need trainer-supervised hardware integration.
- Run SELECT queries for all inspections, last-hour rejects and grouped rejection reasons. Inspection timestamps are stored/displayed in UTC; the last-hour query uses the UTC host clock. Naive input timestamps are interpreted in the Pi’s configured local timezone, while explicit offsets (including Z) are converted to UTC. Confirm Pi date/time and timezone; for logs recorded elsewhere include their actual offset. The audit timestamps follow the database server clock.
- Query history and evidence ZIP contain actual rows, shift totals, schema and recorded operation/query results. There is no simulated database-success mode when the real MySQL connection is unavailable.
- If the DB/write connection fails, no success is returned. If a connection drops while COMMIT acknowledgement is in flight, the outcome may be uncertain; inspect records and stable event IDs before retrying.

### CSV import (actual recorded inspection logs)

UTF-8 CSV with header:

```csv
inspection_time,part_number,result,reason,shift_id,event_id
```

Required: inspection_time, part_number, result; reason required for REJECT, empty for PASS. Shift ID defaults to 1; optional stable event_id supports duplicate prevention. Times are ISO/date-time strings. All supplied rows are validated before the transaction. One invalid or duplicate event rejects the batch, preserving table consistency. The source is `CSV_UPLOAD` with original filename, not claimed to be live equipment. Limit: 10,000 records per import; the existing project also bounds request uploads.

### Actual controller adapter (local driver integration boundary)

Configure only after confirming actual LineFX protocol with the team. This package does not invent a serial format, subscribe to an unverified topic, or command the conveyor.

- Existing authorized driver receives actual controller inspection messages, extracts their fields, and POSTs JSON to `http://127.0.0.1:8101/api/session/8/adapter` on the same Pi as the Flask process. Confirm actual app port.
- Set `SESSION08_ADAPTER_TOKEN` in Flask's environment and give the token securely to the existing driver. Generate a random token locally (e.g. `.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))'`). Do not commit or disclose it.
- Canonical JSON keys: inspection_time, part_number, result, reason, shift_id, event_id. **event_id must be stable and unique per source event** (derived from the confirmed controller/event store, not randomly generated on retries). Optional mapping `SESSION08_ADAPTER_MAP` is a JSON object canonical field -> actual driver field. Only configured keys are read. For example, mapping keys and values can be defined once the firmware contract is known.
- Header `X-LineFX-Token` is required. The endpoint accepts only loopback requests with a valid token; prevent exposing it via reverse proxies or untrusted clients. It validates messages, commits actual rows and updates totals or rejects them. No actual hardware protocol is implemented or tested. Source stays `ADAPTER_UNVERIFIED`. A source timestamp or a received adapter event is not proof of hardware connection; the page's hardware status remains unverified until confirmed independently.
- The driver can use Python standard library `urllib.request.Request` with a JSON-encoded actual measurement object and the token header. The integration team must supply the actual read/publish logic.

Core code: `services/session08.py`, `database/session08_schema.sql`, corresponding template, CSS, JS and tests.

## Session 09 — Structured / unstructured SenseFX integration

Works from uploaded files or existing Session 6 saved cleaned CSVs and event JSONL files. Does not start MQTT, stop a recording, alter files or invent data. Existing Session 6 recording events selected while that recording is active are refused until it stops.

Supported UTF-8 formats:
- CSV header: time,sensor_name,value or time,message (aliases timestamp/datetime/observed_at, sensor, reading). Session 6 cleaned CSV supports prior source_file and line_number; these are retained separately.
- JSON object, array of objects, object containing records array, or time/timestamp with readings object. JSONL uses one JSON object per physical line.
- Text: timestamp | sensor | value; timestamp | message; or ISO timestamp followed by arbitrary log text. Text without an attributable valid timestamp is rejected, with raw content and reason retained.
- CSV/JSONL/TXT are recovered line by line; a malformed JSON document is rejected as a file. Multi-line quoted CSV fields are not supported. No arbitrary vendor binary or completely unstructured formats are silently interpreted.

Validate actual calendar timestamps and finite numeric values. Timezone-aware times normalize to UTC, naive times retain their original clock. Supply consistent clocks. Events require a nonempty message and timestamp. Each normalized row keeps source filename and source locator, plus Session 6 prior source metadata if present. Exact normalized duplicates are rejected with a reason; same sensor/time with differing values is retained but flagged for review. No missing readings are fabricated. Whole-file limit 100 files / 20 MiB, 100,000 normalized records. Preview first 200 per view; exports are full.

Choose files, optionally select Session 6 saved sources, click **Integrate and clean**, review the counts, file results, combined and rejected tabs, and download full evidence. CSV files use formula-prefix neutralization for spreadsheet safety; original input files remain untouched. Generated output is written to `exports/session09/<run-id>/`.

Core code: `services/session09.py`, corresponding template, CSS, JS and tests.

## Development and verification

After installing into the actual project:

```bash
cd /home/edgeai/Downloads/AIPA/session_01
.venv/bin/python -m flask --app app routes
.venv/bin/python -m unittest discover -s tests -v
```

The standard tests are local fixtures in temporary files: Session 07 actual SQLite constraints/CRUD, Session 08 transaction SQL exercised using a SQLite contract harness (not a MySQL engine), Session 09 multi-format parsing/dedup/provenance/export, plus original Session 06 tests. This avoids running writes against a production MySQL DB. JavaScript syntax checks use Node.js if installed (`node --check static/session07.js`, similarly session08, session09 and shared script). Node is not a runtime dependency.

For actual MySQL testing, create a **separate empty dedicated database whose name ends in `_test`**, apply the included schema as administrator and configure a test account. Do not configure your existing production DB for this test. Set separate `SESSION08_TEST_DB_HOST`, `SESSION08_TEST_DB_PORT`, `SESSION08_TEST_DB_NAME`, `SESSION08_TEST_DB_USER`, `SESSION08_TEST_DB_PASSWORD` and optionally `SESSION08_TEST_DB_SSL_CA`. Run:
```bash
SESSION08_RUN_REAL_TESTS=1 .venv/bin/python -m unittest discover -s tests -p 'test_session08.py' -v
```
The opt-in test requires no preexisting inspection rows, uses actual MySQL transactions, deletes only its own test record, and leaves audit evidence. It does not create/drop the database. Without the opt-in settings this test is skipped. No access to the Pi, physical equipment, or live MySQL server was available when building the ZIP. Hardware configuration and physical tests remain required.

The patch installer intentionally leaves existing source/data outside its explicit file manifest alone. Review `git diff` and `git status` yourself if the project is version controlled; it never commits, pushes, resets or cleans Git.

### Verification performed before packaging

- Installed into an extracted copy of the supplied archive using its test .venv.
- Confirmed all 26 original catalog entries and Session 6 source files were unchanged; of the original archive files, only the four documented integration files changed. Confirmed backup copies matched the originals. Tested preservation of separate local environment, recording and export sentinel files.
- Repeated installation with unchanged package files: no changes or duplicate routes.
- 39 discovered tests: 38 passed, one real-MySQL integration test skipped because no MySQL server was available. Included the archive's original Session 06 tests and the Session 07–09 tests.
- Node syntax checks passed for the shared JS, all three session JS files and patched dashboard routing JS. Flask page/template/API tests passed. A browser executable was not available for full browser interaction testing.
