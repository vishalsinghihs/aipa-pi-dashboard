(() => {
    "use strict";

    const fields = ["date", "time", "shift", "station", "part_count", "rejects", "cycle_time_s", "status"];
    const statusValues = ["Running", "Stopped", "Changeover", "Maintenance", "Unknown"];
    const storageKey = "edgefx.aipa.session03.production-log.v2";
    const sampleRows = [
        { date: "2026-05-12", time: "08:00", shift: "Day", station: "LineFX-01", part_count: "430", rejects: "12", cycle_time_s: "4.8", status: "Running" },
        { date: "2026-05-12", time: "09:00", shift: "Day", station: "LineFX-01", part_count: "452", rejects: "9", cycle_time_s: "4.6", status: "Running" },
        { date: "2026-05-12", time: "10:00", shift: "Day", station: "LineFX-01", part_count: "417", rejects: "16", cycle_time_s: "4.9", status: "Running" },
        { date: "2026-05-12", time: "16:00", shift: "Evening", station: "LineFX-01", part_count: "398", rejects: "11", cycle_time_s: "5.0", status: "Running" },
        { date: "2026-05-12", time: "17:00", shift: "Evening", station: "LineFX-01", part_count: "406", rejects: "14", cycle_time_s: "4.9", status: "Running" },
        { date: "2026-05-12", time: "18:00", shift: "Evening", station: "LineFX-01", part_count: "0", rejects: "0", cycle_time_s: "", status: "Changeover" }
    ];

    const body = document.querySelector("#log-rows");
    const statusBox = document.querySelector("#workbook-status");
    const numberFormat = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });
    let restoredFromBrowser = false;
    let rows = sampleRows.map((row) => ({ ...row }));

    try {
        const saved = window.localStorage.getItem(storageKey);
        if (saved !== null) {
            const parsed = JSON.parse(saved);
            if (Array.isArray(parsed)) {
                rows = parsed.map((row) => Object.fromEntries(fields.map((field) => [field, String(row?.[field] ?? "")])));
                restoredFromBrowser = true;
            }
        }
    } catch {
        restoredFromBrowser = false;
    }

    function localDate() {
        const date = new Date();
        date.setMinutes(date.getMinutes() - date.getTimezoneOffset());
        return date.toISOString().slice(0, 10);
    }

    function localTime() {
        const date = new Date();
        return `${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;
    }

    function saveRows() {
        try {
            window.localStorage.setItem(storageKey, JSON.stringify(rows));
            return true;
        } catch {
            return false;
        }
    }

    function setStatus(message, tone = "") {
        statusBox.textContent = message;
        statusBox.className = `toolbar-status${tone ? ` is-${tone}` : ""}`;
    }

    function numberValue(value) {
        if (String(value ?? "").trim() === "") return NaN;
        const result = Number(value);
        return Number.isFinite(result) ? result : NaN;
    }

    function normalizeDate(value) {
        const text = String(value ?? "").trim();
        let match = text.match(/^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$/);
        if (match) {
            const normalized = `${match[1]}-${match[2].padStart(2, "0")}-${match[3].padStart(2, "0")}`;
            return isValidDate(normalized) ? normalized : text;
        }

        match = text.match(/^(\d{1,2})[-/](\d{1,2})[-/](\d{4})$/);
        if (match) {
            const normalized = `${match[3]}-${match[2].padStart(2, "0")}-${match[1].padStart(2, "0")}`;
            return isValidDate(normalized) ? normalized : text;
        }
        return text;
    }

    function isValidDate(value) {
        if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
        const parsed = new Date(`${value}T00:00:00Z`);
        return !Number.isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value;
    }

    function normalizeTime(value) {
        const text = String(value ?? "").trim().toUpperCase();
        const match = text.match(/^(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(AM|PM)?$/);
        if (!match) return text;

        let hour = Number(match[1]);
        const minute = Number(match[2]);
        const second = Number(match[3] ?? "0");
        const meridiem = match[4];
        if (minute > 59 || second > 59) return text;

        if (meridiem) {
            if (hour < 1 || hour > 12) return text;
            if (meridiem === "AM" && hour === 12) hour = 0;
            if (meridiem === "PM" && hour !== 12) hour += 12;
        } else if (hour > 23) {
            return text;
        }

        return `${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`;
    }

    function normalizeStatus(value) {
        const text = String(value ?? "").trim();
        return statusValues.find((status) => status.toLowerCase() === text.toLowerCase()) ?? text;
    }

    function validateRow(row) {
        const issues = [];
        const parts = numberValue(row.part_count);
        const rejects = numberValue(row.rejects);
        const cycle = numberValue(row.cycle_time_s);
        const time = normalizeTime(row.time);

        if (!isValidDate(normalizeDate(row.date))) issues.push("date");
        if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(time)) issues.push("time");
        if (!String(row.shift ?? "").trim()) issues.push("shift");
        if (!String(row.station ?? "").trim()) issues.push("station");
        if (!Number.isInteger(parts) || parts < 0) issues.push("part count");
        if (!Number.isInteger(rejects) || rejects < 0) issues.push("rejects");
        if (Number.isInteger(parts) && Number.isInteger(rejects) && rejects > parts) issues.push("rejects above count");
        if (parts > 0 && (!Number.isFinite(cycle) || cycle <= 0)) issues.push("cycle time");
        if (parts === 0 && Number.isFinite(cycle) && cycle < 0) issues.push("cycle time");
        if (!statusValues.includes(normalizeStatus(row.status))) issues.push("status");
        return issues;
    }

    function validRows() {
        return rows.filter((row) => validateRow(row).length === 0);
    }

    function metricsFor(sourceRows) {
        let parts = 0;
        let rejects = 0;
        let cycleSum = 0;
        let cycleWeight = 0;
        for (const row of sourceRows) {
            const count = numberValue(row.part_count);
            const rejected = numberValue(row.rejects);
            const cycle = numberValue(row.cycle_time_s);
            parts += count;
            rejects += rejected;
            if (count > 0 && Number.isFinite(cycle)) {
                cycleSum += cycle * count;
                cycleWeight += count;
            }
        }
        return {
            parts,
            rejects,
            rejectPercent: parts ? (rejects / parts) * 100 : 0,
            averageCycle: cycleWeight ? cycleSum / cycleWeight : 0
        };
    }

    function hourKey(row) {
        return `${row.date} ${normalizeTime(row.time).slice(0, 2)}:00`;
    }

    function groupRows(sourceRows, keyFunction) {
        const groups = new Map();
        for (const row of sourceRows) {
            const key = keyFunction(row);
            if (!groups.has(key)) groups.set(key, []);
            groups.get(key).push(row);
        }
        return [...groups.entries()].sort(([a], [b]) => a.localeCompare(b));
    }

    function hourlySummaryMap() {
        return new Map(groupRows(validRows(), hourKey).map(([hour, grouped]) => [hour, metricsFor(grouped)]));
    }

    function appendTextCell(tr, value, className = "") {
        const cell = document.createElement("td");
        if (className) cell.className = className;
        cell.textContent = value;
        tr.append(cell);
    }

    function makeInput(row, index, field, type = "text", step = "") {
        const input = document.createElement("input");
        input.type = type;
        input.value = row[field] ?? "";
        input.dataset.index = String(index);
        input.dataset.field = field;
        input.setAttribute("aria-label", `${field.replaceAll("_", " ")} row ${index + 1}`);
        if (type === "number") {
            input.min = "0";
            if (step) input.step = step;
        }
        return input;
    }

    function makeStatusSelect(row, index) {
        const select = document.createElement("select");
        select.dataset.index = String(index);
        select.dataset.field = "status";
        select.setAttribute("aria-label", `status row ${index + 1}`);
        const current = normalizeStatus(row.status);
        if (current && !statusValues.includes(current)) {
            const invalid = document.createElement("option");
            invalid.value = current;
            invalid.textContent = `Invalid: ${current}`;
            select.append(invalid);
        }
        for (const status of statusValues) {
            const option = document.createElement("option");
            option.value = status;
            option.textContent = status;
            select.append(option);
        }
        select.value = current;
        return select;
    }

    function renderTable() {
        body.replaceChildren();
        rows.forEach((row, index) => {
            const tr = document.createElement("tr");
            tr.dataset.index = String(index);
            const definitions = [
                ["date", "date"], ["time", "time"], ["shift", "text"], ["station", "text"],
                ["part_count", "number", "1"], ["rejects", "number", "1"], ["cycle_time_s", "number", "0.1"]
            ];
            for (const [field, type, step] of definitions) {
                const cell = document.createElement("td");
                cell.append(makeInput(row, index, field, type, step));
                tr.append(cell);
            }

            const rejectCell = document.createElement("td");
            rejectCell.className = "calculated-cell";
            rejectCell.dataset.rejectIndex = String(index);
            tr.append(rejectCell);

            const averageCell = document.createElement("td");
            averageCell.className = "calculated-cell";
            averageCell.dataset.averageIndex = String(index);
            tr.append(averageCell);

            const hourlyCell = document.createElement("td");
            hourlyCell.className = "calculated-cell";
            hourlyCell.dataset.hourlyIndex = String(index);
            tr.append(hourlyCell);

            const statusCell = document.createElement("td");
            statusCell.append(makeStatusSelect(row, index));
            tr.append(statusCell);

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
            body.append(tr);
        });
        refreshDerivedViews();
    }

    function updateRowFeedback() {
        const hourlySummaries = hourlySummaryMap();
        rows.forEach((row, index) => {
            const issues = validateRow(row);
            const tr = body.querySelector(`tr[data-index="${index}"]`);
            const rejectCell = body.querySelector(`[data-reject-index="${index}"]`);
            const averageCell = body.querySelector(`[data-average-index="${index}"]`);
            const hourlyCell = body.querySelector(`[data-hourly-index="${index}"]`);
            const validation = body.querySelector(`[data-validation-index="${index}"]`);
            if (!tr || !rejectCell || !averageCell || !hourlyCell || !validation) return;
            const parts = numberValue(row.part_count);
            const rejects = numberValue(row.rejects);
            const rejectPercent = parts > 0 && Number.isFinite(rejects) ? (rejects / parts) * 100 : 0;
            const hourly = issues.length ? null : hourlySummaries.get(hourKey(row));
            tr.classList.toggle("row-invalid", issues.length > 0);
            rejectCell.textContent = Number.isFinite(rejectPercent) ? `${rejectPercent.toFixed(1)}%` : "—";
            averageCell.textContent = hourly ? `${hourly.averageCycle.toFixed(1)} s` : "—";
            hourlyCell.textContent = hourly ? numberFormat.format(hourly.parts) : "—";
            validation.textContent = issues.length ? `Check ${issues.join(", ")}` : "Valid";
        });
    }

    function updateMetrics() {
        const metrics = metricsFor(validRows());
        document.querySelector("#metric-parts").textContent = numberFormat.format(metrics.parts);
        document.querySelector("#metric-rejects").textContent = numberFormat.format(metrics.rejects);
        document.querySelector("#metric-rate").textContent = `${metrics.rejectPercent.toFixed(1)}%`;
        document.querySelector("#metric-cycle").textContent = `${metrics.averageCycle.toFixed(1)} s`;
        const invalid = rows.length - validRows().length;
        document.querySelector("#row-count").textContent = invalid
            ? `${rows.length} rows · ${invalid} need review`
            : `${rows.length} ${rows.length === 1 ? "row" : "rows"}`;
    }

    function addPivotRows(targetId, emptyId, groups) {
        const target = document.querySelector(targetId);
        target.replaceChildren();
        document.querySelector(emptyId).hidden = groups.length > 0;
        for (const [label, grouped] of groups) {
            const metrics = metricsFor(grouped);
            const tr = document.createElement("tr");
            appendTextCell(tr, label, "pivot-name");
            appendTextCell(tr, numberFormat.format(metrics.parts));
            appendTextCell(tr, numberFormat.format(metrics.rejects));
            appendTextCell(tr, `${metrics.rejectPercent.toFixed(1)}%`);
            appendTextCell(tr, `${metrics.averageCycle.toFixed(1)} s`);
            target.append(tr);
        }
    }

    function renderChart(hourGroups) {
        const chart = document.querySelector("#hourly-chart");
        chart.replaceChildren();
        document.querySelector("#chart-empty").hidden = hourGroups.length > 0;
        if (!hourGroups.length) return;

        const maxParts = Math.max(1, ...hourGroups.map(([, grouped]) => metricsFor(grouped).parts));
        for (const [hour, grouped] of hourGroups) {
            const metrics = metricsFor(grouped);
            const good = metrics.parts - metrics.rejects;
            const row = document.createElement("div");
            row.className = "chart-row";
            const label = document.createElement("span");
            label.className = "chart-hour";
            label.textContent = hour;
            const track = document.createElement("div");
            track.className = "chart-track";
            const goodBar = document.createElement("span");
            goodBar.className = "chart-good-bar";
            goodBar.style.width = `${(good / maxParts) * 100}%`;
            const rejectBar = document.createElement("span");
            rejectBar.className = "chart-reject-bar";
            rejectBar.style.width = `${(metrics.rejects / maxParts) * 100}%`;
            track.append(goodBar, rejectBar);
            const total = document.createElement("span");
            total.className = "chart-total";
            total.textContent = `${numberFormat.format(metrics.parts)} parts · ${numberFormat.format(metrics.rejects)} rejects`;
            row.append(label, track, total);
            chart.append(row);
        }
    }

    function refreshDerivedViews() {
        updateRowFeedback();
        updateMetrics();
        const valid = validRows();
        const hours = groupRows(valid, hourKey);
        const shifts = groupRows(valid, (row) => row.shift.trim() || "Unassigned");
        addPivotRows("#hour-pivot-rows", "#hour-pivot-empty", hours);
        addPivotRows("#shift-pivot-rows", "#shift-pivot-empty", shifts);
        renderChart(hours);
    }

    function parseCSV(text) {
        const input = text.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n");
        const records = [];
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
                if (record.some((value) => value.trim())) records.push(record);
                record = [];
                cell = "";
            } else {
                cell += char;
            }
        }
        record.push(cell);
        if (record.some((value) => value.trim())) records.push(record);
        if (quoted) throw new Error("CSV contains a quote that was not closed.");
        if (records.length < 2) throw new Error("CSV needs a header and at least one production row.");

        const normalize = (value) => value.trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
        const headers = records[0].map(normalize);
        const aliases = {
            date: ["date", "production_date"],
            time: ["time", "clock_time"],
            shift: ["shift", "shift_name"],
            station: ["station", "line", "production_line"],
            part_count: ["part_count", "parts", "parts_count", "count", "total_parts", "production_count"],
            rejects: ["rejects", "reject_count", "rejected", "rejected_count"],
            cycle_time_s: ["cycle_time_s", "cycle_time", "cycle_seconds", "cycle_time_seconds"],
            status: ["status", "line_status"]
        };
        const columns = {};
        for (const field of fields) columns[field] = headers.findIndex((header) => aliases[field].includes(header));
        if (columns.part_count < 0 || columns.rejects < 0 || columns.cycle_time_s < 0 || columns.time < 0) {
            throw new Error("CSV needs time, part_count, rejects and cycle_time_s columns. Download the template for the full format.");
        }

        return records.slice(1).map((values) => {
            const valueAt = (field) => columns[field] < 0 ? "" : (values[columns[field]] ?? "").trim();
            const rawDate = valueAt("date");
            return {
                date: normalizeDate(rawDate) || localDate(),
                time: normalizeTime(valueAt("time")),
                shift: valueAt("shift") || "Unassigned",
                station: valueAt("station") || "LineFX-01",
                part_count: valueAt("part_count"),
                rejects: valueAt("rejects"),
                cycle_time_s: valueAt("cycle_time_s"),
                status: normalizeStatus(valueAt("status") || "Unknown")
            };
        });
    }

    function isBlankRow(row) {
        const noReading = ["part_count", "rejects", "cycle_time_s"].every((field) => String(row[field] ?? "").trim() === "");
        return noReading && normalizeStatus(row.status) === "Unknown";
    }

    function cleanRows() {
        const originalCount = rows.length;
        const seen = new Set();
        const cleaned = [];
        let blankCount = 0;
        let duplicateCount = 0;

        for (const source of rows) {
            const row = Object.fromEntries(fields.map((field) => [field, String(source[field] ?? "").trim()]));
            if (isBlankRow(row)) {
                blankCount += 1;
                continue;
            }

            row.date = normalizeDate(row.date);
            row.time = normalizeTime(row.time);
            row.status = normalizeStatus(row.status);
            const key = JSON.stringify(fields.map((field) => row[field]));
            if (seen.has(key)) {
                duplicateCount += 1;
                continue;
            }
            seen.add(key);
            cleaned.push(row);
        }

        rows = cleaned;
        renderTable();
        const saved = saveRows();
        setStatus(`Cleaned ${originalCount} rows. Removed ${blankCount} blank and ${duplicateCount} duplicate rows. Date and time formats standardized.${saved ? " Saved in this browser." : " Export a CSV to keep the cleaned sheet."}`, saved ? "success" : "error");
    }

    function csvEscape(value) {
        const text = String(value ?? "");
        return /[",\n\r]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
    }

    function downloadCSV(filename, records, headers) {
        const content = [headers.join(","), ...records.map((row) => headers.map((header) => csvEscape(row[header])).join(","))].join("\r\n") + "\r\n";
        const link = document.createElement("a");
        const url = URL.createObjectURL(new Blob([content], { type: "text/csv;charset=utf-8" }));
        link.href = url;
        link.download = filename;
        document.body.append(link);
        link.click();
        link.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    }

    function loadFile(file) {
        const reader = new FileReader();
        reader.onload = () => {
            try {
                rows = parseCSV(String(reader.result ?? ""));
                renderTable();
                const invalid = rows.filter((row) => validateRow(row).length > 0).length;
                const saved = saveRows();
                setStatus(`Imported ${rows.length} rows from ${file.name}. ${invalid ? `${invalid} need correction.` : "All rows are valid."}${saved ? " Saved in this browser." : " CSV backup recommended because browser storage is unavailable."}`, invalid || !saved ? "error" : "success");
            } catch (error) {
                setStatus(error.message || "Could not read this CSV file.", "error");
            }
        };
        reader.onerror = () => setStatus("The CSV file could not be read.", "error");
        reader.readAsText(file);
    }

    const handleRowEdit = (event) => {
        const input = event.target.closest("[data-field]");
        if (!input) return;
        const index = Number(input.dataset.index);
        if (!rows[index]) return;
        rows[index][input.dataset.field] = input.value;
        refreshDerivedViews();
        if (!saveRows()) setStatus("Browser storage is unavailable. Export the cleaned CSV to keep these edits.", "error");
    };
    body.addEventListener("input", handleRowEdit);
    body.addEventListener("change", handleRowEdit);

    body.addEventListener("click", (event) => {
        const remove = event.target.closest("[data-delete-index]");
        if (!remove) return;
        rows.splice(Number(remove.dataset.deleteIndex), 1);
        renderTable();
        setStatus(saveRows() ? "Row removed and saved." : "Row removed. Export a CSV to keep this change.", "success");
    });

    document.querySelector("#csv-file").addEventListener("change", (event) => {
        const file = event.target.files?.[0];
        if (file) loadFile(file);
        event.target.value = "";
    });

    document.querySelector("#record-form").addEventListener("submit", (event) => {
        event.preventDefault();
        const row = {
            date: document.querySelector("#record-date").value,
            time: normalizeTime(document.querySelector("#record-time").value),
            shift: document.querySelector("#record-shift").value,
            station: document.querySelector("#record-station").value.trim(),
            part_count: document.querySelector("#record-parts").value,
            rejects: document.querySelector("#record-rejects").value,
            cycle_time_s: document.querySelector("#record-cycle").value,
            status: document.querySelector("#record-status").value
        };
        const issues = validateRow(row);
        if (issues.length) {
            setStatus(`Reading not saved. Check ${issues.join(", ")}.`, "error");
            return;
        }
        rows.push(row);
        renderTable();
        const saved = saveRows();
        event.currentTarget.reset();
        document.querySelector("#record-date").value = localDate();
        document.querySelector("#record-time").value = localTime();
        document.querySelector("#record-station").value = "LineFX-01";
        setStatus(saved ? "Production reading added and saved in this browser." : "Reading added. Export the workbook CSV to keep it after leaving this page.", saved ? "success" : "error");
    });

    document.querySelector("#load-sample").addEventListener("click", () => {
        if (!window.confirm("Replace the workbook with sample data? Export your current records first if you need a backup.")) return;
        rows = sampleRows.map((row) => ({ ...row }));
        renderTable();
        setStatus(saveRows() ? "Sample data loaded and saved in this browser." : "Sample data loaded. Export a CSV to keep it.", "success");
    });

    document.querySelector("#add-row").addEventListener("click", () => {
        rows.push({ date: localDate(), time: localTime(), shift: "Day", station: "LineFX-01", part_count: "", rejects: "", cycle_time_s: "", status: "Unknown" });
        renderTable();
        saveRows();
        body.querySelector("tr:last-child input")?.focus();
        setStatus("Blank row added. Enter the LineFX reading and choose a valid status.");
    });

    document.querySelector("#clean-rows").addEventListener("click", cleanRows);
    document.querySelector("#save-workbook").addEventListener("click", () => {
        const saved = saveRows();
        setStatus(saved ? `Saved ${rows.length} rows in this browser.` : "Browser storage is unavailable. Export the cleaned CSV to save a copy.", saved ? "success" : "error");
    });
    document.querySelector("#clear-logs").addEventListener("click", () => {
        if (!window.confirm("Clear all saved production rows from this browser? Export a backup first if needed.")) return;
        rows = [];
        try { window.localStorage.removeItem(storageKey); } catch { /* Keep the in-page clear even if storage is blocked. */ }
        renderTable();
        setStatus("Saved production rows cleared from this browser.", "success");
    });

    document.querySelector("#download-template").addEventListener("click", () => {
        downloadCSV("linefx-production-template.csv", [], fields);
    });

    document.querySelector("#export-csv").addEventListener("click", () => {
        const hours = hourlySummaryMap();
        const exported = rows.map((row) => {
            const issues = validateRow(row);
            const parts = numberValue(row.part_count);
            const rejects = numberValue(row.rejects);
            const percent = parts > 0 && Number.isFinite(rejects) ? ((rejects / parts) * 100).toFixed(2) : "";
            const hour = isValidDate(normalizeDate(row.date)) && /^([01]\d|2[0-3]):[0-5]\d$/.test(normalizeTime(row.time)) ? hourKey(row) : "";
            const hourly = hours.get(hour);
            return {
                ...row,
                reject_percentage: percent,
                average_cycle_time_s: hourly?.averageCycle.toFixed(2) ?? "",
                hourly_total: hourly ? hourly.parts : "",
                validation: issues.length ? `Check ${issues.join("; ")}` : "Valid"
            };
        });
        const headers = [...fields, "reject_percentage", "average_cycle_time_s", "hourly_total", "validation"];
        downloadCSV("linefx-cleaned-production-log.csv", exported, headers);
        setStatus("Cleaned workbook exported with formulas and validation results.", "success");
    });

    document.querySelectorAll(".print-button").forEach((button) => button.addEventListener("click", () => window.print()));
    document.querySelector("#record-date").value = localDate();
    document.querySelector("#record-time").value = localTime();
    renderTable();
    setStatus(restoredFromBrowser
        ? `Restored ${rows.length} production rows saved in this browser.`
        : "Sample data is loaded. Import a LineFX CSV or enter a production reading.", restoredFromBrowser ? "success" : "");
})();
