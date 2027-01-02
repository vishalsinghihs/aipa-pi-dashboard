"use strict";

const $ = (id) => document.getElementById(id);
const api = "/api/session/10";
let state = null;
let busy = false;
let alive = true;

async function getStatus() {
  const response = await fetch(`${api}/status`, {cache: "no-store"});
  const data = await response.json();
  if (!response.ok || !data.success) throw new Error(data.message || "Could not read Session 10 status.");
  return data;
}

async function send(path, body = {}) {
  const response = await fetch(`${api}/${path}`, {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify(body)
  });
  const data = await response.json();
  if (!response.ok || !data.success) throw new Error(data.message || "Session 10 request failed.");
  return data;
}

function showNotice(message) {
  const notice = $("notice");
  notice.textContent = message;
  notice.hidden = !message;
}

function renderRecent(items) {
  const list = $("recent");
  list.replaceChildren();
  if (!items?.length) {
    const empty = document.createElement("li");
    empty.className = "empty";
    empty.textContent = "No boxes checked yet.";
    list.append(empty);
    return;
  }
  for (const item of items) {
    const row = document.createElement("li");
    const label = document.createElement("span");
    const time = document.createElement("time");
    label.textContent = item.label === "perfect" ? "Perfect box" : item.label === "damaged" ? "Damaged box" : "Check box";
    time.textContent = item.time || "";
    row.append(label, time);
    list.append(row);
  }
}

function render(next) {
  state = next;
  const camera = $("cameraStatus");
  camera.textContent = next.camera_status || "Camera status unavailable";
  camera.className = "status" + (next.frame_fresh ? " live" : next.camera_status?.includes("failed") || next.camera_status?.includes("busy") ? " error" : "");
  $("runStatus").textContent = next.running ? "Inspecting boxes" : "Stopped";
  $("runStatus").className = "status" + (next.running ? " live" : "");
  $("perfect").textContent = String(next.counts?.perfect ?? 0);
  $("damaged").textContent = String(next.counts?.damaged ?? 0);
  $("detail").textContent = next.detail || "";
  $("modelStatus").textContent = next.model_ready ? "Box model ready · Perfect / Damaged" : (next.model_status || "Box model not loaded");

  const result = $("result");
  const names = {perfect: "Perfect box", damaged: "Damaged box", unknown: "Check box", waiting: "Waiting for box"};
  result.textContent = names[next.label] || "Waiting for box";
  result.className = "result " + (next.label || "waiting");
  $("start").disabled = busy || next.running;
  $("stop").disabled = busy || !next.running;
  renderRecent(next.recent);

  const image = $("video");
  if (next.frame_fresh && next.running) {
    image.src = `${api}/frame?t=${Date.now()}`;
    image.hidden = false;
    $("waiting").hidden = true;
  } else {
    image.removeAttribute("src");
    image.hidden = true;
    $("waiting").hidden = false;
  }
}

async function refresh() {
  if (!alive) return;
  try {
    const next = await getStatus();
    render(next);
  } catch (error) {
    showNotice(error.message);
  }
  if (alive) window.setTimeout(refresh, 500);
}

$("start").addEventListener("click", async () => {
  busy = true;
  showNotice("");
  $("start").disabled = true;
  $("stop").disabled = true;
  try {
    const data = await send("start", {
      backend: $("backend").value,
      index: Number($("index").value || 0)
    });
    render(data);
  } catch (error) {
    showNotice(error.message);
  } finally {
    busy = false;
    if (state) render(state);
  }
});

$("stop").addEventListener("click", async () => {
  busy = true;
  showNotice("");
  $("start").disabled = true;
  $("stop").disabled = true;
  try {
    render(await send("stop"));
  } catch (error) {
    showNotice(error.message);
  } finally {
    busy = false;
    if (state) render(state);
  }
});

window.addEventListener("pagehide", () => {
  alive = false;
  if (state?.running) {
    fetch(`${api}/stop`, {method: "POST", headers: {"Content-Type": "application/json"}, body: "{}", keepalive: true}).catch(() => {});
  }
});

refresh();
