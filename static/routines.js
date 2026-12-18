(() => {
 const el=id=>document.getElementById(id);
 let editing=null, deviceList=[];
 async function request(path,method="GET",body){
  const r=await fetch(path,{method,headers:{"Content-Type":"application/json","X-HomeOS-Request":"1"},...(body?{body:JSON.stringify(body)}:{})});
  const d=await r.json();
  if(!r.ok)throw Error(typeof d.detail==="string"?d.detail:"Check the routine fields.");
  return d;
 }
 function message(s){el("routineMessage").textContent=s}
 function select(items,value){const s=document.createElement("select");for(const [v,label] of items)s.add(new Option(label,v));if(value!==undefined)s.value=value;return s}
 function addCondition(c={sensor:"temperature",op:">=",value:28}){
  if(el("conditionRows").children.length>=20)return;
  const row=document.createElement("div");row.className="routine-row";
  const sensor=select([["temperature","Temperature °C"],["motion","Motion"],["is_dark","Darkness"]],c.sensor);
  const op=select([["<","<"],[">",">"],["<=","≤"],[">=","≥"],["==","="]],c.op);
  const val=document.createElement("input");
  function configure(value){
   const bool=sensor.value!=="temperature";
   op.disabled=bool;if(bool)op.value="==";
   val.type=bool?"checkbox":"number";
   if(bool)val.checked=value===undefined?true:!!value;
   else {val.min=10;val.max=40;val.step="0.1";val.value=value===undefined?28:value}
  }
  configure(c.value);sensor.onchange=()=>{if(sensor.value==="temperature")op.value=">=";configure()};
  const remove=document.createElement("button");remove.type="button";remove.className="outline";remove.textContent="Remove";
  remove.onclick=()=>{if(el("conditionRows").children.length>1)row.remove()};
  row.append(sensor,op,val,remove);el("conditionRows").append(row);
 }
 function mode(){const schedule=el("routineMode").value==="schedule";el("timeField").hidden=!schedule;el("conditionFields").hidden=schedule}
 function reset(){editing=null;el("routineForm").reset();el("conditionRows").replaceChildren();addCondition();el("cancelEdit").hidden=true;mode()}
 function edit(r){
  editing=r.id;el("routineName").value=r.name;el("routineMode").value=r.mode;el("routineTime").value=r.time||"19:00";
  el("routineMatch").value=r.match;el("routineDevice").value=r.device_id;el("routineAction").value=String(r.is_on);
  el("conditionRows").replaceChildren();(r.conditions.length?r.conditions:[undefined]).forEach(c=>addCondition(c));
  el("cancelEdit").hidden=false;mode();el("routineForm").scrollIntoView({behavior:"smooth"});message("Editing routine");
 }
 function button(label,fn){const b=document.createElement("button");b.type="button";b.className="outline";b.textContent=label;b.onclick=()=>guard(fn);return b}
 async function guard(fn){try{await fn()}catch(e){message(e.message)}}
 async function list(){
  const {automations}=await request("/api/automations");const box=el("routineList");box.replaceChildren();
  if(!automations.length){box.textContent="No saved routines yet.";return}
  for(const r of automations){
   const item=document.createElement("div");item.className="routine-item";
   const title=document.createElement("strong");title.textContent=r.name+(r.enabled?"":" (disabled)");
   const desc=document.createElement("p");
   const trigger=r.mode==="schedule"?"Daily at "+r.time:r.match.toUpperCase()+": "+r.conditions.map(c=>c.sensor+" "+c.op+" "+c.value).join(", ");
   desc.textContent=trigger+" → "+(deviceList.find(d=>d.id===r.device_id)?.name||r.device_id)+(r.is_on?" ON":" OFF");
   item.append(title,desc,button("Edit",()=>edit(r)),button(r.enabled?"Disable":"Enable",async()=>{await request("/api/automations/"+r.id,"PATCH",{enabled:!r.enabled});await list()}),
    button("Delete",async()=>{if(confirm("Delete this routine?")){await request("/api/automations/"+r.id,"DELETE");if(editing===r.id)reset();await list()}}));
   box.append(item);
  }
 }
 el("routineMode").onchange=mode;el("addCondition").onclick=()=>addCondition();el("cancelEdit").onclick=()=>{reset();message("")};
 el("coolPreset").onclick=()=>{el("routineName").value="Temperature cooling";el("routineMode").value="conditions";el("routineMatch").value="all";el("conditionRows").replaceChildren();addCondition();const ac=deviceList.find(d=>d.kind==="ac");if(ac)el("routineDevice").value=ac.id;el("routineAction").value="true";mode()};
 el("routineForm").onsubmit=e=>{e.preventDefault();guard(async()=>{
  const modeValue=el("routineMode").value;
  const conditions=modeValue==="conditions"?[...el("conditionRows").children].map(row=>{
   const [s,o,v]=row.children;return {sensor:s.value,op:o.value,value:s.value==="temperature"?Number(v.value):v.checked}
  }):[];
  const payload={name:el("routineName").value,mode:modeValue,time:modeValue==="schedule"?el("routineTime").value:null,
   match:el("routineMatch").value,conditions,device_id:el("routineDevice").value,is_on:el("routineAction").value==="true",
   enabled:editing===null?true:editingEnabled};
  await request("/api/automations"+(editing===null?"":"/"+editing),editing===null?"POST":"PUT",payload);
  reset();message("Routine saved.");await list();
 })};
 let editingEnabled=true;
 const originalEdit=edit;
 // Preserve the enabled state when editing a disabled routine.
 edit=function(r){editingEnabled=r.enabled;originalEdit(r)};
 guard(async()=>{const s=await request("/api/state");deviceList=s.devices;for(const d of deviceList)el("routineDevice").add(new Option(d.name,d.id));reset();await list()});
 // Refresh device indicators when scheduled actions run without overwriting sensor inputs.
 setInterval(async()=>{try{
  const s=await request("/api/state");
  if(typeof state!=="undefined"&&JSON.stringify(state.devices)!==JSON.stringify(s.devices)){
   state.devices=s.devices;state.total_watts=s.total_watts;renderDevices();
   el("activeCount").textContent=s.active_count;el("powerUsage").textContent=s.total_watts.toLocaleString()+" W";el("liveLoad").textContent=s.total_watts.toLocaleString()+" W";
   await loadEvents();
  }
 }catch{}},4000);
})();

