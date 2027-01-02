'use strict';
const $=id=>document.getElementById(id),BASE='/api/session/10';
const fmt=(v,d=2)=>v==null?'—':typeof v==='number'?Number(v.toFixed(d)).toLocaleString():String(v);
let last=null,selected='',pending=false,frameBusy=false,oldUrl=null,settingsLoaded=false,pollBusy=false,revision=0;
async function api(path,data){
 const options={cache:'no-store'};if(data!==undefined){options.method='POST';options.headers={'Content-Type':'application/json'};options.body=JSON.stringify(data);}
 const r=await fetch(BASE+path,options);const out=await r.json();if(!r.ok||!out.success)throw new Error(out.message||'Request failed');return out;
}
function notice(text,error=false){$('notice').hidden=!text;$('notice').textContent=text;$('notice').className=error?'error':'';}
function settings(){return {roi:['left','top','right','bottom'].map(k=>Number($(k).value)/100),direction:$('direction').value,threshold:Number($('threshold').value),min_area:Number($('min_area').value)/100,distance_m:Number($('distance_m').value),gate1:Number($('gate1').value)/100,gate2:Number($('gate2').value)/100};}
function setSettings(c){['left','top','right','bottom'].forEach((k,i)=>{$(k).value=Math.round(c.roi[i]*100);});$('direction').value=c.direction;$('threshold').value=c.threshold;$('min_area').value=100*c.min_area;$('distance_m').value=c.distance_m;$('gate1').value=100*c.gate1;$('gate2').value=100*c.gate2;}
function table(id,rows,cols){const root=$(id);root.replaceChildren();if(!rows.length){root.textContent='No recorded data.';return;}const t=document.createElement('table'),h=t.createTHead().insertRow();for(const [,label] of cols){const th=document.createElement('th');th.textContent=label;h.append(th);}const b=t.createTBody();for(const row of rows){const tr=b.insertRow();for(const [key] of cols)tr.insertCell().textContent=fmt(row[key]);}root.append(t);}
const colours=['#166d91','#cc6244','#26966c','#8877b3','#d3a43b','#77909f'];
function chart(id,rows,key,xkey,unit,mode='line'){
 const canvas=$(id);const w=Math.max(240,canvas.clientWidth),h=220,dpr=Math.min(2,window.devicePixelRatio||1);canvas.width=w*dpr;canvas.height=h*dpr;const c=canvas.getContext('2d');if(!c)return;c.scale(dpr,dpr);c.font='11px system-ui';c.fillStyle='#647588';
 const vals=rows.map(r=>r[key]).filter(v=>typeof v==='number'&&Number.isFinite(v));if(!vals.length){c.fillText('Waiting for verified data.',20,40);return;}
 if(mode==='bar'&&xkey==='reason'){const shown=rows.slice(0,7),max=Math.max(...vals,1),start=Math.min(180,w*.48);shown.forEach((row,i)=>{const y=20+i*26;c.fillStyle='#193247';c.fillText(String(row[xkey]).slice(0,w>400?30:15),3,y+13);c.fillStyle=colours[0];const width=(w-start-33)*row[key]/max;c.fillRect(start,y,width,15);c.fillStyle='#193247';c.fillText(row[key],start+width+3,y+12);});c.fillText('Rejected parts',start,211);return;}
 if(mode==='pie'){const total=vals.reduce((a,b)=>a+b,0);if(!total){c.fillText('No known rejects.',20,40);return;}let angle=-Math.PI/2;const cx=w*.29,cy=103,r=Math.min(72,w*.22);rows.forEach((row,i)=>{const end=angle+2*Math.PI*row[key]/total;c.fillStyle=colours[i%colours.length];c.beginPath();c.moveTo(cx,cy);c.arc(cx,cy,r,angle,end);c.closePath();c.fill();if(i<7){c.fillRect(w*.56,23+i*24,11,11);c.fillStyle='#193247';c.fillText(String(row[xkey]).slice(0,17)+' '+(100*row[key]/total).toFixed(1)+'%',w*.56+16,33+i*24);}angle=end;});return;}
 const lo=0,hi=Math.max(1,Math.max(...vals)*1.08),L=55,R=w-10,T=24,B=h-48;
 const Y=v=>B-(v-lo)/(hi-lo)*(B-T);const dx=(R-L)/Math.max(1,rows.length);
 let timestamps=rows.map(r=>Date.parse(r[xkey])),timeAxis=mode==='line'&&timestamps.every(Number.isFinite);let first=timestamps[0],end=timestamps.at(-1);
 const X=i=>timeAxis&&end>first?L+(R-L)*(timestamps[i]-first)/(end-first):L+dx*(i+.5);
 c.fillText(unit||'Unknown unit',L,12);c.textAlign='right';
 for(let i=0;i<=4;i++){const v=hi*i/4,y=Y(v);c.strokeStyle='#e1e8ed';c.beginPath();c.moveTo(L,y);c.lineTo(R,y);c.stroke();c.fillStyle='#647588';c.fillText(Number(v.toPrecision(3)),L-6,y+4);}
 c.textAlign='center';const n=rows.length,ticks=n<5?Array.from({length:n},(_,i)=>i):[...new Set([0,Math.floor((n-1)/2),n-1])];
 for(const i of ticks){const label=String(rows[i][xkey]);c.fillText(label.includes('T')&&label.endsWith('Z')?label.slice(11,16):label.slice(0,13),Math.max(50,Math.min(w-39,X(i))),B+17);}
 c.fillText(xkey==='time'?'Time (UTC)':'Reason',(L+R)/2,B+35);c.fillStyle=colours[0];c.strokeStyle=colours[0];c.lineWidth=2;
 if(mode==='bar'){rows.forEach((r,i)=>{if(r[key]!=null)c.fillRect(X(i)-dx*.3,Y(r[key]),dx*.6,B-Y(r[key]));});}
 else {let open=false;c.beginPath();rows.forEach((r,i)=>{if(r[key]==null){open=false;return;}if(open)c.lineTo(X(i),Y(r[key]));else{c.moveTo(X(i),Y(r[key]));open=true;}});c.stroke();if(n<80)rows.forEach((r,i)=>{if(r[key]!=null){c.beginPath();c.arc(X(i),Y(r[key]),2.5,0,Math.PI*2);c.fill();}});}
}
function render(d){
 last=d;const s=d.status,r=d.report,q=r?.summary,t=s.telemetry;
 if(!settingsLoaded){setSettings(s.config);settingsLoaded=true;}
 $('cameraStatus').textContent=s.camera_status;$('cameraStatus').classList.toggle('active',!!s.frame_fresh);$('recording').textContent=s.recording?'● Recording':'Not recording';$('recording').classList.toggle('active',s.recording);
 $('objects').textContent='Visible foreground objects: '+(s.preview?fmt(s.detected):'—');$('waiting').hidden=s.frame_fresh&&!!oldUrl;if(!s.frame_fresh){$('video').hidden=true;$('waiting').hidden=false;$('waiting').textContent=s.camera_status;}
 $('calibration').textContent=s.reference_ready?'Empty belt reference captured. Keep camera and lighting fixed.':'Empty belt reference required (belt stationary and empty).';
 $('qualityHint').textContent=s.model.status;
 $('modelInfo').textContent=s.model.ready?'Model: '+s.model.path+' · Classes: Damaged, Perfect · Runtime: '+s.model.runtime+' · Confidence threshold: '+fmt(100*s.model.threshold)+'% · SHA-256 '+s.model.sha256:'Included model file: '+s.model.path+' · Waiting to load a TFLite runtime and verify the model checksum.';
 $('loadModel').disabled=s.recording||s.model_loading;
 table('tracks',s.tracks||[],[['id','Track'],['result','Quality'],['confidence','Confidence (0–1)'],['reason','Reason'],['counted','Counted']]);
 $('belt').textContent=t.speed==null?'—':fmt(t.speed,3)+' '+t.unit;$('mqttStatus').textContent=t.status+(t.speed==null?' · speed unavailable':'');$('transit').textContent=s.transit_speed==null?'—':fmt(s.transit_speed,3)+' m/s';$('controllerCount').textContent=fmt(t.count);$('controllerRejects').textContent=fmt(t.rejects);
 $('lastEvent').textContent=s.last_event?('Last counted ID '+s.last_event.track_id+' · '+s.last_event.result+' · '+s.last_event.reason):'No camera inspection events in current run.';
 $('open').disabled=s.camera_owned;$('close').disabled=!s.camera_owned;$('index').disabled=s.camera_owned;$('backend').disabled=s.camera_owned;$('empty').disabled=!s.frame_fresh||s.recording;$('apply').disabled=s.recording;
 $('start').disabled=!s.frame_fresh||!s.reference_ready||!s.model.ready||s.recording||s.model_loading;$('stop').disabled=!s.recording;$('mqttStart').disabled=t.active||s.recording;$('mqttStop').disabled=!t.active||s.recording;$('loadModel').disabled=s.recording||s.model_loading||s.model.ready;
 for(const id of ['left','top','right','bottom','direction','threshold','min_area','distance_m','gate1','gate2','runLabel'])$(id).disabled=s.recording;
 for(const k of ['total','passed','rejected','unknown'])$(k).textContent=fmt(q?.[k]);
 $('ppm').textContent=fmt(q?.last_minute);$('rate').textContent=q?.reject_pct==null?'—':fmt(q.reject_pct)+'%';
 $('summaryNote').textContent=q?'Run '+q.label+' · '+q.quality+' · '+(q.end_reason||'running')+' · '+fmt(q.duration_seconds,1)+' s · Average throughput '+fmt(q.average_parts_min)+' parts/min · '+(q.unknown?'Unknown quality present; reject percentage unavailable.':'No Unknown events in this run (model accuracy requires validation).'):'Waiting for a recorded run. Unknown is neither Perfect nor Damaged.';
 const sel=$('runs');const value=selected||'';sel.replaceChildren(new Option('Current run',''));d.runs.forEach(run=>sel.append(new Option('Run '+run.label+' · '+new Date(run.started*1000).toLocaleString()+(run.ended?'':' (active)'),run.id)));sel.value=value;
 chart('chartMinute',r?.minutes||[],'count','time','Parts/minute');
 chart('chartReject',r?.cumulative||[],'rejects','time','Rejected parts');
 chart('chartReasons',r?.summary.reasons||[],'count','reason','Rejected parts','bar');
 chart('chartSpeed',r?.speed||[],'speed','time',q?.belt_speed_unit||t.unit||'Speed');
 chart('chartHour',r?.hours||[],'count','time','Parts/hour','bar');
 chart('chartRate',r?.minutes||[],'reject_pct','time','Reject %');
 chart('chartShare',r?.summary.reasons||[],'count','reason','Share %','pie');
 chart('chartTransit',r?.transit||[],'speed','time','m/s (part transit)');
 table('comparison',d.comparison,[['label','Run'],['quality','Quality method'],['duration_seconds','Duration (s)'],['total','Parts'],['average_parts_min','Avg parts/min'],['rejected','Rejects'],['unknown','Unknown'],['reject_pct','Reject %'],['belt_speed_mean','Controller mean speed'],['belt_speed_unit','Unit'],['transit_mps_mean','Part transit m/s']]);
 table('events',r?.events||[],[['time','Time UTC'],['track_id','Track'],['result','Result'],['reason','Reason'],['confidence','Model confidence (0–1)'],['transit_mps','Part transit m/s']]);
 const a=$('export'),csv=$('csv');if(q?.ended){csv.href=BASE+'/export/'+q.id+'/csv';csv.classList.remove('disabled');csv.setAttribute('aria-disabled','false');a.href=BASE+'/export/'+q.id;a.textContent='Download Run '+q.label+' chart pack (.zip)';a.classList.remove('disabled');a.setAttribute('aria-disabled','false');}else{csv.removeAttribute('href');csv.classList.add('disabled');csv.setAttribute('aria-disabled','true');a.removeAttribute('href');a.textContent='Stop a recorded run to enable chart pack';a.classList.add('disabled');a.setAttribute('aria-disabled','true');}
}
async function poll(){if(pending||pollBusy)return;pollBusy=true;const v=revision;try{const result=await api('/status'+(selected?'?run='+encodeURIComponent(selected):''));if(!pending&&v===revision)render(result);}catch(e){if(!pending&&v===revision){notice(e.message,true);$('video').hidden=true;$('waiting').hidden=false;$('waiting').textContent='Status connection lost; live preview unavailable.';last=null;}}finally{pollBusy=false;}}
async function action(fn){if(pending)return;pending=true;revision++;try{notice('');await fn();}catch(e){notice(e.message,true);}finally{pending=false;await poll();}}
$('open').onclick=()=>action(()=>api('/camera/open',{index:Number($('index').value),backend:$('backend').value}));
$('close').onclick=()=>action(()=>api('/camera/close',{}));
$('apply').onclick=()=>action(async()=>{await api('/settings',settings());notice('Setup applied. Confirm the region and direction in the preview.');});
$('empty').onclick=()=>{if(!confirm('Is the conveyor safely stopped and the camera region empty?'))return;action(async()=>{await api('/settings',settings());await api('/calibrate/empty',{confirmed:true});notice('Empty belt reference captured from the actual camera.');});};
$('loadModel').onclick=()=>{if(confirm('Load the included ITI Session 11/12 TFLite model into memory?'))action(async()=>{await api('/model/load',{approved:true});notice('ITI box model loaded. Validate results with actual boxes.');});};
$('scan').onclick=()=>action(async()=>{const r=await api('/cameras');$('deviceList').replaceChildren(...r.devices.map(d=>new Option(d.name,d.index)));$('devices').textContent=r.devices.length?r.devices.map(d=>d.index+': '+d.name).join(' | '):'No Linux V4L2 nodes found. For CSI select Picamera2 and check camera setup.';});
$('back').onclick=async e=>{if(!last?.status.camera_owned)return;e.preventDefault();if(!confirm('Stop any active Session 10 run, release the camera and return to the dashboard?'))return;try{await api('/camera/close',{});const d=await api('/status');if(d.status.camera_owned){notice('Camera release is pending. Wait and retry.',true);return;}location.href='/dashboard/';}catch(err){notice(err.message,true);}};
$('start').onclick=()=>action(async()=>{await api('/settings',settings());await api('/run/start',{label:$('runLabel').value});selected='';notice('Recording actual camera track crossings. Run conveyor using approved physical controls.');});
$('stop').onclick=()=>action(async()=>{await api('/run/stop',{});notice('Run saved. Chart pack is available.');});
$('runs').onchange=()=>{selected=$('runs').value;revision++;poll();};
$('mqtt').onsubmit=e=>{e.preventDefault();action(()=>{const d={};for(const k of ['host','port','unit','speed_topic','speed_field','count_topic','count_field','rejects_topic','rejects_field'])d[k]=$(k).value;d.confirmed=$('confirmed').checked;return api('/mqtt/start',d);});};
$('mqttStop').onclick=()=>action(()=>api('/mqtt/stop',{}));
async function fetchFrame(){
 if(frameBusy||!last?.status.preview)return;frameBusy=true;
 try{const r=await fetch(BASE+'/frame',{cache:'no-store'});if(r.status===200){const blob=await r.blob();if(!last?.status.camera_owned||!last?.status.preview)return;const url=URL.createObjectURL(blob);$('video').src=url;$('video').hidden=false;$('waiting').hidden=true;if(oldUrl)URL.revokeObjectURL(oldUrl);oldUrl=url;}else{$('video').hidden=true;$('waiting').hidden=false;}}
 catch{$('video').hidden=true;$('waiting').hidden=false;}finally{frameBusy=false;}
}
poll();setInterval(poll,1300);setInterval(fetchFrame,220);
