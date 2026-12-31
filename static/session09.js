"use strict";
const L=Lab,$=L.el,base="/api/session/9";let result=null,view="combined",busy=false;
function controls(){$("integrate").disabled=busy||!($("files").files.length||document.querySelectorAll('input[name="session6"]:checked').length);}
$("files").onchange=()=>{$("fileCount").textContent=$("files").files.length?Array.from($("files").files).map(f=>f.name).join(", "):"No files selected.";controls();};
async function sources(){const selected=new Set(Array.from(document.querySelectorAll('input[name="session6"]:checked')).map(x=>x.value));const d=await L.api(base+"/sources");$("sourceList").replaceChildren();if(!d.sources.length)$("sourceList").textContent="No saved Session 6 cleaned files or event logs.";for(const s of d.sources){const label=L.node("label"),input=L.node("input");input.type="checkbox";input.name="session6";input.value=s.id;input.checked=selected.has(s.id);input.onchange=controls;label.append(input,L.node("span",s.type+" · "+s.name));$("sourceList").append(label);}controls();}
$("refreshSources").onclick=()=>L.task($("refreshSources"),sources,"notice");
function renderPreview(){const keys=view==="combined"?["kind","time","sensor_name","value","message","source_file","source_record","prior_source","prior_line","review_flag"]:["source_file","source_record","category","reason","raw_record"];L.header("previewHead",keys);const rows=result?result[view]:[];L.table("previewRows",rows,keys);$("previewCount").textContent=result?rows.length+" preview rows · "+(view==="combined"?result.summary.kept:result.summary.rejected)+" total":"First 200 rows per view";$("combinedTab").classList.toggle("active",view==="combined");$("rejectTab").classList.toggle("active",view==="rejected");}
$("combinedTab").onclick=()=>{view="combined";renderPreview();};$("rejectTab").onclick=()=>{view="rejected";renderPreview();};
$("integrateForm").onsubmit=async e=>{
 e.preventDefault();busy=true;controls();L.badge("status","Processing…");L.notice("notice","");
 try{const d=await L.api(base+"/integrate",{method:"POST",body:new FormData(e.target)});result=d;const s=d.summary;
 for(const [id,key] of Object.entries({read:"rows_read",kept:"kept",rejected:"rejected",duplicates:"duplicates",measurements:"measurements",events:"events",conflicts:"conflicting",invalid:"invalid",malformed:"malformed"}))$(id).textContent=s[key];
 $("barKept").style.width=(s.rows_read?100*s.kept/s.rows_read:0)+"%";$("barReject").style.width=(s.rows_read?100*s.rejected/s.rows_read:0)+"%";$("notes").textContent=s.notes.join(" ");L.table("sourceRows",s.sources,["source_file","read","kept","rejected"]);renderPreview();
 $("downloads").replaceChildren();for(const [name,url] of Object.entries(d.downloads)){const a=L.node("a",name,name==="evidence.zip"?"button primary":"button");a.href=url;a.download=name;$("downloads").append(a);}L.badge("status","Integration complete","good");
 }catch(err){L.badge("status","Run failed","bad");L.notice("notice",err.message+" Previous successful results, if any, remain visible.","error");}finally{busy=false;controls();}
};
renderPreview();sources().catch(e=>L.notice("notice",e.message,"error"));
