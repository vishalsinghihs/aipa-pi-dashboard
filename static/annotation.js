(() => {

    const el = id => document.getElementById(id);

    const canvas = el("annotation-canvas");
    const ctx = canvas.getContext("2d");

    const gallery = el("image-gallery");
    const datasetSelect = el("dataset-select");

    let activeImage = null;
    let sourceImage = null;
    let box = null;
    let startPoint = null;

    let drawing = false;
    let saving = false;

    let galleryRequest = 0;
    let editorRequest = 0;

    let activeDataset = "";
    let refreshTimer = null;


    // API REQUEST

    async function requestAPI(url, options = {}) {

        const response = await fetch(url, options);
        const data = await response.json();

        if (!response.ok || !data.success) {

            throw new Error(
                data.message || "Request failed"
            );

        }

        return data;
    }


    function message(id, text, success = true) {

        const element = el(id);

        element.textContent = text;

        element.className = success
            ? "message success"
            : "message error";
    }


    // RESET EDITOR

    function resetEditor() {

        editorRequest++;

        activeImage = null;
        sourceImage = null;
        box = null;
        drawing = false;

        canvas.hidden = true;

        ctx.clearRect(
            0, 0, canvas.width, canvas.height
        );

        el("annotation-placeholder").hidden = false;

        el("annotation-filename").textContent =
            "No image selected";

        el("annotation-class").textContent = "--";

        el("annotation-output").textContent =
            "No annotation saved.";

        message("annotation-message", "");

        updateButtons();
    }


    // GALLERY

    async function loadGallery() {

        const dataset = datasetSelect.value;

        const requestId = ++galleryRequest;

        if (dataset !== activeDataset) {

            activeDataset = dataset;
            resetEditor();
        }

        if (!dataset) {

            gallery.textContent =
                "Select a dataset first.";

            el("gallery-total").textContent = "0";
            el("gallery-labelled").textContent = "0";
            el("gallery-pending").textContent = "0";

            return;
        }

        try {

            const data = await requestAPI(
                `/api/datasets/${encodeURIComponent(dataset)}/images`
            );

            if (
                requestId !== galleryRequest ||
                datasetSelect.value !== dataset
            ) return;

            gallery.replaceChildren();

            const images = data.images;

            const labelled = images.filter(
                image => image.annotated
            ).length;

            el("gallery-total").textContent =
                images.length;

            el("gallery-labelled").textContent =
                labelled;

            el("gallery-pending").textContent =
                images.length - labelled;

            if (images.length === 0) {

                gallery.textContent =
                    "Capture images to populate the gallery.";

                return;
            }

            images.forEach(image => {

                const item =
                    document.createElement("button");

                item.type = "button";

                item.className = "gallery-item";

                const thumbnail =
                    document.createElement("img");

                thumbnail.src = image.image_url;

                thumbnail.alt = image.filename;

                thumbnail.loading = "lazy";

                const name =
                    document.createElement("strong");

                name.textContent = image.filename;

                const status =
                    document.createElement("span");

                status.className = image.annotated
                    ? "labelled"
                    : "pending";

                status.textContent = image.annotated
                    ? "Labelled"
                    : "Pending Annotation";

                item.append(
                    thumbnail,
                    name,
                    status
                );

                item.addEventListener("click", () => {

                    openImage(dataset, image);

                });

                gallery.appendChild(item);
            });

            message("gallery-message", "");

        } catch (error) {

            message(
                "gallery-message",
                error.message,
                false
            );
        }
    }


    // OPEN SELECTED IMAGE

    async function openImage(dataset, image) {

        if (saving) return;

        resetEditor();

        const requestId = ++editorRequest;

        try {

            const imageObject = new Image();

            await new Promise((resolve, reject) => {

                imageObject.onload = resolve;

                imageObject.onerror = () => reject(
                    new Error("Unable to load image")
                );

                imageObject.src = image.image_url;
            });

            const url =
                `/api/annotation/` +
                `${encodeURIComponent(dataset)}/` +
                `${encodeURIComponent(image.class_name)}/` +
                `${encodeURIComponent(image.filename)}`;

            const data = await requestAPI(url);

            if (
                requestId !== editorRequest ||
                datasetSelect.value !== dataset
            ) return;

            sourceImage = imageObject;

            activeImage = {
                dataset: dataset,
                class_name: image.class_name,
                filename: image.filename
            };

            canvas.width = imageObject.naturalWidth;
            canvas.height = imageObject.naturalHeight;

            box = data.box;

            el("annotation-filename").textContent =
                image.filename;

            el("annotation-class").textContent =
                image.class_name;

            el("annotation-placeholder").hidden = true;

            canvas.hidden = false;

            if (box) {

                el("annotation-output").textContent =
                    "Existing annotation loaded.\n" +
                    JSON.stringify(box, null, 2);
            }

            renderCanvas();
            updateButtons();

            el("annotation-section").scrollIntoView({
                behavior: "smooth",
                block: "start"
            });

        } catch (error) {

            if (requestId !== editorRequest) return;

            message(
                "annotation-message",
                error.message,
                false
            );
        }
    }


    // NORMALISED MOUSE COORDINATES

    function getPoint(event) {

        const rect =
            canvas.getBoundingClientRect();

        return {

            x: Math.max(
                0,
                Math.min(
                    1,
                    (event.clientX - rect.left) /
                    rect.width
                )
            ),

            y: Math.max(
                0,
                Math.min(
                    1,
                    (event.clientY - rect.top) /
                    rect.height
                )
            )
        };
    }


    // DRAW IMAGE AND BOX

    function renderCanvas() {

        if (!sourceImage) return;

        ctx.clearRect(
            0, 0, canvas.width, canvas.height
        );

        ctx.drawImage(
            sourceImage,
            0,
            0,
            canvas.width,
            canvas.height
        );

        if (!box) return;

        const x = box.x * canvas.width;
        const y = box.y * canvas.height;
        const w = box.w * canvas.width;
        const h = box.h * canvas.height;

        const color =
            activeImage.class_name === "damaged_part"
                ? "#ef4444"
                : "#22c55e";

        ctx.strokeStyle = color;

        ctx.lineWidth = Math.max(
            2, canvas.width / 300
        );

        ctx.strokeRect(x, y, w, h);

        const fontSize = Math.max(
            13, canvas.width / 45
        );

        ctx.font = `bold ${fontSize}px Arial`;

        const label = activeImage.class_name;

        const labelWidth =
            ctx.measureText(label).width + 12;

        const labelHeight = fontSize + 8;

        const labelY = Math.max(
            0, y - labelHeight
        );

        ctx.fillStyle = color;

        ctx.fillRect(
            x,
            labelY,
            labelWidth,
            labelHeight
        );

        ctx.fillStyle = "#ffffff";

        ctx.fillText(
            label,
            x + 6,
            labelY + fontSize + 2
        );
    }


    // DRAWING EVENTS

    canvas.addEventListener("pointerdown", event => {

        if (!sourceImage || saving) return;

        if (event.button !== 0) return;

        event.preventDefault();

        drawing = true;

        startPoint = getPoint(event);

        box = {
            x: startPoint.x,
            y: startPoint.y,
            w: 0,
            h: 0
        };

        canvas.setPointerCapture(event.pointerId);

        renderCanvas();
        updateButtons();
    });


    canvas.addEventListener("pointermove", event => {

        if (!drawing) return;

        const point = getPoint(event);

        box = {

            x: Math.min(
                startPoint.x, point.x
            ),

            y: Math.min(
                startPoint.y, point.y
            ),

            w: Math.abs(
                point.x - startPoint.x
            ),

            h: Math.abs(
                point.y - startPoint.y
            )
        };

        renderCanvas();
    });


    canvas.addEventListener("pointerup", event => {

        if (!drawing) return;

        drawing = false;

        const point = getPoint(event);

        box = {
            x: Math.min(startPoint.x, point.x),
            y: Math.min(startPoint.y, point.y),
            w: Math.abs(point.x - startPoint.x),
            h: Math.abs(point.y - startPoint.y)
        };

        if (
            box.w * canvas.width < 5 ||
            box.h * canvas.height < 5
        ) {

            box = null;
        }

        renderCanvas();
        updateButtons();

        if (box) {

            message(
                "annotation-message",
                "Bounding box ready. Save the annotation."
            );
        }
    });


    canvas.addEventListener("pointercancel", () => {

        drawing = false;
        box = null;

        renderCanvas();
        updateButtons();
    });


    // BUTTON STATE

    function updateButtons() {

        el("clear-box").disabled =
            !activeImage || saving || !box;

        el("save-annotation").disabled =
            !activeImage ||
            !box ||
            drawing ||
            saving ||
            box.w <= 0 ||
            box.h <= 0;
    }


    // CLEAR BOX

    el("clear-box").addEventListener("click", () => {

        if (saving) return;

        box = null;

        renderCanvas();
        updateButtons();

        message(
            "annotation-message",
            "Draw a new box and save to replace the old label."
        );
    });


    // SAVE ANNOTATION

    el("save-annotation").addEventListener(
        "click",
        async () => {

            if (!activeImage || !box || saving) {

                message(
                    "annotation-message",
                    "Draw a bounding box first",
                    false
                );

                return;
            }

            saving = true;

            const currentRequest = editorRequest;

            const payload = {
                ...activeImage,
                box: { ...box }
            };

            updateButtons();

            el("save-annotation").textContent =
                "Saving...";

            try {

                const data = await requestAPI(
                    "/api/annotation",
                    {
                        method: "POST",

                        headers: {
                            "Content-Type":
                                "application/json"
                        },

                        body: JSON.stringify(payload)
                    }
                );

                if (currentRequest === editorRequest) {

                    message(
                        "annotation-message",
                        data.message
                    );

                    el("annotation-output").textContent =
                        data.annotation.label_file +
                        "\n\n" +
                        data.annotation.label;
                }

                await loadGallery();

            } catch (error) {

                message(
                    "annotation-message",
                    error.message,
                    false
                );

            } finally {

                saving = false;

                el("save-annotation").textContent =
                    "Save Annotation";

                updateButtons();
            }
        }
    );


    // AUTOMATIC GALLERY REFRESH

    function scheduleRefresh() {

        clearTimeout(refreshTimer);

        refreshTimer = setTimeout(
            loadGallery,
            250
        );
    }


    el("refresh-gallery").addEventListener(
        "click",
        loadGallery
    );

    datasetSelect.addEventListener(
        "change",
        scheduleRefresh
    );

    const observer = new MutationObserver(
        scheduleRefresh
    );

    observer.observe(
        el("class-list"),
        {
            childList: true,
            subtree: true,
            characterData: true
        }
    );

    observer.observe(
        datasetSelect,
        {
            childList: true
        }
    );

    document.addEventListener(
    "review-dataset-changed",
    () => {
        resetEditor();
        loadGallery();
    }
);

    loadGallery();

})();