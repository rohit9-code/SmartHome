(async()=>{
 const el=id=>document.getElementById(id);
 let admin=false,devices=[],editing=null;
 async function req(path,method="GET",body){
  const r=await fetch(path,{method,headers:{"Content-Type":"application/json","X-HomeOS-Request":"1"},...(body?{body:JSON.stringify(body)}:{})});
  if(r.status===401){location.replace("/login");throw Error("Session expired")}
  const d=await r.json();if(!r.ok)throw Error(typeof d.detail==="string"?d.detail:"Check the scene fields.");return d
 }
 const msg=s=>el("sceneMessage").textContent=s;
 const safe=fn=>async()=>{try{msg("");await fn()}catch(e){msg(e.message)}};
 function button(label,fn,cls="outline"){const b=document.createElement("button");b.type="button";b.className=cls;b.textContent=label;b.onclick=safe(fn);return b}
 function form(scene=null){
  editing=scene?.id??null;el("sceneName").value=scene?.name||"";el("sceneDescription").value=scene?.description||"";
  el("sceneColor").value=scene?.color||"violet";el("sceneDevices").replaceChildren();
  for(const d of devices){
   const label=document.createElement("label");label.textContent=d.name;
   const select=document.createElement("select");select.dataset.device=d.id;
   for(const [v,t] of [["keep","Leave unchanged"],["on","On"],["off","Off"]])select.add(new Option(t,v));
   if(scene&&Object.hasOwn(scene.devices,d.id))select.value=scene.devices[d.id]?"on":"off";
   label.append(select);el("sceneDevices").append(label)
  }
  el("sceneForm").hidden=false;el("sceneForm").scrollIntoView({behavior:"smooth",block:"nearest"})
 }
 async function list(){
  const {scenes}=await req("/api/scenes");const grid=el("sceneGrid");grid.replaceChildren();
  if(!scenes.length){grid.textContent="No scenes yet.";return}
  for(const s of scenes){
   const card=document.createElement("article");card.className="scene-card scene-"+s.color;
   const icon=document.createElement("span");icon.className="scene-icon";icon.textContent=({amber:"☀",blue:"◈",violet:"☾",teal:"✦",rose:"♥"})[s.color]||"✦";
   const title=document.createElement("h3");title.textContent=s.name;
   const desc=document.createElement("p");desc.textContent=s.description||Object.keys(s.devices).length+" device settings";
   const actions=document.createElement("div");actions.className="scene-actions";
   actions.append(button("Apply scene",async()=>{await req("/api/scenes/"+s.id+"/apply","POST");msg(s.name+" applied.");if(typeof refresh==="function")await refresh()},"scene-apply"));
   if(admin){
    actions.append(button("Edit",()=>form(s)),button("Delete",async()=>{
     if(confirm("Delete "+s.name+"?")){await req("/api/scenes/"+s.id,"DELETE");await list()}
    }));
   }
   card.append(icon,title,desc,actions);grid.append(card)
  }
 }
 try{
  const [u,state]=await Promise.all([req("/auth/me"),req("/api/state")]);admin=u.role==="admin";devices=state.devices;
  el("newScene").hidden=!admin;el("newScene").onclick=()=>form();
  el("cancelScene").onclick=()=>{el("sceneForm").hidden=true;editing=null};
  el("sceneForm").onsubmit=e=>{e.preventDefault();safe(async()=>{
   const settings={};for(const s of el("sceneDevices").querySelectorAll("select"))if(s.value!=="keep")settings[s.dataset.device]=s.value==="on";
   if(!Object.keys(settings).length)throw Error("Choose at least one device setting.");
   const body={name:el("sceneName").value,description:el("sceneDescription").value,color:el("sceneColor").value,devices:settings};
   await req("/api/scenes"+(editing===null?"":"/"+editing),editing===null?"POST":"PUT",body);
   el("sceneForm").hidden=true;editing=null;await list();msg("Scene saved.")
  })()};
  await list();
 }catch(e){msg(e.message)}
 document.querySelectorAll(".nav").forEach(a=>a.addEventListener("click",()=>{
  document.querySelectorAll(".nav").forEach(n=>n.classList.remove("active"));a.classList.add("active")
 }));
})();
