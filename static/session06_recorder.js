"use strict";
const $ = id => document.getElementById(id);
const labels = {
  broken_row:"Broken rows", missing_value:"Missing values",
  invalid_timestamp:"Invalid timestamps", non_numeric:"Non-numeric values",
  non_finite:"NaN / infinity", out_of_range:"Outside range"
};
let selected = [], current = null, previewType = "cleaned", busy = false;
function setStatus(message, kind="") {
  $("status").textContent = "● " + message;
  $("status").className = "status " + kind;
}
function node(tag, text, cls) {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text;
  if (cls) e.className = cls;
  return e;
}
function setFiles(items) {
  selected = [...items].filter(f => f.name.toLowerCase().endsWith(".csv"));
  $("fileList").textContent = selected.length ? selected.length + " CSV file(s): " + selected.map(f => f.name).join(", ") : "No CSV files selected.";
  $("run").disabled = busy || !selected.length;
}
$("files").addEventListener("change", e => setFiles(e.target.files));
$("folder").addEventListener("change", e => setFiles(e.target.files));
["dragenter","dragover"].forEach(type => $("drop").addEventListener(type,e=>{e.preventDefault(); $("drop").classList.add("dragging");}));
["dragleave","drop"].forEach(type => $("drop").addEventListener(type,e=>{e.preventDefault(); $("drop").classList.remove("dragging");}));
$("drop").addEventListener("drop", e=>setFiles(e.dataTransfer.files));
async function api(url, options) {
  const response = await fetch(url, options);
  let payload;
  try { payload = await response.json(); }
  catch { throw new Error("Server returned an unexpected response (" + response.status + ")."); }
  if (!response.ok || !payload.success) throw new Error(payload.message || "Request failed.");
  return payload;
}
function tableRows(id, rows, keys, emptyText) {
  const tbody = $(id);
  tbody.replaceChildren();
  if (!rows.length) {
    const tr = node("tr"), td = node("td", emptyText, "empty");
    td.colSpan = keys.length; tr.append(td); tbody.append(tr); return;
  }
  rows.forEach(row => {
    const tr = node("tr");
    keys.forEach(k => tr.append(node("td", row[k] ?? "—")));
    tbody.append(tr);
  });
}
function renderPreview() {
  const isClean = previewType === "cleaned";
  $("cleanTab").classList.toggle("active", isClean);
  $("rejectTab").classList.toggle("active", !isClean);
  $("cleanTab").setAttribute("aria-pressed", String(isClean));
  $("rejectTab").setAttribute("aria-pressed", String(!isClean));
  const keys = isClean ? ["time","sensor_name","value","source_file","line_number"] :
    ["source_file","line_number","raw_row","category","reason"];
  const header = isClean ? ["Timestamp","Sensor","Value","File","Line"] : ["File","Line","Raw row","Category","Reason"];
  const tr = node("tr");
  header.forEach(h=>tr.append(node("th",h)));
  $("previewHead").replaceChildren(tr);
  const rows = current ? current[previewType] : [];
  tableRows("previewBody", rows, keys, "No records in this view.");
  $("rowCount").textContent = current ? rows.length + " of " + (isClean?current.summary.kept:current.summary.rejected) + " rows" : "";
}
$("cleanTab").addEventListener("click",()=>{previewType="cleaned"; renderPreview();});
$("rejectTab").addEventListener("click",()=>{previewType="rejected"; renderPreview();});
function renderTests(tests) {
  $("testResults").replaceChildren();
  tests.forEach(t=>{
    const row=node("div"), title=node("strong",t.name);
    const detail=node("span",(t.passed?"PASS":"FAIL")+(t.actual?" · "+t.actual.join(" / "):" · "+(t.error||"Unexpected result")),t.passed?"good":"bad");
    row.append(title,detail); $("testResults").append(row);
  });
}
function renderResult(data) {
  current = data;
  const s=data.summary;
  $("read").textContent=s.rows_read.toLocaleString();
  $("kept").textContent=s.kept.toLocaleString();
  $("rejected").textContent=s.rejected.toLocaleString();
  $("quality").textContent=s.quality_percent===null?"—":s.quality_percent+"%";
  $("source").textContent=s.source;
  $("ratioKept").style.width=(s.quality_percent??0)+"%";
  $("ratioRejected").style.width=(s.rows_read?100-s.quality_percent:0)+"%";
  $("errors").replaceChildren();
  const max=Math.max(1,...Object.values(s.errors));
  for (const [key,count] of Object.entries(s.errors)) {
    const row=node("div",undefined,"error-line");
    const track=node("div",undefined,"track"), fill=node("div",undefined,"fill");
    fill.style.width=(100*count/max)+"%"; track.append(fill);
    row.append(node("span",labels[key]||key),track,node("span",count,"count")); $("errors").append(row);
  }
  const issues=[...s.issues];
  if (Object.keys(s.range_not_checked).length) issues.push("No configured range for: "+Object.keys(s.range_not_checked).join(", ")+". These readings were still checked for numeric validity.");
  $("issues").hidden=!issues.length; $("issues").textContent=issues.join("\n");
  $("fileCount").textContent=s.files_processed+" file(s)";
  tableRows("fileRows", s.file_reports, ["file","read","kept","rejected"],"No files processed.");
  $("gapCount").textContent=s.expected_interval_seconds===null?"Not checked":s.possible_gap_count+" possible gap(s)";
  $("gapInfo").textContent=s.expected_interval_seconds===null?"No interval configured.":"Gaps greater than 1.5× the configured interval. Indicative only; no readings invented.";
  $("gapTable").hidden=s.expected_interval_seconds===null;
  tableRows("gapRows",s.gap_preview,["sensor_name","previous","next","seconds"],"No gaps found.");
  renderPreview();
  renderTests(data.tests);
  $("downloads").replaceChildren();
  const files={"cleaned_logs.csv":"Cleaned CSV","rejected_logs.csv":"Rejected CSV","summary.json":"Summary JSON","exception_tests.json":"Test results","evidence.zip":"Evidence ZIP"};
  Object.entries(files).forEach(([name,label])=>{
    const link=node("a",label,name==="evidence.zip"?"button primary":"button outline");
    link.href=data.downloads[name]; link.download=name; $("downloads").append(link);
  });
}
async function run(mode) {
  if (busy) return;
  if (mode==="upload"&&!selected.length) return;
  if (mode==="upload" && (selected.length>100||selected.reduce((n,f)=>n+f.size,0)>20*1024*1024)) {
    setStatus("Select fewer or smaller files","failed"); return;
  }
  busy=true;
  $("run").disabled=true; $("cleanSaved").disabled=true;
  setStatus("Processing…","running");
  const form=new FormData();
  form.append("mode",mode);
  form.append("format",$("format").value);
  form.append("ranges",$("ranges").value||"{}");
  if(mode==="recording") form.append("recording_id",$("savedRecording").value);
  form.append("interval",$("interval").value);
  if(mode==="upload") selected.forEach(file=>form.append("files",file));
  try{
    const data=await api("/api/session/6/recorder/clean",{method:"POST",body:form});
    renderResult(data); setStatus(data.summary.issues.length?"Finished with notices":"Completed");
  }catch(error){setStatus("Run failed","failed"); $("issues").hidden=false; $("issues").textContent=error.message+" Previous successful results (if any) remain below.";}
  finally{busy=false; $("run").disabled=!selected.length; updateSavedControls();}
}
$("run").addEventListener("click",()=>run("upload"));
$("cleanSaved").addEventListener("click",()=>run("recording"));
$("tests").addEventListener("click",async()=>{
  $("tests").disabled=true;
  try {const data=await api("/api/session/6/recorder/tests");renderTests(data.tests);}
  catch(error){$("testResults").replaceChildren(node("div",error.message,"bad"));}
  finally{$("tests").disabled=false;}
});
renderPreview();


// Live recording controls. Values come only from the backend.
let liveActive=false, savedRuns=[], bridgeToken="", recordingBusy=false, actionError="";
const phases={
  disconnected:"Disconnected · waiting for data", connecting:"Opening serial port",
  waiting_for_data:"Waiting for actual readings", receiving:"Receiving device input",
  no_recent_data:"No recent data · last values shown", stopping:"Stopping…",
  finished:"Recording stopped"
};
function mmss(seconds){
  const n=Math.max(0,Number(seconds)||0);
  return String(Math.floor(n/60)).padStart(2,"0")+":"+String(Math.floor(n%60)).padStart(2,"0");
}
function liveNotice(text){
  $("liveNotice").hidden=!text; $("liveNotice").textContent=text||"";
}
function updateSavedControls(){
  $("cleanSaved").disabled=busy||liveActive||!$("savedRecording").value;
  const id=$("savedRecording").value;
  $("rawDownload").hidden=!id||id==="all"||liveActive;
  if(id&&id!=="all") $("rawDownload").href="/api/session/6/recorder/recording/raw/"+id;
}
function updateSource(){
  const serial=$("liveSource").value==="serial";
  $("portWrap").hidden=!serial; $("baudWrap").hidden=!serial;
  $("startRecording").disabled=liveActive||recordingBusy||(serial&&!$("livePort").value);
}
function renderLive(s, recordings){
  liveActive=s.active;
  $("liveStatus").textContent=phases[s.phase]||s.phase;
  $("liveStatus").className="tag "+(s.phase==="receiving"?"live-ok":s.phase==="disconnected"?"live-bad":"");
  $("liveTimer").textContent=mmss(s.elapsed_seconds)+" / "+mmss(s.duration_seconds);
  $("recordedRows").textContent=s.rows_written;
  $("malformedRows").textContent=s.malformed_rows;
  tableRows("liveRows",s.latest,["sensor","time","value"],"Waiting for actual data.");
  $("liveEvents").replaceChildren();
  s.events.slice().reverse().forEach(e=>{
    const p=node("p");p.append(node("strong",e.time+" · "),document.createTextNode(e.message));$("liveEvents").append(p);
  });
  if(!s.events.length) $("liveEvents").append(node("p","No recording events.","muted"));
  liveNotice(actionError||s.last_error||s.stop_reason||"");
  ["liveSource","livePort","liveBaud","liveFormat","liveDuration","refreshPorts"].forEach(id=>$(id).disabled=liveActive||recordingBusy);
  $("stopRecording").disabled=!liveActive||recordingBusy;
  if(!liveActive){bridgeToken="";$("bridgeInfo").hidden=true;}
  if(recordings){
    const previous=$("savedRecording").value;
    savedRuns=recordings;
    $("savedRecording").replaceChildren();
    const eligible=recordings.filter(r=>r.state!=="recording");
    if(eligible.length){
      const all=node("option","All saved recordings");all.value="all";$("savedRecording").append(all);
      eligible.forEach(r=>{
        const opt=node("option",(r.started_at||r.run_id.slice(0,8))+" · "+r.state+" · "+r.files.length+" CSV");opt.value=r.run_id;$("savedRecording").append(opt);
      });
      $("savedRecording").value=eligible.some(r=>r.run_id===previous)||previous==="all"?previous:eligible[0].run_id;
    }else{const opt=node("option","No saved recordings");opt.value="";$("savedRecording").append(opt);}
  }
  updateSavedControls();updateSource();
}
let polling=false;
async function pollRecording(){
  if(polling) return;polling=true;
  try{const data=await api("/api/session/6/recorder/recording/status");renderLive(data.status,data.recordings);}
  catch(e){$("liveStatus").textContent="Recorder unavailable";$("startRecording").disabled=true;liveNotice(e.message);}
  finally{polling=false;}
}
async function scanPorts(){
  actionError="";$("refreshPorts").disabled=true;
  try{
    const data=await api("/api/session/6/recorder/recording/ports");
    const old=$("livePort").value;
    $("livePort").replaceChildren();
    const none=node("option",data.ports.length?"Choose a detected port":"No serial ports detected");none.value="";$("livePort").append(none);
    data.ports.forEach(p=>{const o=node("option",p.device+" — "+p.description);o.value=p.device;$("livePort").append(o);});
    if(data.ports.some(p=>p.device===old))$("livePort").value=old;
    else if(data.ports.length===1)$("livePort").value=data.ports[0].device;
  }catch(e){actionError=e.message;liveNotice(actionError);}
  finally{$("refreshPorts").disabled=liveActive;updateSource();}
}
$("refreshPorts").addEventListener("click",scanPorts);
$("liveSource").addEventListener("change",updateSource);
$("livePort").addEventListener("change",updateSource);
$("savedRecording").addEventListener("change",updateSavedControls);
$("startRecording").addEventListener("click",async()=>{
  if(recordingBusy||liveActive)return;
  const minutes=Number($("liveDuration").value);
  if(!Number.isInteger(minutes)||minutes<1||minutes>60){liveNotice("Choose a duration from 1 to 60 minutes.");return;}
  actionError="";recordingBusy=true;updateSource();
  try{
    const data=await api("/api/session/6/recorder/recording/start",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({
      source:$("liveSource").value,port:$("livePort").value,baud:Number($("liveBaud").value),
      wire_format:$("liveFormat").value,duration_seconds:minutes*60
    })});
    bridgeToken=data.bridge_token||"";
    renderLive(data.status);
    if(bridgeToken){$("bridgeToken").textContent=bridgeToken;$("bridgeInfo").hidden=false;}
  }catch(e){actionError=e.message;liveNotice(actionError);}
  finally{recordingBusy=false;updateSource();await pollRecording();}
});
$("stopRecording").addEventListener("click",async()=>{
  if(recordingBusy)return;actionError="";recordingBusy=true;$("stopRecording").disabled=true;
  try{const data=await api("/api/session/6/recorder/recording/stop",{method:"POST"});renderLive(data.status);}
  catch(e){actionError=e.message;liveNotice(actionError);}
  finally{recordingBusy=false;await pollRecording();}
});
updateSource();scanPorts();pollRecording();setInterval(pollRecording,1000);
