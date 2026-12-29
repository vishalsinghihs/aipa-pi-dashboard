(() => {

    const datasetSelect =
        document.getElementById("dataset-select");

    const section =
        document.createElement("section");

    section.className = "card";
    section.id = "dataset-export";

    section.innerHTML = `

        <div class="section-heading">

            <h2>Dataset Summary & Export</h2>

            <button id="refresh-export">
                Refresh Summary
            </button>

        </div>

        <p class="description">
            Review dataset statistics and generate
            the final ZIP archive.
        </p>

        <label>Active Dataset</label>

        <div id="export-dataset"
             class="readonly-field">
            No dataset selected
        </div>

        <div class="stats-grid">

            <div class="stat-card">
                <span>Total Classes</span>
                <h2 id="export-classes">0</h2>
            </div>

            <div class="stat-card">
                <span>Total Images</span>
                <h2 id="export-images">0</h2>
            </div>

            <div class="stat-card">
                <span>Total Files</span>
                <h2 id="export-files">0</h2>
            </div>

            <div class="stat-card">
                <span>Annotations</span>
                <h2 id="export-annotated">0</h2>
            </div>

            <div class="stat-card">
                <span>Reviewed</span>
                <h2 id="export-reviewed">0</h2>
            </div>

            <div class="stat-card">
                <span>Dataset Size</span>
                <h2 id="export-size">0 KB</h2>
            </div>

        </div>

        <h3>Annotation Completion</h3>

        <div class="progress-track">

            <div id="export-annotation-progress"
                 class="progress-fill"
                 style="width: 0%;">
            </div>

        </div>

        <p id="export-annotation-percent">
            0%
        </p>

        <h3>Review Completion</h3>

        <div class="progress-track">

            <div id="export-review-progress"
                 class="progress-fill"
                 style="width: 0%;">
            </div>

        </div>

        <p id="export-review-percent">
            0%
        </p>

        <h3>Class-wise Dataset Summary</h3>

        <div id="export-class-summary"></div>

        <p id="export-readiness"
           class="message"
           role="status"></p>

        <div class="controls">

            <button id="export-draft" disabled>
                Export Test ZIP
            </button>

            <button id="export-final" disabled>
                Export Final Dataset
            </button>

        </div>

        <p class="hint">
            Test ZIP is for development.
            Final export requires 2-3 classes,
            20-30 images per class,
            valid annotations and completed reviews.
        </p>

        <p id="export-message"
           class="message"
           role="status"></p>

        <div id="export-result"
             class="stat-card"
             hidden>

            <h3>Generated Archive</h3>

            <p id="export-filename"
               style="overflow-wrap: anywhere;">
            </p>

            <p id="export-zip-details"></p>

            <a id="download-zip"
               style="
                   display: inline-block;
                   background: #087f8c;
                   padding: 12px 24px;
                   border-radius: 7px;
                   color: white;
                   text-decoration: none;
               ">
                Download ZIP
            </a>

        </div>

    `;


    // INSERT BEFORE PRACTICAL OBJECTIVE

    const main = document.querySelector("main");

    main.insertBefore(
        section,
        main.lastElementChild
    );


    const el = id => document.getElementById(id);

    let summary = null;

    let busy = false;

    let timer = null;

    let requestId = 0;

    let selectedDataset = "";


    // API REQUEST

    async function api(url, options = {}) {

        const response = await fetch(url, options);

        const data = await response.json();

        if (!response.ok || !data.success) {

            throw new Error(
                data.message || "Request failed"
            );
        }

        return data;
    }


    // STATUS MESSAGE

    function message(text, success = true) {

        const element = el("export-message");

        element.textContent = text;

        element.className = success
            ? "message success"
            : "message error";
    }


    // BUTTON STATE

    function updateButtons() {

        el("export-draft").disabled =

            busy ||
            !summary ||
            summary.dataset !== datasetSelect.value ||
            summary.total_images === 0;

        el("export-final").disabled =

            busy ||
            !summary ||
            summary.dataset !== datasetSelect.value ||
            !summary.ready;
    }


    // LOAD SUMMARY

    async function loadSummary() {

        const dataset = datasetSelect.value;

        const currentRequest = ++requestId;

        if (dataset !== selectedDataset) {

            selectedDataset = dataset;

            el("export-result").hidden = true;
        }

        el("export-dataset").textContent =
            dataset || "No dataset selected";

        if (!dataset) {

            summary = null;

            renderSummary();

            return;
        }

        try {

            const data = await api(

                `/api/export/` +
                `${encodeURIComponent(dataset)}/summary`

            );

            if (
                currentRequest !== requestId ||
                datasetSelect.value !== dataset
            ) return;

            summary = data.summary;

            renderSummary();

        } catch (error) {

            if (currentRequest !== requestId) return;

            summary = null;

            renderSummary();

            message(error.message, false);
        }
    }


    // DISPLAY STATISTICS

    function renderSummary() {

        const data = summary || {};

        el("export-classes").textContent =
            data.total_classes || 0;

        el("export-images").textContent =
            data.total_images || 0;

        el("export-files").textContent =
            data.total_files || 0;

        el("export-annotated").textContent =
            `${data.annotated || 0} / ${data.total_images || 0}`;

        el("export-reviewed").textContent =
            `${data.reviewed || 0} / ${data.total_images || 0}`;

        el("export-size").textContent =
            data.dataset_size || "0 KB";


        const annotationPercent =
            data.annotation_percent || 0;

        const reviewPercent =
            data.review_percent || 0;


        el("export-annotation-progress").style.width =
            `${annotationPercent}%`;

        el("export-review-progress").style.width =
            `${reviewPercent}%`;


        el("export-annotation-percent").textContent =
            `${annotationPercent}%`;

        el("export-review-percent").textContent =
            `${reviewPercent}%`;


        const container =
            el("export-class-summary");

        container.replaceChildren();

        (data.classes || []).forEach(item => {

            const row =
                document.createElement("div");

            row.className = "class-row";

            const info =
                document.createElement("div");

            info.className = "class-info";

            const name =
                document.createElement("strong");

            name.textContent = item.name;

            const count =
                document.createElement("span");

            count.textContent =
                `${item.image_count} images / Target: 20-30`;

            info.append(name, count);

            row.appendChild(info);

            container.appendChild(row);
        });


        const readiness = el("export-readiness");

        if (!summary) {

            readiness.textContent =
                "Select a dataset.";

            readiness.className =
                "message error";

        } else if (data.ready) {

            readiness.textContent =
                "Dataset ready for final export.";

            readiness.className =
                "message success";

        } else {

            const warnings = [];

            if (!data.meets_target) {

                warnings.push(
                    "Required image target not reached"
                );
            }

            if (data.annotated < data.total_images) {

                warnings.push(
                    "Annotations pending"
                );
            }

            if (data.reviewed < data.total_images) {

                warnings.push(
                    "Quality review pending"
                );
            }

            if (data.total_images === 0) {

                warnings.push(
                    "No captured images"
                );
            }

            readiness.textContent =
                warnings.join(" | ") +
                ". Test ZIP can be generated if images exist.";

            readiness.className =
                "message error";

        }

        updateButtons();
    }


    // CREATE ZIP

    async function createZip(mode) {

        if (busy || !summary) return;

        const dataset = datasetSelect.value;

        if (dataset !== summary.dataset) {

            await loadSummary();

            return;
        }

        busy = true;

        updateButtons();

        el("export-result").hidden = true;

        message("Generating ZIP archive...");


        try {

            const data = await api(

                "/api/export/create",

                {

                    method: "POST",

                    headers: {
                        "Content-Type": "application/json"
                    },

                    body: JSON.stringify({
                        dataset,
                        mode
                    })

                }

            );

            if (datasetSelect.value !== dataset) {

                message(
                    "Archive created for the previous dataset."
                );

                return;
            }

            el("export-filename").textContent =
                data.filename;

            el("export-zip-details").textContent =

                `ZIP Size: ${data.zip_size} | ` +
                `Files: ${data.archive_file_count} | ` +
                `Mode: ${data.mode}`;

            const download = el("download-zip");

            download.href = data.download_url;

            download.download = data.filename;

            el("export-result").hidden = false;

            message(data.message);

        } catch (error) {

            message(error.message, false);

        } finally {

            busy = false;

            updateButtons();
        }
    }


    // EVENTS

    el("export-draft").addEventListener(

        "click",

        () => createZip("draft")

    );

    el("export-final").addEventListener(

        "click",

        () => createZip("final")

    );

    el("refresh-export").addEventListener(

        "click",

        loadSummary

    );


    function scheduleRefresh() {

        clearTimeout(timer);

        timer = setTimeout(

            loadSummary,

            500

        );
    }


    datasetSelect.addEventListener(

        "change",

        scheduleRefresh

    );


    const observer = new MutationObserver(

        scheduleRefresh

    );


    ["class-list", "image-gallery", "review-images"]

        .forEach(id => {

            const element = el(id);

            if (element) {

                observer.observe(element, {

                    childList: true,

                    subtree: true

                });
            }

        });


    loadSummary();

})();
