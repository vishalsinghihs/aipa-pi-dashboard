const sessions = [
  {title:'Files, folders, archives and media for a dataset; first image labels',description:'First image labels use photos taken on the VisionFX camera.',kit:'VisionFX'},
  {title:'Set up an AI workstation: software, drivers, storage devices',description:'Adds flashing and checking the VisionFX golden image and the LineFX controller firmware.',kit:'VisionFX'},
  {title:'Spreadsheets for data: functions, validation, pivot tables, printing',description:'Spreadsheet work uses production logs exported from the LineFX line (counts, rejects, cycle times).',kit:'LineFX'},
  {title:'Solve problems with built-in modules',description:'Built-in modules read live part counts and line status from the LineFX controller over USB serial.',kit:'LineFX'},
  {title:'Select, insert, update, delete; transactions',description:'Inserts live LineFX inspection results into MySQL as transactions.',kit:'LineFX'},
  {title:'Data visualisation',description:'Live dashboard of the LineFX line (counts, rejects, speed) over MQTT.',kit:'LineFX'},
  {title:'End-to-end ML with a pretrained model',description:'Predictive maintenance: the model runs on VisionFX, raises an alert and stops the LineFX line through its controller (rice-mill or cold-storage motor case study).',kit:'VisionFX + LineFX'},
  {title:'Pre-trained deep models and transfer learning',description:'Transfer-learned model trained on S2, then deployed and tested on the VisionFX kit.',kit:'VisionFX'},
  {title:'Sentiment analysis',description:'Sentiment of spoken feedback captured with VisionFX speech-to-text (Suki assistant).',kit:'VisionFX'},
  {title:'Document classification, spam filtering and machine translation',description:'Adds an offline translation demo on the VisionFX kit (Telugu planned).',kit:'VisionFX'},
  {title:'OpenCV set-up; read, write, resize and rotate images',description:'Images captured on the VisionFX camera.',kit:'VisionFX'},
  {title:'Colour spaces, morphology and contours',description:'VisionFX finds parts on the bench by colour and shape and reports their position.',kit:'VisionFX'},
  {title:'Video capture, frames, face detection, meanshift and camshift',description:'Video capture and detection on the VisionFX kit.',kit:'VisionFX'},
  {title:'Object detection and tracking, pose estimation, feature matching',description:'Object detection and tracking of parts moving on the inspection conveyor.',kit:'VisionFX + LineFX'},
  {title:'Visual inspection and counting on the edge AI station',description:'Visual inspection on the LineFX conveyor: packaging-label case study with reject counting; plant-health screening as a second example.',kit:'VisionFX + LineFX'}
];
const list = document.querySelector('#sessionList');
const search = document.querySelector('#searchInput');
const kitFilter = document.querySelector('#kitFilter');
const resultCount = document.querySelector('#resultCount');
const emptyState = document.querySelector('#emptyState');
const dialog = document.querySelector('#sessionDialog');
function openSession(session){
  const sessionRoutes = {
    1: "/",
    2: "/session/2",
    3: "/session/3"
  };
  if (sessionRoutes[session.number]) {
    window.location.href = sessionRoutes[session.number];
    return;
  }
  document.querySelector('#detailNumber').textContent=`SESSION ${String(session.number).padStart(2,'0')}`;
  document.querySelector('#detailTitle').textContent=session.title;
  document.querySelector('#detailDescription').textContent=session.description;
  document.querySelector('#detailKit').textContent=session.kit;
  document.querySelector('#demoLink').href=`demo.html?session=${session.number}`;
  dialog.showModal();
}
function render(){
  const query=search.value.trim().toLowerCase();
  const kit=kitFilter.value;
  const visible=sessions.map((session,index)=>({...session,number:index+1})).filter(session=>{
    const matchesText=`${session.title} ${session.description} ${session.kit}`.toLowerCase().includes(query);
    const matchesKit=kit==='all'||(kit==='both'?session.kit.includes('+'):session.kit.includes(kit));
    return matchesText&&matchesKit;
  });
  list.replaceChildren();
  visible.forEach(session=>{
    const row=document.createElement('article');row.className='session-row';row.tabIndex=0;row.setAttribute('role','button');row.setAttribute('aria-label',`Open session ${session.number}: ${session.title}`);
    const copy=document.createElement('div');copy.className='session-copy';
    const number=document.createElement('span');number.className='session-index';number.textContent=`SESSION ${String(session.number).padStart(2,'0')}`;
    const title=document.createElement('div');title.className='title';title.textContent=session.title;
    copy.append(number,title);
    const kitBadge=document.createElement('span');kitBadge.className='kit'+(session.kit.includes('+')?' both':'');kitBadge.textContent=session.kit;
    const indicator=document.createElement('span');indicator.className='open-indicator';indicator.setAttribute('aria-hidden','true');indicator.textContent='↗';
    row.append(copy,kitBadge,indicator);
    row.addEventListener('click',()=>openSession(session));
    row.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();openSession(session)}});
    list.append(row);
  });
  resultCount.textContent=visible.length===15?'Showing all 15 sessions':`Showing ${visible.length} of 15 sessions`;
  emptyState.hidden=visible.length>0;
}
search.addEventListener('input',render);
kitFilter.addEventListener('change',render);
document.querySelector('#closeDialog').addEventListener('click',()=>dialog.close());
dialog.addEventListener('click',event=>{if(event.target===dialog)dialog.close()});
document.querySelector('#clearFilters').addEventListener('click',()=>{
  search.value='';
  kitFilter.value='all';
  render();
  search.focus();
});
document.addEventListener('keydown',event=>{
  if(event.key==='/'&&!['INPUT','TEXTAREA','SELECT'].includes(document.activeElement.tagName)){
    event.preventDefault();
    search.focus();
  }
});
render();

document.querySelector("#dashboardBack").addEventListener("click", () => {
  if (history.length > 1 && document.referrer.startsWith(location.origin)) {
    history.back();
  } else {
    location.href = "/";
  }
});
