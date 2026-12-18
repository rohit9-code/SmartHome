(async()=>{
 const $=id=>document.getElementById(id);
 async function req(path,method="GET",body){
  const r=await fetch(path,{method,headers:{"Content-Type":"application/json","X-HomeOS-Request":"1"},...(body?{body:JSON.stringify(body)}:{})});
  if(r.status===401){location.replace("/login");throw Error("Session expired")}
  const d=await r.json();if(!r.ok)throw Error(typeof d.detail==="string"?d.detail:"Check the fields.");return d;
 }
 $("logoutBtn").onclick=async()=>{try{await req("/auth/logout","POST");location.replace("/login")}catch(e){alert(e.message)}};
 try{
  const user=await req("/auth/me");
  $("signedIn").textContent=user.username+" · "+user.role;
  if(user.role!=="admin"){
   for(const id of ["resetBtn","routine-builder","sensors","automation","securityPanel","saveTariff"])$(id).hidden=true;
   document.querySelector(".tariff-panel").hidden=true;
   return;
  }
  $("securityPanel").hidden=false;
  async function refreshSecurity(){
   const [u,a]=await Promise.all([req("/api/users"),req("/api/security-audit")]);
   $("userList").replaceChildren();
   for(const user of u.users){const p=document.createElement("p");p.textContent=user.username+" · "+user.role;$("userList").append(p)}
   $("securityAudit").replaceChildren();
   for(const row of a.entries){
    const p=document.createElement("p");p.className="event";
    p.textContent=new Date(row.created_at*1000).toLocaleString()+" · "+row.actor+" · "+row.action+" · "+row.outcome;
    $("securityAudit").append(p);
   }
  }
  $("userForm").onsubmit=async e=>{
   e.preventDefault();
   try{await req("/api/users","POST",{username:$("newUsername").value,password:$("newPassword").value,role:$("newRole").value});
    $("userForm").reset();$("securityMessage").textContent="User created.";await refreshSecurity()
   }catch(err){$("securityMessage").textContent=err.message}
  };
  await refreshSecurity();
 }catch(e){console.error(e)}
})();
