(() => {

    const datasetSelect =
        document.getElementById("dataset-select");

    const section = document.createElement("section");

    section.className = "card";
    section.id = "quality-review";

    section.innerHTML = `

        <div class="section-heading">

            <h2>Dataset Quality Review</h2>

            <button id="refresh-review">
                Refresh Review
            </button>

        </div>

        <p class="description">
            Check image clarity, annotations and class labels
            before exporting the dataset.
        </p>

        <div class="stats-grid"
             style="grid-template-columns:
                 repeat(auto-fit, minmax(130px, 1fr));">

            <div class="stat-card">
                <span>Total Images</span>
                <h2 id="review-total">0</h2>
            </div>

            <div class="stat-card">
                <span>Sharp Images</span>
                <h2 id="review-sharp">0</h2>
            </div>

            <div class="stat-card">
                <span>Quality Warnings</span>
                <h2 id="review-blurred">0</h2>
            </div>

            <div class="stat-card">
                <span>Annotation Issues</span>
                <h2 id="review-missing">0</h2>
            </div>

            <div class="stat-card">
                <span>Reviewed</span>
                <h2 id="review-completed">0</h2>
            </div>

        </div>

        <label for="review-filter">
            Filter Images
        </label>

        <select id="review-filter">

            <option value="all">
                All Images
            </option>

            <option value="blurred">
                Quality Warnings
            </option>

            <option value="missing">
                Annotation Issues
            </option>

            <option value="pending">
                Pending Review
            </option>

            <option value="reviewed">
                Reviewed
            </option>

        </select>

        <p id="review-message"
           class="message"
           role="status"></p>

        <div id="review-images"
             style="
                display: grid;
                grid-template-columns:
                    repeat(auto-fit, minmax(260px, 1fr));
                gap: 16px;
                margin-top: 20px;
             ">
        </div>

    `;

    // Insert review before Practical Objective

    const main = document.querySelector("main");

    main.insertBefore(
        section,
        main.lastElementChild
    );

    const el = id => document.getElementById(id);

    let images = [];
    let classes = [];

    let busy = false;
    let timer = null;

    let requestId = 0;


    // API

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


    function message(text, success = true) {

        const element = el("review-message");

        element.textContent = text;

        element.className = success
            ? "message success"
            : "message error";
    }


    // LOAD REVIEW

    async function loadReview() {

        const dataset = datasetSelect.value;

        const currentRequest = ++requestId;

        if (!dataset) {

            images = [];
            classes = [];

            updateStats();
            renderImages();

            return;
        }

        try {

            const data = await api(
                `/api/review/${encodeURIComponent(dataset)}`
            );

            if (
                currentRequest !== requestId ||
                datasetSelect.value !== dataset
            ) return;

            images = data.images.map(item => ({
                ...item,
                dataset: dataset
            }));

            classes = data.classes;

            updateStats();
            renderImages();

        } catch (error) {

            if (currentRequest !== requestId) return;

            images = [];
            classes = [];

            updateStats();
            renderImages();

            message(error.message, false);
        }
    }


    // STATISTICS

    function updateStats() {

        el("review-total").textContent =
            images.length;

        el("review-sharp").textContent =
            images.filter(
                item => item.quality === "Sharp"
            ).length;

        el("review-blurred").textContent =
            images.filter(
                item => item.quality !== "Sharp"
            ).length;

        el("review-missing").textContent =
            images.filter(
                item => item.annotation !== "Annotated"
            ).length;

        el("review-completed").textContent =
            images.filter(
                item => item.reviewed
            ).length;
    }


    // HELPERS

    function makeText(text, color) {

        const p = document.createElement("p");

        p.textContent = text;

        p.style.color = color || "#172b3a";
        p.style.fontSize = "13px";
        p.style.margin = "8px 0";

        return p;
    }


    function makeButton(text, handler, danger = false) {

        const button =
            document.createElement("button");

        button.type = "button";

        button.textContent = text;

        button.style.width = "100%";
        button.style.marginTop = "8px";

        if (danger) {
            button.className = "danger";
        }

        button.disabled = busy;

        button.addEventListener("click", handler);

        return button;
    }


    // RENDER IMAGE CARDS

    function renderImages() {

        const container = el("review-images");

        container.replaceChildren();

        const filter = el("review-filter").value;

        const filtered = images.filter(item => {

            if (filter === "blurred") {

                return item.quality !== "Sharp";
            }

            if (filter === "missing") {

                return item.annotation !== "Annotated";
            }

            if (filter === "pending") {

                return !item.reviewed;
            }

            if (filter === "reviewed") {

                return item.reviewed;
            }

            return true;
        });

        if (!filtered.length) {

            container.textContent =
                "No matching images.";

            return;
        }

        filtered.forEach(item => {

            const card =
                document.createElement("div");

            card.style.border =
                "1px solid #dce4eb";

            card.style.borderRadius = "10px";

            card.style.padding = "14px";

            card.style.minWidth = "0";

            const image =
                document.createElement("img");

            image.src = item.image_url;
            image.alt = item.filename;
            image.loading = "lazy";

            image.style.width = "100%";
            image.style.aspectRatio = "4 / 3";
            image.style.objectFit = "contain";
            image.style.background = "#e2e8f0";
            image.style.borderRadius = "7px";

            const filename =
                document.createElement("h4");

            filename.textContent = item.filename;

            filename.style.overflowWrap =
                "anywhere";

            filename.style.margin = "12px 0";

            const classInfo = makeText(
                `Class: ${item.class_name}`
            );

            const quality = makeText(
                `Quality: ${item.quality}`,

                item.quality === "Sharp"
                    ? "#15803d"
                    : "#b45309"
            );

            const blurScore = makeText(

                item.blur_score === null

                    ? "Blur Score: unavailable"

                    : `Blur Score: ${item.blur_score}`
            );

            const annotation = makeText(
                item.annotation,

                item.annotation === "Annotated"
                    ? "#15803d"
                    : "#dc2626"
            );

            const status = makeText(

                item.reviewed
                    ? "Review: Completed"
                    : "Review: Pending",

                item.reviewed
                    ? "#15803d"
                    : "#b45309"
            );


            // CLASS CORRECTION SELECT

            const label =
                document.createElement("label");

            label.textContent = "Correct Class";

            const select =
                document.createElement("select");

            classes.forEach(name => {

                select.add(
                    new Option(name, name)
                );
            });

            select.value = item.class_name;

            select.disabled = busy;


            // CHANGE CLASS BUTTON

            const correctButton = makeButton(

                "Update Class",

                async () => {

                    if (select.value === item.class_name) {

                        message(
                            "Select a different class",
                            false
                        );

                        return;
                    }

                    if (!confirm(
                        `Move ${item.filename} to ${select.value}?`
                    )) return;

                    await performAction(
                        item,
                        "correct",
                        {
                            new_class: select.value
                        }
                    );
                }
            );


            // MARK REVIEWED

            const reviewButton = makeButton(

                item.reviewed
                    ? "Reviewed"
                    : "Mark as Reviewed",

                async () => {

                    if (item.quality !== "Sharp") {

                        if (!confirm(
                            "This image has a quality warning. " +
                            "Have you checked it and confirmed " +
                            "that it is suitable?"
                        )) return;
                    }

                    await performAction(
                        item,
                        "review"
                    );
                }
            );

            reviewButton.disabled =
                busy ||
                item.reviewed ||
                item.annotation !== "Annotated" ||
                item.quality === "Unreadable";


            // DELETE BUTTON

            const deleteButton = makeButton(

                "Delete Image",

                async () => {

                    const confirmed = confirm(

                        `Remove ${item.filename} ` +
                        "and its annotation from the dataset?"
                    );

                    if (!confirmed) return;

                    await performAction(
                        item,
                        "delete"
                    );
                },

                true
            );


            card.append(

                image,

                filename,

                classInfo,

                quality,

                blurScore,

                annotation,

                status,

                label,

                select,

                correctButton,

                reviewButton,

                deleteButton

            );

            container.appendChild(card);
        });
    }


    // REVIEW ACTIONS

    async function performAction(
        item,
        action,
        additional = {}
    ) {

        if (busy) return;

        if (datasetSelect.value !== item.dataset) {

            await loadReview();

            message(
                "Dataset changed. Select the image again.",
                false
            );

            return;
        }

        busy = true;

        renderImages();

        try {

            const data = await api(
                "/api/review/action",
                {
                    method: "POST",

                    headers: {
                        "Content-Type": "application/json"
                    },

                    body: JSON.stringify({

                        dataset: item.dataset,

                        class_name: item.class_name,

                        filename: item.filename,

                        action: action,

                        ...additional

                    })
                }
            );

            message(data.message);

            if (
                action === "correct" ||
                action === "delete"
            ) {

                document.dispatchEvent(
                    new Event("review-dataset-changed")
                );

                if (typeof loadClasses === "function") {

                    await loadClasses();
                }
            }

        } catch (error) {

            message(error.message, false);

        } finally {

            busy = false;

            await loadReview();
        }
    }


    // AUTOMATIC REFRESH

    function scheduleRefresh() {

        clearTimeout(timer);

        timer = setTimeout(
            loadReview,
            350
        );
    }


    el("refresh-review").addEventListener(
        "click",
        loadReview
    );


    el("review-filter").addEventListener(
        "change",
        renderImages
    );


    datasetSelect.addEventListener(
        "change",
        scheduleRefresh
    );


    const observer = new MutationObserver(
        scheduleRefresh
    );

    observer.observe(
        document.getElementById("class-list"),
        {
            childList: true,
            subtree: true
        }
    );

    observer.observe(
        document.getElementById("image-gallery"),
        {
            childList: true,
            subtree: true
        }
    );


    loadReview();

})();
