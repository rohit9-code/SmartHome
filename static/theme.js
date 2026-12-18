(() => {
 let theme="light";
 try{theme=localStorage.getItem("homeos-theme")||"light"}catch{}
 document.documentElement.dataset.theme=theme==="dark"?"dark":"light";
 document.addEventListener("DOMContentLoaded",()=>{
  const btn=document.getElementById("themeBtn");if(!btn)return;
  function label(){btn.textContent=document.documentElement.dataset.theme==="dark"?"☀ Light theme":"◐ Dark theme"}
  label();btn.onclick=()=>{
   const next=document.documentElement.dataset.theme==="dark"?"light":"dark";
   document.documentElement.dataset.theme=next;try{localStorage.setItem("homeos-theme",next)}catch{}label()
  };
 });
})();
