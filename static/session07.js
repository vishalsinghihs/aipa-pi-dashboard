"use strict";
const L=Lab,$=L.el,base="/api/session/7";let ready=false;
async function load(){
 const s=await L.api(base+"/status");ready=s.ready;$("schema").textContent=s.schema;
 L.badge("dbStatus",ready?"SQLite ready":"Tables not created",ready?"good":"warn");
 $("addSensor").disabled=!ready;$("export").hidden=!ready;
 if(!ready){$("addReading").disabled=true;return;}
 const r=await L.api(base+"/records?q="+encodeURIComponent($("search").value));
 $("sensorCount").textContent=r.counts.sensors;$("readingCount").textContent=r.counts.readings;$("fkStatus").textContent=r.foreign_keys?"ON":"OFF";
 L.table("sensors",r.sensors,["id","name","unit","min_value","max_value"]);
 L.table("readings",r.readings,["id","sensor","observed_at","value","unit"]);
 const selected=$("sensorId").value;$("sensorId").replaceChildren();
 const none=L.node("option",r.sensors.length?"Select sensor":"Create a sensor first");none.value="";$("sensorId").append(none);
 r.sensors.forEach(row=>{const o=L.node("option",row.name+" ("+row.unit+")");o.value=row.id;$("sensorId").append(o);});
 if(r.sensors.some(x=>String(x.id)===selected))$("sensorId").value=selected;
 $("addReading").disabled=!r.sensors.length;
}
const run=(btn,fn)=>L.task(btn,fn,"notice");
$("create").onclick=()=>run($("create"),async()=>{const d=await L.api(base+"/create",{method:"POST"});await load();L.notice("notice",d.message,"success");});
$("sensorForm").onsubmit=e=>{e.preventDefault();run($("addSensor"),async()=>{const d=await L.api(base+"/sensors",L.json("POST",L.form(e.target)));e.target.reset();await load();L.notice("notice",d.message,"success");});};
$("readingForm").onsubmit=e=>{e.preventDefault();run($("addReading"),async()=>{const d=await L.api(base+"/readings",L.json("POST",L.form(e.target)));$("readingValue").value="";await load();L.notice("notice",d.message,"success");});};
$("searchForm").onsubmit=e=>{e.preventDefault();load().catch(err=>L.notice("notice",err.message,"error"));};
$("refresh").onclick=()=>run($("refresh"),load);
$("runTests").onclick=()=>run($("runTests"),async()=>{const d=await L.api(base+"/tests");$("ruleResults").replaceChildren();$("rulesCount").textContent=d.tests.filter(t=>t.passed).length+"/"+d.tests.length;for(const t of d.tests){const row=L.node("div",undefined,"rule-row");row.append(L.node("strong",t.rule),L.node("span",t.passed?"PASS":"FAIL",t.passed?"good":"bad"),L.node("span",t.result,"muted"));$("ruleResults").append(row);}});
$("observedAt").value=L.localTime();load().catch(e=>L.notice("notice",e.message,"error"));
