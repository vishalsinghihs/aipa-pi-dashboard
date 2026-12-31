(() => {
    "use strict";

    const $ = id => document.getElementById(id);

    const mqttForm = $("mqtt-form");
    const connectBtn = $("connect-btn");
    const disconnectBtn = $("disconnect-btn");
    const mqttPill = $("mqtt-pill");
    const brokerBadge = $("broker-state-badge");
    const pahoWarning = $("paho-warning");

    let pollTimer = null;
    let firmwareCode = "";

    async function api(url, options = {}) {
        const response = await fetch(url, options);
        let data;
        try {
            data = await response.json();
        } catch {
            throw new Error(`Invalid server response (${response.status})`);
        }
        if (!response.ok || !data.success) {
            throw new Error(data.message || "Request failed");
        }
        return data;
    }

    function postJson(body = {}) {
        return {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body)
        };
    }

    function setMsg(id, text, tone = "") {
        const el = $(id);
        el.textContent = text;
        el.className = "toolbar-status" + (tone ? ` is-${tone}` : "");
    }

    function makeCell(text, className = "") {
        const td = document.createElement("td");
        if (className) td.className = className;
        td.textContent = text == null || text === "" ? "—" : String(text);
        return td;
    }

    function makeBadgeCell(text, kind) {
        const td = document.createElement("td");
        const span = document.createElement("span");
        span.className = `badge badge-${kind}`;
        span.textContent = text;
        td.appendChild(span);
        return td;
    }

    function renderConnectionState(status) {
        pahoWarning.hidden = Boolean(status.paho_available);

        const state = status.state || "disconnected";
        const labels = {
            connected: "Connected",
            connecting: "Connecting...",
            disconnected: "Disconnected",
            error: "Connection Error"
        };

        mqttPill.className = `status-pill is-${state}`;
        mqttPill.replaceChildren();
        const dot = document.createElement("i");
        mqttPill.append(dot, ` ${labels[state] || state}`);

        brokerBadge.className = `data-badge is-${state}`;
        brokerBadge.textContent = labels[state] || state;

        connectBtn.disabled = !status.paho_available || state === "connected" || state === "connecting";
        disconnectBtn.disabled = state !== "connected" && state !== "connecting";

        if (status.last_error && state === "error") {
            setMsg("mqtt-status-msg", status.last_error, "error");
        }
    }

    function renderStats(stats) {
        $("metric-received").textContent = String(stats.received ?? 0);
        $("metric-cleaned").textContent = String(stats.cleaned ?? 0);
        $("metric-exceptions").textContent = String(stats.exceptions ?? 0);
        $("metric-duplicates").textContent = String(stats.duplicates ?? 0);
        $("metric-devices").textContent = String(stats.devices ?? 0);
    }

    function renderDevices(devices) {
        const body = $("devices-rows");
        body.replaceChildren();
        if (!devices || !devices.length) {
            const tr = document.createElement("tr");
            const td = makeCell("No ESP32-S3 devices detected yet.", "empty-cell");
            td.colSpan = 9;
            tr.appendChild(td);
            body.appendChild(tr);
            return;
        }

        const cmdDevice = $("cmd-device");
        if (cmdDevice.value === "esp32s3_01" && devices.length === 1 && devices[0].device_id) {
            cmdDevice.value = devices[0].device_id;
        }

        devices.forEach(device => {
            const tr = document.createElement("tr");
            const isOnline = device.state === "online";
            tr.append(
                makeCell(device.device_id),
                makeBadgeCell(device.state || "unknown", isOnline ? "ok" : "warn"),
                makeCell(device.temperature_c),
                makeCell(device.humidity_pct),
                makeCell(device.voltage_v),
                makeCell(device.rssi_dbm),
                makeCell(device.message_count),
                makeCell(device.last_seen),
                makeCell([device.firmware, device.ip].filter(Boolean).join(" / "))
            );
            tr.style.cursor = "pointer";
            tr.title = "Click to target this device for commands";
            tr.addEventListener("click", () => {
                cmdDevice.value = device.device_id;
                setMsg("cmd-status", `Selected target device: ${device.device_id}`);
            });
            body.appendChild(tr);
        });
    }

    function renderCleaned(rows) {
        $("tab-count-cleaned").textContent = String(rows.length);
        const body = $("cleaned-rows");
        body.replaceChildren();
        if (!rows.length) {
            const tr = document.createElement("tr");
            const td = makeCell("No cleaned records yet.", "empty-cell");
            td.colSpan = 9;
            tr.appendChild(td);
            body.appendChild(tr);
            return;
        }

        rows.forEach(row => {
            const tr = document.createElement("tr");
            const statusKind =
                row.status === "OK" ? "ok" :
                row.status === "WARN" ? "warn" :
                row.status === "ALERT" || row.status === "ERROR" ? "error" : "info";
            const noteKind = row.notes === "clean" ? "ok" : "warn";
            tr.append(
                makeCell(row.timestamp),
                makeCell(row.device_id),
                makeCell(row.seq),
                makeCell(row.temperature_c),
                makeCell(row.humidity_pct),
                makeCell(row.voltage_v),
                makeCell(row.rssi_dbm),
                makeBadgeCell(row.status, statusKind),
                makeBadgeCell(row.notes, noteKind)
            );
            body.appendChild(tr);
        });
    }

    function renderRaw(rows) {
        $("tab-count-raw").textContent = String(rows.length);
        const body = $("raw-rows");
        body.replaceChildren();
        if (!rows.length) {
            const tr = document.createElement("tr");
            const td = makeCell("No raw messages received yet.", "empty-cell");
            td.colSpan = 5;
            tr.appendChild(td);
            body.appendChild(tr);
            return;
        }

        rows.forEach(row => {
            const tr = document.createElement("tr");
            const kind =
                row.result === "Cleaned" ? "ok" :
                row.result === "Normalized" ? "info" :
                row.result === "Duplicate Record" ? "warn" : "error";
            tr.append(
                makeCell(row.received_at),
                makeBadgeCell(row.source, row.source === "mqtt" ? "info" : "warn"),
                makeCell(row.topic, "mono-cell"),
                makeBadgeCell(row.result, kind),
                makeCell(row.payload, "mono-cell")
            );
            body.appendChild(tr);
        });
    }

    function renderExceptions(rows) {
        $("tab-count-exceptions").textContent = String(rows.length);
        const body = $("exception-rows");
        body.replaceChildren();
        if (!rows.length) {
            const tr = document.createElement("tr");
            const td = makeCell("No exceptions recorded.", "empty-cell");
            td.colSpan = 5;
            tr.appendChild(td);
            body.appendChild(tr);
            return;
        }

        rows.forEach(row => {
            const tr = document.createElement("tr");
            const kind = row.error_type === "Duplicate Record" ? "warn" : "error";
            tr.append(
                makeCell(row.received_at),
                makeCell(row.device_id),
                makeBadgeCell(row.error_type, kind),
                makeCell(row.reason),
                makeCell(row.payload, "mono-cell")
            );
            body.appendChild(tr);
        });
    }

    async function refresh() {
        try {
            const data = await api("/api/session/6/logs?limit=150");
            renderConnectionState(data.status);
            renderStats(data.status.stats);
            renderDevices(data.status.devices);
            renderCleaned(data.clean_records || []);
            renderRaw(data.raw_messages || []);
            renderExceptions(data.exceptions || []);
        } catch (error) {
            console.warn("Session 06 poll failed:", error);
        }
    }

    async function loadFirmware() {
        try {
            const data = await api("/api/session/6/firmware");
            firmwareCode = data.code || "";
            $("fw-code").textContent = firmwareCode;
        } catch (error) {
            $("fw-code").textContent = `Could not load firmware: ${error.message}`;
        }
    }

    // Form submit: Connect MQTT
    mqttForm.addEventListener("submit", async event => {
        event.preventDefault();
        connectBtn.disabled = true;
        setMsg("mqtt-status-msg", "Connecting to broker...");
        try {
            const data = await api("/api/session/6/connect", postJson({
                host: $("mqtt-host").value.trim(),
                port: Number($("mqtt-port").value),
                topic: $("mqtt-topic").value.trim(),
                client_id: $("mqtt-client-id").value.trim(),
                username: $("mqtt-username").value.trim(),
                password: $("mqtt-password").value,
                use_tls: $("mqtt-tls").checked
            }));
            setMsg("mqtt-status-msg", data.message, "success");
            await refresh();
        } catch (error) {
            setMsg("mqtt-status-msg", error.message, "error");
            await refresh();
        }
    });

    disconnectBtn.addEventListener("click", async () => {
        try {
            const data = await api("/api/session/6/disconnect", postJson());
            setMsg("mqtt-status-msg", data.message);
            await refresh();
        } catch (error) {
            setMsg("mqtt-status-msg", error.message, "error");
        }
    });

    // Remote ESP32-S3 commands
    document.querySelectorAll("[data-cmd]").forEach(button => {
        button.addEventListener("click", async () => {
            const device = $("cmd-device").value.trim();
            if (!device) {
                setMsg("cmd-status", "Enter a target device ID first.", "error");
                return;
            }
            const cmd = button.dataset.cmd;
            const payload = { cmd };
            if (cmd === "set_interval") {
                payload.interval_ms = Number($("cmd-interval").value);
            }
            try {
                const topic = `aipa/session06/${device}/cmd`;
                const data = await api("/api/session/6/publish", postJson({ topic, payload }));
                setMsg("cmd-status", `${data.message}: ${JSON.stringify(payload)}`, "success");
            } catch (error) {
                setMsg("cmd-status", error.message, "error");
            }
        });
    });

    // Simulator buttons
    document.querySelectorAll("[data-sim]").forEach(button => {
        button.addEventListener("click", async () => {
            try {
                const data = await api("/api/session/6/simulate", postJson({
                    mode: button.dataset.sim,
                    device_id: $("cmd-device").value.trim() || "esp32s3_sim"
                }));
                const tone = data.result?.kind === "exception" ? "error" : "success";
                setMsg("sim-status", data.message, tone);
                await refresh();
            } catch (error) {
                setMsg("sim-status", error.message, "error");
            }
        });
    });

    // Clean & save archive
    $("save-archive-btn").addEventListener("click", async () => {
        try {
            const data = await api("/api/session/6/clean", postJson());
            setMsg("archive-status", data.message, "success");
        } catch (error) {
            setMsg("archive-status", error.message, "error");
        }
    });

    $("clear-logs-btn").addEventListener("click", async () => {
        if (!confirm("Clear in-memory MQTT buffers? Saved archive files will be kept.")) return;
        try {
            const data = await api("/api/session/6/clear", postJson());
            setMsg("archive-status", data.message);
            await refresh();
        } catch (error) {
            setMsg("archive-status", error.message, "error");
        }
    });

    // Copy firmware code
    $("copy-fw-btn").addEventListener("click", async () => {
        if (!firmwareCode) return;
        try {
            await navigator.clipboard.writeText(firmwareCode);
            setMsg("fw-status", "ESP32-S3 firmware copied to clipboard.", "success");
        } catch {
            setMsg("fw-status", "Copy blocked by browser; use Download .ino instead.", "error");
        }
    });

    // Tabs
    const tabButtons = document.querySelectorAll(".tab-btn");
    const panels = {
        cleaned: $("panel-cleaned"),
        raw: $("panel-raw"),
        exceptions: $("panel-exceptions")
    };
    tabButtons.forEach(button => {
        button.addEventListener("click", () => {
            const target = button.dataset.tab;
            tabButtons.forEach(btn => {
                const active = btn === button;
                btn.classList.toggle("is-active", active);
                btn.setAttribute("aria-selected", String(active));
            });
            Object.entries(panels).forEach(([key, panel]) => {
                panel.hidden = key !== target;
            });
        });
    });

    // Keep port aligned when toggling TLS
    $("mqtt-tls").addEventListener("change", event => {
        const portInput = $("mqtt-port");
        if (event.target.checked && portInput.value === "1883") {
            portInput.value = "8883";
        } else if (!event.target.checked && portInput.value === "8883") {
            portInput.value = "1883";
        }
    });

    // Initial load & polling
    loadFirmware();
    refresh().then(() => {
        api("/api/session/6/status").then(status => {
            if (status.config) {
                $("mqtt-host").value = status.config.host || "127.0.0.1";
                $("mqtt-port").value = status.config.port || 1883;
                $("mqtt-topic").value = status.config.topic || "aipa/session06/+/logs";
                $("mqtt-client-id").value = status.config.client_id || "";
                $("mqtt-username").value = status.config.username || "";
                $("mqtt-tls").checked = Boolean(status.config.use_tls);
            }
        }).catch(() => {});
    });

    pollTimer = setInterval(refresh, 2000);
    window.addEventListener("beforeunload", () => {
        if (pollTimer) clearInterval(pollTimer);
    });
})();
