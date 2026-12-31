"use strict";
window.Lab = {
  el: id => document.getElementById(id),
  node(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;},
  async api(path,options={}){const r=await fetch(path,options);let d;try{d=await r.json();}catch{throw new Error("Server returned an unexpected response ("+r.status+").");}if(!r.ok||!d.success)throw new Error(d.message||"Request failed.");return d;},
  json(method,data){return {method,headers:{"Content-Type":"application/json"},body:JSON.stringify(data)};},
  form(form){return Object.fromEntries(new FormData(form).entries());},
  notice(id,message,kind=""){const n=this.el(id);n.textContent=message;n.className="notice "+kind;n.hidden=!message;},
  badge(id,message,kind=""){const n=this.el(id);n.textContent=message;n.className="badge "+kind;},
  table(id,rows,keys,action){
    const body=this.el(id);body.replaceChildren();
    if(!rows.length){let r=this.node("tr"),c=this.node("td","No records.","empty");c.colSpan=keys.length+(action?1:0);r.append(c);body.append(r);return;}
    for(const row of rows){const tr=this.node("tr");for(const key of keys){let v=row[key];if(typeof v==="object"&&v!==null)v=JSON.stringify(v);tr.append(this.node("td",v===null||v===undefined||v===""?"—":v));}if(action){const td=this.node("td");action(row,td);tr.append(td);}body.append(tr);}
  },
  header(id,keys){const tr=this.node("tr");for(const k of keys)tr.append(this.node("th",k));this.el(id).replaceChildren(tr);},
  async task(button,fn,errorId){button.disabled=true;try{await fn();}catch(e){this.notice(errorId,e.message,"error");}finally{button.disabled=false;}},
  localTime(){const d=new Date();d.setMinutes(d.getMinutes()-d.getTimezoneOffset());return d.toISOString().slice(0,19);}
};
