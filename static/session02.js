// ==========================================
// SESSION 02
// ==========================================

const $ = id => document.getElementById(id);


// ==========================================
// VERIFICATION RECORDS
// ==========================================

const records = {

    "System Information": {
        status: "Pending",
        detail: ""
    },

    "Software Verification": {
        status: "Pending",
        detail: ""
    },

    "IDE Detection": {
        status: "Pending",
        detail: ""
    },

    "Storage Detection": {
        status: "Pending",
        detail: ""
    },

    "Storage Preparation": {
        status: "Pending",
        detail: ""
    },

    "Network Verification": {
        status: "Pending",
        detail: ""
    },

    "SSH Service": {
        status: "Pending",
        detail: ""
    },

    "SSH Login": {
        status: "Pending",
        detail: ""
    },

    "Camera Test": {
        status: "Pending",
        detail: ""
    },

    "Microphone Test": {
        status: "Pending",
        detail: ""
    },

    "Speaker Test": {
        status: "Pending",
        detail: ""
    },

    "AI Model Test": {
        status: "Pending",
        detail: ""
    },

    "Controller Detection": {
        status: "Pending",
        detail: ""
    },

    "Firmware Verification": {
        status: "Pending",
        detail: ""
    },

    "Golden Image Verification": {
        status: "Pending",
        detail: "Awaiting approved image and checksum"
    },

    "Driver Installation": {
        status: "Pending",
        detail: ""
    }

};

let reportRows = {};

let microphoneURL = null;

let lastSSHVerified = false;


// ==========================================
// HELPERS
// ==========================================

function record(name, status, detail) {

    records[name] = {

        status,

        detail

    };

    refreshReport();

}


function setStatus(id, message, type = "") {

    const element = $(id);

    element.textContent = message;

    element.classList.remove(
        "success",
        "warning",
        "error"
    );

    if (type) {

        element.classList.add(type);

    }

}


function fillTable(id, rows, columns = 2) {

    const table = $(id);

    table.replaceChildren();

    if (!rows.length) {

        const row = table.insertRow();

        const cell = row.insertCell();

        cell.colSpan = columns;

        cell.textContent = "No records found.";

        return;

    }

    rows.forEach(values => {

        const row = table.insertRow();

        values.forEach(value => {

            const cell = row.insertCell();

            cell.textContent = value ?? "-";

            if ([

                "Installed",

                "Detected",

                "Passed",

                "Verified",

                "Reachable",

                "Match"

            ].includes(value)) {

                cell.classList.add("success");

            }

            if ([

                "Pending",

                "Review",

                "Not Installed",

                "Not detected",

                "Not reachable",

                "System Disk - Do Not Format",

                "Link-local address"

            ].includes(value)) {

                cell.classList.add("warning");

            }

            if (value === "Failed") {

                cell.classList.add("error");

            }

        });

    });

}


function capacity(value) {

    return value == null || value === "-"

        ? "-"

        : `${value} GiB`;

}


async function requestAPI(url, options = {}) {

    const response = await fetch(url, {

        cache: "no-store",

        ...options

    });

    let data;

    try {

        data = await response.json();

    } catch {

        throw new Error(
            `Invalid server response (${response.status})`
        );

    }

    if (!response.ok || data.success === false) {

        throw new Error(
            data.message || "Request failed"
        );

    }

    return data;

}


async function perform(button, status, activity, action) {

    $(button).disabled = true;

    setStatus(status, "Please wait...");

    try {

        await action();

    } catch (error) {

        setStatus(
            status,
            "Error: " + error.message,
            "error"
        );

        if (activity) {

            record(
                activity,
                "Failed",
                error.message
            );

        }

    } finally {

        $(button).disabled = false;

    }

}


// ==========================================
// SYSTEM CHECK
// ==========================================

async function runSystemCheck() {

    await perform(

        "scan-btn",

        "scan-status",

        "System Information",

        async () => {

            const data = await requestAPI(
                "/api/session/2/system"
            );

            const system = data.system;

            const rows = [

                ["Device Model", system.device],

                ["Hostname", system.hostname],

                ["Operating System", system.os],

                ["Architecture", system.architecture],

                ["Processor", system.processor],

                ["Python Version", system.python],

                ["Python Path", system.python_path],

                [
                    "Total Storage",
                    capacity(system.storage_total)
                ],

                [
                    "Available Storage",
                    capacity(system.storage_free)
                ]

            ];

            fillTable("system-table", rows);

            reportRows["System Information"] = rows;

            const software = data.software.map(item => [

                item.name,

                item.version,

                item.status

            ]);

            fillTable("software-table", software, 3);

            reportRows["Software Verification"] = software;

            const installed = data.software.filter(

                item => item.status === "Installed"

            ).length;

            $("total-software").textContent =
                data.software.length;

            $("installed-count").textContent = installed;

            $("missing-count").textContent =
                data.software.length - installed;

            record(

                "System Information",

                "Verified",

                system.os

            );

            record(

                "Software Verification",

                installed === data.software.length

                    ? "Verified"

                    : "Review",

                `${installed}/${data.software.length} installed`

            );

            setStatus(

                "scan-status",

                "System check completed successfully.",

                "success"

            );

        }

    );

}


// ==========================================
// IDE VERIFICATION
// ==========================================

async function detectIDEs() {

    await perform(

        "ide-btn",

        "ide-status",

        "IDE Detection",

        async () => {

            const data = await requestAPI(
                "/api/session/2/ide"
            );

            const rows = data.ides.map(item => [

                item.name,

                item.path,

                item.status

            ]);

            fillTable("ide-table", rows, 3);

            reportRows["IDE Detection"] = rows;

            const detected = data.ides.filter(

                item => item.status === "Detected"

            ).length;

            record(

                "IDE Detection",

                detected ? "Verified" : "Review",

                `${detected} development tools detected`

            );

            setStatus(

                "ide-status",

                `${detected} development tools detected.`,

                detected ? "success" : "warning"

            );

        }

    );

}


// ==========================================
// STORAGE SCAN
// ==========================================

async function scanStorage() {

    await perform(

        "storage-btn",

        "storage-status",

        "Storage Detection",

        async () => {

            const data = await requestAPI(
                "/api/session/2/storage"
            );

            const devices = data.devices || [];

            const volumes = data.volumes || [];

            const usb = devices.filter(

                item => String(item.type).toUpperCase() === "USB"

            ).length;

            const deviceRows = devices.map(item => [

                item.device,

                item.path,

                item.type,

                capacity(item.capacity),

                item.system_disk

                    ? "System Disk - Do Not Format"

                    : "Detected"

            ]);

            const volumeRows = volumes.map(item => [

                item.path,

                item.label,

                item.filesystem,

                capacity(item.capacity),

                capacity(item.available)

            ]);

            fillTable("storage-table", deviceRows, 5);

            fillTable("volume-table", volumeRows, 5);

            reportRows["Physical Storage"] = deviceRows;

            reportRows["Storage Volumes"] = volumeRows;

            $("storage-count").textContent =
                devices.length;

            $("usb-count").textContent = usb;

            $("volume-count").textContent =
                volumes.length;

            record(

                "Storage Detection",

                devices.length ? "Verified" : "Review",

                `${devices.length} devices, ${usb} USB devices`

            );

            setStatus(

                "storage-status",

                "Storage scan completed.",

                "success"

            );

        }

    );

}


// ==========================================
// NETWORK CHECK
// ==========================================

async function checkNetwork() {

    await perform(

        "network-btn",

        "network-status",

        "Network Verification",

        async () => {

            const data = await requestAPI(
                "/api/session/2/network"
            );

            const rows = data.interfaces.map(item => [

                item.interface,

                item.ip_address,

                `/${item.prefix}`,

                item.status

            ]);

            fillTable("network-table", rows, 4);

            reportRows["Network Interfaces"] = rows;

            $("network-count").textContent =
                data.interface_count;

            $("address-count").textContent =
                data.address_count;

            $("network-hostname").textContent =
                data.hostname;

            const available =
                data.network_status ===
                "Network address available";

            record(

                "Network Verification",

                available ? "Verified" : "Review",

                data.network_status

            );

            setStatus(

                "network-status",

                data.network_status,

                available ? "success" : "warning"

            );

        }

    );

}


// ==========================================
// SSH TEST
// ==========================================

async function testSSH() {

    const target = $("ssh-ip").value.trim();

    if (!target) {

        setStatus(

            "ssh-status",

            "Enter the VisionFX IP address.",

            "warning"

        );

        return;

    }

    lastSSHVerified = false;

    $("ssh-login").checked = false;

    record("SSH Login", "Pending", "");

    await perform(

        "ssh-btn",

        "ssh-status",

        "SSH Service",

        async () => {

            const data = await requestAPI(

                "/api/session/2/ssh-test",

                {

                    method: "POST",

                    headers: {

                        "Content-Type": "application/json"

                    },

                    body: JSON.stringify({

                        ip_address: target

                    })

                }

            );

            lastSSHVerified = data.ssh_detected;

            const rows = [

                ["Target IP", data.target],

                ["Port", data.port],

                [
                    "Connection Status",
                    data.reachable
                        ? "Reachable"
                        : "Not reachable"
                ],

                [
                    "Connection Time",
                    data.latency_ms == null
                        ? "-"
                        : `${data.latency_ms} ms`
                ],

                ["SSH Service", data.status],

                ["Server Response", data.server_response]

            ];

            fillTable("ssh-table", rows);

            reportRows["SSH Test"] = rows;

            $("ssh-command").textContent =
                `ssh username@${data.target}`;

            record(

                "SSH Service",

                data.ssh_detected ? "Verified" : "Failed",

                `${data.target}:22 — ${data.status}`

            );

            setStatus(

                "ssh-status",

                data.status,

                data.ssh_detected ? "success" : "warning"

            );

        }

    );

}


// ==========================================
// CAMERA SELF-TEST
// ==========================================

async function startCamera() {

    $("camera-start").disabled = true;

    try {

        await requestAPI(

            "/api/camera/start",

            { method: "POST" }

        );

        $("camera-preview").src =
            `/video_feed?t=${Date.now()}`;

        $("camera-preview").hidden = false;

        $("camera-placeholder").hidden = true;

        $("camera-stop").disabled = false;

        $("camera-check").disabled = false;

        $("camera-state").textContent = "Camera running";

        setStatus(

            "camera-status",

            "Camera started. Verify a live frame.",

            "success"

        );

    } catch (error) {

        $("camera-start").disabled = false;

        setStatus(

            "camera-status",

            error.message,

            "error"

        );

        record("Camera Test", "Failed", error.message);

    }

}


async function verifyCamera() {

    await perform(

        "camera-check",

        "camera-status",

        "Camera Test",

        async () => {

            const data = await requestAPI(
                "/api/session/2/camera-test"
            );

            const resolution =
                `${data.width} x ${data.height}`;

            $("camera-resolution").textContent =
                `Resolution: ${resolution}`;

            $("camera-opencv").textContent =
                `OpenCV Version: ${data.opencv_version}`;

            $("camera-state").textContent = "Verified";

            record(

                "Camera Test",

                "Passed",

                `Live frame received, ${resolution}`

            );

            setStatus(

                "camera-status",

                "Live camera frame verified successfully.",

                "success"

            );

        }

    );

}


async function stopCamera() {

    try {

        await requestAPI(

            "/api/camera/stop",

            { method: "POST" }

        );

        $("camera-preview").removeAttribute("src");

        $("camera-preview").hidden = true;

        $("camera-placeholder").hidden = false;

        $("camera-start").disabled = false;

        $("camera-stop").disabled = true;

        $("camera-check").disabled = true;

        $("camera-state").textContent = "Camera stopped";

        setStatus(

            "camera-status",

            "Camera stopped."

        );

    } catch (error) {

        setStatus(

            "camera-status",

            error.message,

            "error"

        );

    }

}


// ==========================================
// MICROPHONE SELF-TEST
// ==========================================

async function recordMicrophone() {

    $("mic-record").disabled = true;

    $("mic-confirm").checked = false;

    $("mic-confirm").disabled = true;

    record("Microphone Test", "Pending", "");

    let stream;

    try {

        if (
            !navigator.mediaDevices ||
            !window.MediaRecorder
        ) {

            throw new Error(

                "Microphone recording unavailable. "
                + "Use localhost or a secure browser context."

            );

        }

        stream = await navigator.mediaDevices.getUserMedia({

            audio: true

        });

        const recorder = new MediaRecorder(stream);

        const chunks = [];

        recorder.ondataavailable = event => {

            if (event.data.size > 0) {

                chunks.push(event.data);

            }

        };

        const recording = new Promise((resolve, reject) => {

            recorder.onstop = resolve;

            recorder.onerror = event => {

                reject(
                    event.error || new Error(
                        "Recording failed"
                    )
                );

            };

        });

        recorder.start();

        setStatus(

            "mic-status",

            "Recording for 5 seconds. Speak now..."

        );

        setTimeout(() => {

            if (recorder.state !== "inactive") {

                recorder.stop();

            }

        }, 5000);

        await recording;

        const blob = new Blob(chunks, {

            type: recorder.mimeType

        });

        if (!blob.size) {

            throw new Error("Empty audio recording");

        }

        if (microphoneURL) {

            URL.revokeObjectURL(microphoneURL);

        }

        microphoneURL = URL.createObjectURL(blob);

        $("mic-audio").src = microphoneURL;

        $("mic-audio").hidden = false;

        $("mic-confirm").disabled = false;

        record(

            "Microphone Test",

            "Review",

            "Audio recorded; playback confirmation required"

        );

        setStatus(

            "mic-status",

            "Recording completed. Play and confirm the voice.",

            "success"

        );

    } catch (error) {

        setStatus(

            "mic-status",

            error.message,

            "error"

        );

        record(

            "Microphone Test",

            "Failed",

            error.message

        );

    } finally {

        if (stream) {

            stream.getTracks().forEach(track => {

                track.stop();

            });

        }

        $("mic-record").disabled = false;

    }

}


// ==========================================
// SPEAKER SELF-TEST
// ==========================================

async function playSpeakerTest() {

    $("speaker-play").disabled = true;

    $("speaker-confirm").checked = false;

    $("speaker-confirm").disabled = true;

    record("Speaker Test", "Pending", "");

    let context;

    try {

        const AudioContextClass =

            window.AudioContext ||

            window.webkitAudioContext;

        if (!AudioContextClass) {

            throw new Error("Audio output unavailable");

        }

        context = new AudioContextClass();

        await context.resume();

        const oscillator = context.createOscillator();

        const gain = context.createGain();

        oscillator.type = "sine";

        oscillator.frequency.value = 440;

        gain.gain.value = 0.06;

        oscillator.connect(gain);

        gain.connect(context.destination);

        const finished = new Promise(resolve => {

            oscillator.onended = resolve;

        });

        oscillator.start();

        oscillator.stop(context.currentTime + 1.5);

        await finished;

        $("speaker-confirm").disabled = false;

        record(

            "Speaker Test",

            "Review",

            "Test tone played; audible confirmation required"

        );

        setStatus(

            "speaker-status",

            "Test sound played. Confirm if audible.",

            "success"

        );

    } catch (error) {

        setStatus(

            "speaker-status",

            error.message,

            "error"

        );

        record(

            "Speaker Test",

            "Failed",

            error.message

        );

    } finally {

        if (context) {

            await context.close();

        }

        $("speaker-play").disabled = false;

    }

}


// ==========================================
// MODEL SELF-TEST
// ==========================================

async function checkModel() {

    await perform(

        "model-check",

        "model-status",

        "AI Model Test",

        async () => {

            const data = await requestAPI(
                "/api/session/2/model-status"
            );

            $("model-name").textContent =
                `Model: ${data.filename}`;

            record(

                "AI Model Test",

                "Pending",

                data.available
                    ? "Local model available; inference pending"
                    : "Approved local model file missing"

            );

            setStatus(

                "model-status",

                data.available
                    ? `Model available (${data.size_mib} MiB)`
                    : "Approved local model file not found.",

                data.available ? "success" : "warning"

            );

        }

    );

}


async function runModel() {

    await perform(

        "model-run",

        "model-status",

        "AI Model Test",

        async () => {

            const data = await requestAPI(

                "/api/session/2/model-test",

                {
                    method: "POST"
                }

            );

            $("model-image").src =
                `data:image/jpeg;base64,${data.image}`;

            $("model-image").hidden = false;

            $("model-placeholder").hidden = true;

            $("model-name").textContent =
                `Model: ${data.model}`;

            $("model-time").textContent =
                `Inference Time: ${data.inference_ms} ms`;

            $("model-count").textContent =
                `Results: ${data.detections.length}`;

            fillTable(

                "model-table",

                data.detections.map(item => [

                    item.label,

                    `${item.confidence}%`

                ]),

                2

            );

            reportRows["AI Model Results"] =
                data.detections.map(item => [

                    item.label,

                    `${item.confidence}%`

                ]);

            record(

                "AI Model Test",

                "Passed",

                `${data.model}; ${data.inference_ms} ms; `
                + `${data.detections.length} results`

            );

            setStatus(

                "model-status",

                "Model inference completed successfully.",

                "success"

            );

        }

    );

}


// ==========================================
// SERIAL DEVICES
// ==========================================

async function scanSerial() {

    $("controller-port").replaceChildren(

        new Option("Select detected serial port", "")

    );

    record("Firmware Verification", "Pending", "");

    await perform(

        "serial-scan",

        "serial-status",

        "Controller Detection",

        async () => {

            const data = await requestAPI(
                "/api/session/2/serial"
            );

            const ports = data.ports || [];

            const rows = ports.map(item => [

                item.device,

                item.description,

                item.manufacturer,

                item.hardware_id

            ]);

            fillTable("serial-table", rows, 4);

            reportRows["Serial Devices"] = rows;

            ports.forEach(port => {

                $("controller-port").add(

                    new Option(

                        `${port.device} - ${port.description}`,

                        port.device

                    )

                );

            });

            record(

                "Controller Detection",

                "Pending",

                `${ports.length} serial ports detected;`
                + " select the correct LineFX controller"

            );

            setStatus(

                "serial-status",

                `${ports.length} serial ports detected.`,

                ports.length ? "success" : "warning"

            );

        }

    );

}


function verifyFirmware() {

    const port = $("controller-port").value;

    const current =
        $("firmware-current").value.trim();

    const expected =
        $("firmware-expected").value.trim();

    const source =
        $("firmware-source").value.trim();

    if (!port || !current || !expected || !source) {

        setStatus(

            "firmware-status",

            "Select the controller and enter both versions "
            + "and the approved reference.",

            "warning"

        );

        return;

    }

    const matched = current === expected;

    record(

        "Controller Detection",

        "Verified",

        `Manually identified controller port: ${port}`

    );

    record(

        "Firmware Verification",

        matched ? "Verified" : "Review",

        `Observed: ${current}; Expected: ${expected}; `
        + `Reference: ${source}; Manual record`

    );

    setStatus(

        "firmware-status",

        matched

            ? "Entered firmware versions match."

            : "Firmware versions differ. Trainer review required.",

        matched ? "success" : "warning"

    );

}


async function loadGoldenImages() {

    const button = $("golden-image-scan");
    button.disabled = true;

    try {

        const data = await requestAPI(
            "/api/session/2/golden-image"
        );

        const select = $("golden-image-file");
        select.replaceChildren(
            new Option("Select an image file", "")
        );

        (data.files || []).forEach(file => {

            const sizeMiB = (file.size_bytes / (1024 ** 2)).toFixed(1);

            select.add(
                new Option(
                    `${file.filename} (${sizeMiB} MiB)`,
                    file.filename
                )
            );

        });

        $("golden-image-directory").textContent = data.directory;

        setStatus(
            "golden-image-status",
            data.files.length
                ? `${data.files.length} image file(s) found. Enter the approved version and checksum.`
                : "No image files found. Copy the trainer-approved image into the configured folder first.",
            data.files.length ? "success" : "warning"
        );

    } catch (error) {

        setStatus(
            "golden-image-status",
            "Could not list image files: " + error.message,
            "error"
        );

    } finally {

        button.disabled = false;

    }

}


async function verifyGoldenImage() {

    const filename = $("golden-image-file").value;
    const version = $("golden-image-version").value.trim();
    const sha256 = $("golden-image-sha256").value.trim();

    if (!filename || !version || !/^[a-f0-9]{64}$/i.test(sha256)) {

        setStatus(
            "golden-image-status",
            "Select an image and enter the approved version and 64-character SHA-256 checksum.",
            "warning"
        );

        return;

    }

    await perform(

        "golden-image-verify",

        "golden-image-status",

        "Golden Image Verification",

        async () => {

            const data = await requestAPI(
                "/api/session/2/golden-image",
                {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json"
                    },
                    body: JSON.stringify({ filename, version, sha256 })
                }
            );

            const status = data.verified ? "Verified" : "Review";
            const evidence =
                `Version ${data.version}; file ${data.filename}; `
                + `SHA-256 ${data.actual_sha256}; `
                + `size ${data.size_bytes} bytes`;

            record("Golden Image Verification", status, evidence);

            const badge = $("golden-image-badge");
            badge.textContent = data.verified
                ? "Checksum Verified"
                : "Mismatch - Review Required";
            badge.className = data.verified
                ? "verified-badge"
                : "pending-badge";

            setStatus(
                "golden-image-status",
                data.message + ` Actual SHA-256: ${data.actual_sha256}`,
                data.verified ? "success" : "warning"
            );

        }

    );

}


// ==========================================
// REPORT
// ==========================================

function syncManualRecords() {

    const storageLabel =
        $("prepared-label").value.trim();

    records["Storage Preparation"] = {

        status:

            $("storage-prepared").checked && storageLabel

                ? "Verified"

                : "Pending",

        detail: storageLabel

    };

    records["SSH Login"] = {

        status:

            $("ssh-login").checked && lastSSHVerified

                ? "Verified"

                : "Pending",

        detail:

            $("ssh-login").checked && lastSSHVerified

                ? "Successful login confirmed manually"

                : "Login not verified"

    };

    const driverNotes =
        $("driver-notes").value.trim();

    records["Driver Installation"] = {

        status:

            $("driver-confirm").checked && driverNotes

                ? "Verified"

                : "Pending",

        detail: driverNotes

    };

}


function refreshReport() {

    syncManualRecords();

    const rows = Object.entries(records).map(

        ([name, result]) => [

            name,

            result.status,

            result.detail || "-"

        ]

    );

    fillTable("report-table", rows, 3);

    $("passed-count").textContent = rows.filter(

        row => row[1] === "Passed" ||

               row[1] === "Verified"

    ).length;

    $("pending-count").textContent = rows.filter(

        row => row[1] === "Pending"

    ).length;

    $("failed-count").textContent = rows.filter(

        row => row[1] === "Failed" ||

               row[1] === "Review"

    ).length;

}


function escapeCSV(value) {

    let text = String(value ?? "");

    if (/^[=+\-@\t\r]/.test(text)) {

        text = "'" + text;

    }

    return '"' + text.replace(/"/g, '""') + '"';

}


function exportReport() {

    refreshReport();

    const rows = [

        ["EDGEFX - AIPA SESSION 02"],

        ["Software and Driver Installation Sheet"],

        [
            "Trainee / Team",

            $("student-name").value || "Not entered"
        ],

        [
            "Trainer",

            $("trainer-name").value || "Not entered"
        ],

        ["Date", new Date().toLocaleString()],

        [],

        ["Activity", "Status", "Evidence"]

    ];

    Object.entries(records).forEach(

        ([name, result]) => {

            rows.push([

                name,

                result.status,

                result.detail

            ]);

        }

    );

    Object.entries(reportRows).forEach(

        ([name, details]) => {

            rows.push([], [name]);

            details.forEach(row => rows.push(row));

        }

    );

    const content = rows.map(

        row => row.map(escapeCSV).join(",")

    ).join("\r\n");

    const blob = new Blob(

        ["\uFEFF" + content],

        { type: "text/csv;charset=utf-8;" }

    );

    const url = URL.createObjectURL(blob);

    const link = document.createElement("a");

    link.href = url;

    link.download =
        `AIPA_Session02_Installation_Report_${Date.now()}.csv`;

    document.body.appendChild(link);

    link.click();

    link.remove();

    setTimeout(() => URL.revokeObjectURL(url), 1000);

    setStatus(

        "report-status",

        "Report export initiated. Pending activities are included.",

        "success"

    );

}


// ==========================================
// BUTTON EVENTS
// ==========================================

$("scan-btn").onclick = runSystemCheck;

$("ide-btn").onclick = detectIDEs;

$("storage-btn").onclick = scanStorage;

$("network-btn").onclick = checkNetwork;

$("ssh-btn").onclick = testSSH;

$("camera-start").onclick = startCamera;

$("camera-stop").onclick = stopCamera;

$("camera-check").onclick = verifyCamera;

$("mic-record").onclick = recordMicrophone;

$("speaker-play").onclick = playSpeakerTest;

$("model-check").onclick = checkModel;

$("model-run").onclick = runModel;

$("serial-scan").onclick = scanSerial;

$("firmware-verify").onclick = verifyFirmware;

$("golden-image-scan").onclick = loadGoldenImages;

$("golden-image-verify").onclick = verifyGoldenImage;

$("report-refresh").onclick = refreshReport;

$("report-export").onclick = exportReport;


$("mic-confirm").onchange = () => {

    record(

        "Microphone Test",

        $("mic-confirm").checked

            ? "Passed"

            : "Review",

        $("mic-confirm").checked

            ? "Recorded voice confirmed audible"

            : "Playback confirmation pending"

    );

};


$("speaker-confirm").onchange = () => {

    record(

        "Speaker Test",

        $("speaker-confirm").checked

            ? "Passed"

            : "Review",

        $("speaker-confirm").checked

            ? "Test sound confirmed audible"

            : "Speaker confirmation pending"

    );

};


[
    "golden-image-file",
    "golden-image-version",
    "golden-image-sha256"
].forEach(id => {

    $(id).addEventListener("input", () => {

        record(
            "Golden Image Verification",
            "Pending",
            "Verification inputs changed; verify the image again"
        );

        const badge = $("golden-image-badge");
        badge.textContent = "Pending Verification";
        badge.className = "pending-badge";

    });

});


$("ssh-ip").oninput = () => {

    lastSSHVerified = false;

    $("ssh-login").checked = false;

    record("SSH Service", "Pending", "");

    record("SSH Login", "Pending", "");

};


[

    "firmware-current",

    "firmware-expected",

    "firmware-source",

    "controller-port"

].forEach(id => {

    $(id).addEventListener("change", () => {

        record(

            "Firmware Verification",

            "Pending",

            "Firmware details changed; compare again"

        );

    });

});


[

    "storage-prepared",

    "prepared-label",

    "ssh-login",

    "driver-confirm",

    "driver-notes"

].forEach(id => {

    $(id).addEventListener(

        "change",

        refreshReport

    );

});


refreshReport();

loadGoldenImages();
