const $ = id => document.getElementById(id);

const videoFeed = $("video-feed");
const placeholder = $("placeholder");

const datasetSelect = $("dataset-select");
const captureClass = $("capture-class");
const captureButton = $("capture-btn");

const startButton = $("start-camera");
const stopButton = $("stop-camera");

const TARGET_PER_CLASS = 25;

let cameraRunning = false;
let cameraBusy = false;
let capturing = false;
let classesRequestId = 0;


// API REQUEST

async function apiRequest(url, options = {}) {

    const response = await fetch(url, options);

    let data;

    try {
        data = await response.json();
    } catch {
        throw new Error(
            `Invalid server response: ${response.status}`
        );
    }

    if (!response.ok || !data.success) {
        throw new Error(
            data.message || "Request failed"
        );
    }

    return data;
}


function postJSON(data) {

    return {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify(data)
    };
}


// MESSAGES

function showMessage(id, message, success = true) {

    const element = $(id);

    element.textContent = message;

    element.className = success
        ? "message success"
        : "message error";
}


// BUTTON STATE

function updateCaptureButton() {

    captureButton.disabled =
        !cameraRunning ||
        cameraBusy ||
        capturing ||
        !datasetSelect.value ||
        !captureClass.value;
}


function setStatus(message, color) {

    $("camera-status").textContent = message;

    $("camera-status").style.color = color;
}


// CAMERA

function displayCamera(running) {

    cameraRunning = running;

    if (running) {

        placeholder.hidden = true;
        videoFeed.hidden = false;

        videoFeed.src =
            "/video_feed?t=" + Date.now();

        setStatus(
            "Camera running",
            "#15803d"
        );

    } else {

        videoFeed.hidden = true;
        videoFeed.removeAttribute("src");

        placeholder.hidden = false;

        setStatus(
            "Camera stopped",
            "#64748b"
        );
    }

    startButton.disabled = running;
    stopButton.disabled = !running;

    updateCaptureButton();
}


async function startCamera() {

    if (cameraBusy) return;

    cameraBusy = true;

    startButton.disabled = true;
    stopButton.disabled = true;

    updateCaptureButton();

    setStatus("Starting camera...", "#64748b");

    try {

        await apiRequest(
            "/api/camera/start",
            { method: "POST" }
        );

        displayCamera(true);

    } catch (error) {

        displayCamera(false);

        setStatus(error.message, "#dc2626");

    } finally {

        cameraBusy = false;
        updateCaptureButton();
    }
}


async function stopCamera() {

    if (cameraBusy) return;

    cameraBusy = true;
    stopButton.disabled = true;

    updateCaptureButton();

    try {

        await apiRequest(
            "/api/camera/stop",
            { method: "POST" }
        );

        displayCamera(false);

    } catch (error) {

        stopButton.disabled = false;

        setStatus(error.message, "#dc2626");

    } finally {

        cameraBusy = false;
        updateCaptureButton();
    }
}


async function checkCameraStatus() {

    try {

        const data = await apiRequest(
            "/api/camera/status"
        );

        displayCamera(data.running);

    } catch (error) {

        setStatus(error.message, "#dc2626");
    }
}


videoFeed.addEventListener("error", () => {

    if (videoFeed.hidden) return;

    cameraRunning = false;

    videoFeed.hidden = true;
    placeholder.hidden = false;

    startButton.disabled = false;
    stopButton.disabled = false;

    setStatus(
        "Video stream unavailable",
        "#dc2626"
    );

    updateCaptureButton();
});


// DATASETS

async function loadDatasets(selected = "") {

    const previous = selected || datasetSelect.value;

    const data = await apiRequest("/api/datasets");

    datasetSelect.replaceChildren();

    datasetSelect.add(
        new Option("Select dataset", "")
    );

    data.datasets.forEach(name => {

        datasetSelect.add(
            new Option(name, name)
        );
    });

    if (data.datasets.includes(previous)) {

        datasetSelect.value = previous;

    } else if (data.datasets.length > 0) {

        datasetSelect.value = data.datasets[0];
    }

    await loadClasses();
}


// CREATE DATASET

$("dataset-form").addEventListener(
    "submit",
    async event => {

        event.preventDefault();

        const name = $("dataset-name").value.trim();

        const button = $("create-dataset-btn");

        button.disabled = true;

        try {

            const data = await apiRequest(
                "/api/datasets",
                postJSON({ name })
            );

            $("dataset-name").value = "";

            showMessage(
                "dataset-message",
                data.message
            );

            await loadDatasets(data.name);

        } catch (error) {

            showMessage(
                "dataset-message",
                error.message,
                false
            );

        } finally {

            button.disabled = false;
        }
    }
);


// ADD CLASS

$("class-form").addEventListener(
    "submit",
    async event => {

        event.preventDefault();

        const dataset = datasetSelect.value;

        const name = $("class-name").value.trim();

        if (!dataset || !name) {

            showMessage(
                "class-message",
                "Select dataset and enter class name",
                false
            );

            return;
        }

        const button = $("add-class-btn");

        button.disabled = true;

        try {

            const data = await apiRequest(
                `/api/datasets/${encodeURIComponent(dataset)}/classes`,
                postJSON({ name })
            );

            $("class-name").value = "";

            showMessage(
                "class-message",
                data.message
            );

            await loadClasses();

        } catch (error) {

            showMessage(
                "class-message",
                error.message,
                false
            );

        } finally {

            button.disabled = false;
        }
    }
);


// LOAD CLASSES

async function loadClasses() {

    const requestId = ++classesRequestId;

    const dataset = datasetSelect.value;

    const previousClass = captureClass.value;

    $("active-dataset-display").textContent =
        dataset || "No dataset selected";

    captureClass.replaceChildren();

    captureClass.add(
        new Option("Select class", "")
    );

    $("class-list").replaceChildren();

    updateStats([]);

    updateCaptureButton();

    if (!dataset) {

        $("class-list").textContent =
            "Select a dataset first";

        return;
    }

    const data = await apiRequest(
        `/api/datasets/${encodeURIComponent(dataset)}/classes`
    );

    if (
        datasetSelect.value !== dataset ||
        requestId !== classesRequestId
    ) return;

    updateStats(data.classes);

    if (data.classes.length === 0) {

        $("class-list").textContent =
            "No classes created yet";

        return;
    }

    data.classes.forEach(item => {

        captureClass.add(
            new Option(item.name, item.name)
        );

        const row = document.createElement("div");
        row.className = "class-row";

        const info = document.createElement("div");
        info.className = "class-info";

        const name = document.createElement("strong");
        name.textContent = item.name;

        const count = document.createElement("span");

        count.textContent =
            `${item.image_count} / ${TARGET_PER_CLASS} images`;

        info.append(name, count);

        const track = document.createElement("div");
        track.className = "progress-track";

        const fill = document.createElement("div");
        fill.className = "progress-fill";

        fill.style.width = Math.min(
            item.image_count / TARGET_PER_CLASS * 100,
            100
        ) + "%";

        track.appendChild(fill);

        row.append(info, track);

        $("class-list").appendChild(row);
    });

    if (
        data.classes.some(
            item => item.name === previousClass
        )
    ) {

        captureClass.value = previousClass;
    }

    updateCaptureButton();
}


// STATISTICS

function updateStats(classes) {

    const totalImages = classes.reduce(
        (sum, item) => sum + item.image_count,
        0
    );

    $("total-classes").textContent =
        classes.length;

    $("total-images").textContent =
        totalImages;

    $("target-images").textContent =
        classes.length * TARGET_PER_CLASS;
}


// CAPTURE LIVE IMAGE

async function captureImage() {

    if (capturing || cameraBusy) return;

    const dataset = datasetSelect.value;

    const className = captureClass.value;

    if (!cameraRunning) {

        showMessage(
            "capture-message",
            "Start the camera first",
            false
        );

        return;
    }

    if (!dataset || !className) {

        showMessage(
            "capture-message",
            "Select dataset and capture class",
            false
        );

        return;
    }

    capturing = true;

    captureButton.textContent = "Capturing...";

    updateCaptureButton();

    try {

        const data = await apiRequest(
            "/api/capture",
            postJSON({
                dataset: dataset,
                class_name: className
            })
        );

        const image = data.image;

        $("captured-image").src =
            image.image_url + "?t=" + Date.now();

        $("captured-image").hidden = false;

        $("capture-placeholder").hidden = true;

        $("captured-filename").textContent =
            image.filename;

        $("captured-details").textContent =
            `${image.class_name} | ` +
            `${image.width} x ${image.height} | ` +
            `${(image.size_bytes / 1024).toFixed(1)} KB`;

        showMessage(
            "capture-message",
            data.message
        );

        try {

            await loadClasses();

        } catch (error) {

            showMessage(
                "capture-message",
                "Image saved, but count refresh failed: " +
                error.message,
                false
            );
        }

    } catch (error) {

        showMessage(
            "capture-message",
            error.message,
            false
        );

    } finally {

        capturing = false;

        captureButton.textContent = "Capture Image";

        updateCaptureButton();
    }
}


// EVENT LISTENERS

startButton.addEventListener(
    "click",
    startCamera
);

stopButton.addEventListener(
    "click",
    stopCamera
);

captureButton.addEventListener(
    "click",
    captureImage
);

captureClass.addEventListener("change", () => {

    showMessage("capture-message", "");

    updateCaptureButton();
});

datasetSelect.addEventListener(
    "change",
    async () => {

        showMessage("capture-message", "");

        try {

            await loadClasses();

        } catch (error) {

            showMessage(
                "class-message",
                error.message,
                false
            );
        }
    }
);


// INITIALISE

async function initialiseDashboard() {

    await checkCameraStatus();

    try {

        await loadDatasets();

    } catch (error) {

        showMessage(
            "dataset-message",
            error.message,
            false
        );
    }

    updateCaptureButton();
}

initialiseDashboard();
