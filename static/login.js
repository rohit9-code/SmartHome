(async()=>{
 const $=id=>document.getElementById(id);
 let setup=false;
 try{
  const s=await(await fetch("/auth/status")).json();
  if(s.user){location.replace("/");return}
  setup=!s.configured;
  if(setup){$("title").textContent="Create administrator";$("intro").textContent="First-time setup. Choose a username and a password of at least 12 characters.";$("submit").textContent="Create administrator";$("password").autocomplete="new-password"}
 }catch{$("error").textContent="Unable to connect to HomeOS."}
 $("loginForm").onsubmit=async e=>{
  e.preventDefault();$("submit").disabled=true;$("error").textContent="";
  try{
   const r=await fetch(setup?"/auth/setup":"/auth/login",{method:"POST",headers:{"Content-Type":"application/json","X-HomeOS-Request":"1"},body:JSON.stringify({username:$("username").value,password:$("password").value})});
   const d=await r.json();if(!r.ok)throw Error(typeof d.detail==="string"?d.detail:"Check your username and password.");
   location.replace("/");
  }catch(e){$("error").textContent=e.message;$("submit").disabled=false}
 };
})();
