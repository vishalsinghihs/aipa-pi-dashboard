(() => {
    "use strict";

    const requiredFields = [
        "date",
        "shift",
        "station",
        "good_count",
        "reject_count",
        "cycle_time_s"
    ];

    const sampleRows = [
        { date: "2026-05-12", shift: "Day", station: "LineFX-01", good_count: "418", reject_count: "12", cycle_time_s: "4.8" },
        { date: "2026-05-12", shift: "Day", station: "LineFX-02", good_count: "392", reject_count: "9", cycle_time_s: "5.1" },
        { date: "2026-05-12", shift: "Evening", station: "LineFX-01", good_count: "405", reject_count: "17", cycle_time_s: "4.9" },
        { date: "2026-05-12", shift: "Evening", station: "LineFX-02", good_count: "377", reject_count: "14", cycle_time_s: "5.2" },
        { date: "2026-05-13", shift: "Day", station: "LineFX-01", good_count: "431", reject_count: "8", cycle_time_s: "4.7" },
        { date: "2026-05-13", shift: "Day", station: "LineFX-02", good_count: "401", reject_count: "11", cycle_time_s: "5.0" }
    ];

    const tableBody = document.querySelector("#log-rows");
    const statusBox = document.querySelector("#workbook-status");
    const pivotBy = document.querySelector("#pivot-by");
    let rows = sampleRows.map((row) => ({ ...row }));

    const numberFormat = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });

    function setStatus(message, kind = "") {
        statusBox.textContent = message;
        statusBox.className = `toolbar-status${kind ? ` is-${kind}` : ""}`;
    }

    function numericValue(value) {
        if (String(value ?? "").trim() === "") return NaN;
        const number = Number(value);
        return Number.isFinite(number) ? number : NaN;
    }

    function isValidDate(value) {
        if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
        const parsed = new Date(`${value}T00:00:00Z`);
        return !Number.isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value;
    }

    function validateRow(row) {
        const issues = [];
        const date = String(row.date ?? "").trim();
        const good = numericValue(row.good_count);
        const rejects = numericValue(row.reject_count);
        const cycle = numericValue(row.cycle_time_s);

        if (!isValidDate(date)) issues.push("date");
        if (!String(row.shift ?? "").trim()) issues.push("shift");
        if (!String(row.station ?? "").trim()) issues.push("station");
        if (!Number.isInteger(good) || good < 0) issues.push("good count");
        if (!Number.isInteger(rejects) || rejects < 0) issues.push("reject count");
        if (!Number.isFinite(cycle) || cycle <= 0) issues.push("cycle time");

        return issues;
    }

    function validRows() {
        return rows.filter((row) => validateRow(row).length === 0);
    }

    function metricsFor(sourceRows) {
        let output = 0;
        let rejects = 0;
        let weightedCycle = 0;

        for (const row of sourceRows) {
            const good = numericValue(row.good_count);
            const rowRejects = numericValue(row.reject_count);
            const cycle = numericValue(row.cycle_time_s);
            const rowOutput = good + rowRejects;
            output += rowOutput;
            rejects += rowRejects;
            weightedCycle += cycle * rowOutput;
        }

        return {
            output,
            rejects,
            rate: output ? (rejects / output) * 100 : 0,
            cycle: output ? weightedCycle / output : 0
        };
    }

    function makeInput(row, index, field, type = "text", step = "") {
        const input = document.createElement("input");
        input.type = type;
        input.value = row[field] ?? "";
        input.dataset.index = String(index);
        input.dataset.field = field;
        input.setAttribute("aria-label", `${field.replaceAll("_", " ")} for row ${index + 1}`);

        if (type === "number") {
            input.min = "0";
            if (step) input.step = step;
        }

        return input;
    }

    function renderTable() {
        tableBody.replaceChildren();

        rows.forEach((row, index) => {
            const tr = document.createElement("tr");
            tr.dataset.index = String(index);

            const cells = [
                ["date", "date"],
                ["shift", "text"],
                ["station", "text"],
                ["good_count", "number", "1"],
                ["reject_count", "number", "1"],
                ["cycle_time_s", "number", "0.1"]
            ];

            for (const [field, type, step] of cells) {
                const td = document.createElement("td");
                td.append(makeInput(row, index, field, type, step));
                tr.append(td);
            }

            const totalCell = document.createElement("td");
            totalCell.className = "total-cell";
            totalCell.dataset.totalIndex = String(index);
            tr.append(totalCell);

            const validationCell = document.createElement("td");
            const validation = document.createElement("span");
            validation.className = "row-validation";
            validation.dataset.validationIndex = String(index);
            validationCell.append(validation);
            tr.append(validationCell);

            const actionCell = document.createElement("td");
            const remove = document.createElement("button");
            remove.type = "button";
            remove.className = "remove-row";
            remove.dataset.deleteIndex = String(index);
            remove.textContent = "Remove";
            remove.setAttribute("aria-label", `Remove row ${index + 1}`);
            actionCell.append(remove);
            tr.append(actionCell);
            tableBody.append(tr);
        });

        refreshDerivedViews();
    }

    function updateRowFeedback() {
        rows.forEach((row, index) => {
            const issues = validateRow(row);
            const tr = tableBody.querySelector(`tr[data-index="${index}"]`);
            const total = tableBody.querySelector(`[data-total-index="${index}"]`);
            const validation = tableBody.querySelector(`[data-validation-index="${index}"]`);

            if (!tr || !total || !validation) return;

            tr.classList.toggle("row-invalid", issues.length > 0);
            total.textContent = issues.includes("good count") || issues.includes("reject count")
                ? "—"
                : numberFormat.format(numericValue(row.good_count) + numericValue(row.reject_count));
            validation.textContent = issues.length ? `Check ${issues.join(", ")}` : "Valid";
        });
    }

    function updateMetrics() {
        const metrics = metricsFor(validRows());
        document.querySelector("#metric-output").textContent = numberFormat.format(metrics.output);
        document.querySelector("#metric-rejects").textContent = numberFormat.format(metrics.rejects);
        document.querySelector("#metric-rate").textContent = `${metrics.rate.toFixed(1)}%`;
        document.querySelector("#metric-cycle").textContent = `${metrics.cycle.toFixed(1)} s`;

        const invalidCount = rows.length - validRows().length;
        document.querySelector("#row-count").textContent = invalidCount
            ? `${rows.length} rows · ${invalidCount} need review`
            : `${rows.length} ${rows.length === 1 ? "row" : "rows"}`;
    }

    function renderPivot() {
        const key = pivotBy.value;
        const label = key === "station" ? "Station" : "Shift";
        document.querySelector("#pivot-group-label").textContent = label;

        const groups = new Map();
        for (const row of validRows()) {
            const groupName = String(row[key]).trim();
            if (!groups.has(groupName)) groups.set(groupName, []);
            groups.get(groupName).push(row);
        }

        const body = document.querySelector("#pivot-rows");
        body.replaceChildren();
        document.querySelector("#pivot-empty").hidden = groups.size > 0;

        for (const [groupName, groupRows] of [...groups.entries()].sort(([a], [b]) => a.localeCompare(b))) {
            const metrics = metricsFor(groupRows);
            const tr = document.createElement("tr");
            const values = [
                groupName,
                numberFormat.format(metrics.output),
                numberFormat.format(metrics.rejects),
                `${metrics.rate.toFixed(1)}%`,
                `${metrics.cycle.toFixed(1)} s`
            ];

            values.forEach((value) => {
                const td = document.createElement("td");
                td.textContent = value;
                tr.append(td);
            });
            body.append(tr);
        }
    }

    function refreshDerivedViews() {
        updateRowFeedback();
        updateMetrics();
        renderPivot();
    }

    function parseCSV(text) {
        const input = text.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n");
        const matrix = [];
        let record = [];
        let cell = "";
        let quoted = false;

        for (let index = 0; index < input.length; index += 1) {
            const char = input[index];

            if (quoted) {
                if (char === '"' && input[index + 1] === '"') {
                    cell += '"';
                    index += 1;
                } else if (char === '"') {
                    quoted = false;
                } else {
                    cell += char;
                }
            } else if (char === '"') {
                quoted = true;
            } else if (char === ",") {
                record.push(cell);
                cell = "";
            } else if (char === "\n") {
                record.push(cell);
                if (record.some((value) => value.trim() !== "")) matrix.push(record);
                record = [];
                cell = "";
            } else {
                cell += char;
            }
        }

        record.push(cell);
        if (record.some((value) => value.trim() !== "")) matrix.push(record);
        if (quoted) throw new Error("CSV has an opening quote without a closing quote.");
        if (matrix.length < 2) throw new Error("CSV must include a header and at least one data row.");

        const normalize = (value) => value.trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
        const aliases = {
            date: ["date", "production_date"],
            shift: ["shift"],
            station: ["station", "line", "production_line"],
            good_count: ["good_count", "good", "good_parts", "accepted_count"],
            reject_count: ["reject_count", "rejects", "rejected", "rejected_count"],
            cycle_time_s: ["cycle_time_s", "cycle_time", "cycle_seconds", "cycle_time_seconds"]
        };
        const headers = matrix[0].map(normalize);
        const columns = {};

        for (const field of requiredFields) {
            columns[field] = headers.findIndex((header) => aliases[field].includes(header));
            if (columns[field] < 0) throw new Error(`CSV is missing the required ${field} column.`);
        }

        return matrix.slice(1).map((values) => Object.fromEntries(
            requiredFields.map((field) => [field, (values[columns[field]] ?? "").trim()])
        ));
    }

    function toCSV(records, fields) {
        const escapeCell = (value) => {
            const text = String(value ?? "");
            return /[",\n\r]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
        };
        return [fields.join(","), ...records.map((record) => fields.map((field) => escapeCell(record[field])).join(","))].join("\r\n") + "\r\n";
    }

    function downloadFile(filename, content) {
        const blob = new Blob([content], { type: "text/csv;charset=utf-8" });
        const link = document.createElement("a");
        const url = URL.createObjectURL(blob);
        link.href = url;
        link.download = filename;
        document.body.append(link);
        link.click();
        link.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    }

    function loadImportedFile(file) {
        const reader = new FileReader();
        reader.onload = () => {
            try {
                rows = parseCSV(String(reader.result ?? ""));
                renderTable();
                const invalid = rows.filter((row) => validateRow(row).length > 0).length;
                setStatus(`Loaded ${rows.length} rows from ${file.name}. ${invalid ? `${invalid} row(s) need review.` : "All rows passed validation."}`, invalid ? "error" : "success");
            } catch (error) {
                setStatus(error.message || "Could not read this CSV file.", "error");
            }
        };
        reader.onerror = () => setStatus("The CSV file could not be read.", "error");
        reader.readAsText(file);
    }

    tableBody.addEventListener("input", (event) => {
        const input = event.target.closest("[data-field]");
        if (!input) return;
        const index = Number(input.dataset.index);
        if (!rows[index]) return;
        rows[index][input.dataset.field] = input.value;
        refreshDerivedViews();
    });

    tableBody.addEventListener("click", (event) => {
        const button = event.target.closest("[data-delete-index]");
        if (!button) return;
        const index = Number(button.dataset.deleteIndex);
        rows.splice(index, 1);
        renderTable();
        setStatus("Row removed. Summary and pivot table recalculated.", "success");
    });

    document.querySelector("#csv-file").addEventListener("change", (event) => {
        const file = event.target.files?.[0];
        if (file) loadImportedFile(file);
        event.target.value = "";
    });

    document.querySelector("#load-sample").addEventListener("click", () => {
        rows = sampleRows.map((row) => ({ ...row }));
        renderTable();
        setStatus("Sample LineFX production logs loaded. Replace these examples with your CSV export.", "success");
    });

    document.querySelector("#add-row").addEventListener("click", () => {
        const today = new Date().toISOString().slice(0, 10);
        rows.push({ date: today, shift: "Day", station: "LineFX-01", good_count: "", reject_count: "", cycle_time_s: "" });
        renderTable();
        setStatus("Blank row added. Enter counts and cycle time to validate it.");
        tableBody.querySelector("tr:last-child input")?.focus();
    });

    document.querySelector("#download-template").addEventListener("click", () => {
        const headers = ["date", "shift", "station", "good_count", "reject_count", "cycle_time_s"];
        downloadFile("linefx-production-template.csv", `${headers.join(",")}\r\n`);
    });

    document.querySelector("#export-csv").addEventListener("click", () => {
        const exported = rows.map((row) => {
            const issues = validateRow(row);
            const good = numericValue(row.good_count);
            const rejects = numericValue(row.reject_count);
            const output = Number.isFinite(good) && Number.isFinite(rejects) ? good + rejects : "";
            const rate = output > 0 ? ((rejects / output) * 100).toFixed(2) : "";
            return { ...row, total_count: output, reject_rate_pct: rate, validation: issues.length ? `Check ${issues.join("; ")}` : "Valid" };
        });
        const fields = [...requiredFields, "total_count", "reject_rate_pct", "validation"];
        downloadFile("linefx-production-workbook.csv", toCSV(exported, fields));
        setStatus("Workbook summary exported as CSV.", "success");
    });

    document.querySelector("#pivot-by").addEventListener("change", renderPivot);
    document.querySelectorAll(".print-button").forEach((button) => button.addEventListener("click", () => window.print()));

    renderTable();
    setStatus("Sample data is loaded. Import a LineFX CSV or edit the table to begin.");
})();
