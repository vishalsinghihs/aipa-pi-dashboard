"use strict";
const L=Lab,$=L.el,base="/api/session/8";let ready=false,editId=null;
function toggleReason(result,reason){const reject=result.value==="REJECT";reason.disabled=!reject;reason.required=reject;if(!reject)reason.value="";}
$("result").onchange=()=>toggleReason($("result"),$("reason"));$("editResult").onchange=()=>toggleReason($("editResult"),$("editReason"));
function displayStatus(d){ready=d.ready;L.badge("dbStatus",ready?"MySQL ready":d.connected?"Schema setup needed":"MySQL disconnected",ready?"good":"warn");$("dbMessage").textContent=d.message+(d.version?" ("+d.version+")":"");$("adapterMessage").textContent=d.adapter_configured?"Local adapter enabled · hardware unverified":"Local adapter not configured";document.querySelectorAll(".db-required").forEach(b=>b.disabled=!ready);$("export").hidden=!ready;}
async function check(){displayStatus(await L.api(base+"/status"));if(ready)await load();}
async function load(){
 if(!ready)return;const d=await L.api(base+"/records?q="+encodeURIComponent($("search").value));
 $("total").textContent=d.totals.total_parts;$("passed").textContent=d.totals.passed_parts;$("rejected").textContent=d.totals.rejected_parts;$("rate").textContent=d.totals.reject_rate+"%";
 L.badge("consistency",d.consistent?"Tables consistent":"Totals mismatch",d.consistent?"good":"bad");
 L.table("records",d.records,["id","inspection_time","part_number","result","reason","shift_id","source"],(record,td)=>{
   const wrap=L.node("div",undefined,"row-actions"),edit=L.node("button","Edit");edit.type="button";edit.onclick=()=>openEdit(record);wrap.append(edit);
   if(record.source==="MANUAL_TEST"){const del=L.node("button","Delete","danger");del.type="button";del.onclick=()=>{if(confirm("Delete this manual test record and adjust shift totals?"))run(del,async()=>{const r=await L.api(base+"/records/"+record.id,{method:"DELETE"});L.notice("notice","Deleted · "+r.status,"success");await load();});};wrap.append(del);}td.append(wrap);
 });
 L.table("shifts",d.shifts,["shift_id","shift_name","total_parts","passed_parts","rejected_parts"]);L.table("history",d.history,["logged_at","operation","status","details"]);
 if(d.latest_adapter)$("adapterMessage").textContent="Latest adapter inspection timestamp (UTC): "+d.latest_adapter+" · hardware unverified";
}
function openEdit(record){editId=record.id;$("editTitle").textContent="Edit inspection #"+record.id+" · "+record.part_number;$("editResult").value=record.result;$("editReason").value=record.reason||"";toggleReason($("editResult"),$("editReason"));$("editBox").hidden=false;$("editBox").scrollIntoView({block:"nearest"});}
const run=(btn,fn)=>L.task(btn,fn,"notice");
$("connect").onclick=()=>run($("connect"),check);$("refresh").onclick=()=>run($("refresh"),load);$("searchForm").onsubmit=e=>{e.preventDefault();load().catch(e=>L.notice("notice",e.message,"error"));};
$("insertForm").onsubmit=e=>{e.preventDefault();run($("save"),async()=>{const d=await L.api(base+"/records",L.json("POST",L.form(e.target)));$("part").value="";L.notice("notice","Inserted · "+d.status,"success");await load();});};
$("editForm").onsubmit=e=>{e.preventDefault();run($("applyEdit"),async()=>{if(!editId)return;const d=await L.api(base+"/records/"+editId,L.json("PUT",L.form(e.target)));$("editBox").hidden=true;editId=null;L.notice("notice","Updated · "+d.status,"success");await load();});};
$("cancelEdit").onclick=()=>{$("editBox").hidden=true;editId=null;};
$("importForm").onsubmit=e=>{e.preventDefault();run($("import"),async()=>{const d=await L.api(base+"/import",{method:"POST",body:new FormData(e.target)});L.notice("notice",d.inserted+" uploaded rows committed.","success");await load();});};
function test(mode,button){run(button,async()=>{const d=await L.api(base+"/transaction",L.json("POST",{mode}));$("tx").hidden=false;$("txCounts").replaceChildren();for(const [label,counts] of [["Before",d.before],["Pending",d.pending],["After",d.after]]){const item=L.node("div",undefined,"entity");item.append(L.node("strong",label),L.node("div","Total "+counts.total_parts),L.node("div","Passed "+counts.passed_parts+" / rejected "+counts.rejected_parts,"small muted"));$("txCounts").append(item);}$("txResult").textContent=d.status+" · record "+(d.record_present?"present":"absent")+" · "+(d.verified?"Verified":"State changed or verification failed");$("txResult").className=d.verified?"good":"bad";await load();});}
$("commit").onclick=()=>test("commit",$("commit"));$("rollback").onclick=()=>test("rollback",$("rollback"));
$("queryForm").onsubmit=e=>{e.preventDefault();run($("query"),async()=>{const d=await L.api(base+"/query",L.json("POST",{mode:$("queryMode").value}));$("queryText").textContent=d.query+"\nParameters: "+JSON.stringify(d.parameters)+"\nReturned: "+d.rows.length+" (limit "+d.limit+")";const keys=d.rows.length?Object.keys(d.rows[0]):["result"];L.header("queryHead",keys);L.table("queryRows",d.rows,keys);await load();});};
$("when").value=L.localTime();check().catch(e=>L.notice("notice",e.message,"error"));
