"use strict";
const byId = id => document.getElementById(id);
const [key,code,walk,record,result] = ["key","code","walk","record","result"].map(byId);
const labels = {
  session_required:"Check the session in the desk terminal.",
  review:"Cannot verify this pass. Ask dispatch to check it.",
  check_desk:"Desk needs review. Check the record before retrying.",
  contact_control:"Conflicting record. Contact control. No receipt shown.",
  ready:"Pass verified. Confirm only after transfer.",
  already_recorded:"Already recorded. Check with the team before recovering a receipt.",
  existing:"Original receipt recovered.",
  recorded:"Job recorded.",
  occupied:"W1 already recorded. Check with control."
};
let revision=0;
function clearView() {
  revision++;
  record.disabled=walk.disabled=true;
  record.textContent="Confirm transfer";
  result.textContent="Check the local desk or preview a pass.";
}
key.oninput=code.oninput=clearView;
byId("cancel").onclick=()=>{code.value="";clearView()};
window.addEventListener("pagehide",()=>{key.value=code.value="";clearView()});
async function send(operation,write=false) {
  clearView();
  const current=revision;
  result.textContent="Checking local record…";
  try {
    const response=await fetch("/desk/"+operation,{
      method:"POST",redirect:"error",cache:"no-store",
      headers:{"Content-Type":"application/json",Authorization:"Bearer "+key.value},
      body:JSON.stringify({code:operation==="walk-in"||operation==="availability"?"":code.value,confirm:write?operation:null})
    });
    const data=await response.json();
    if(current!==revision)return;
    if(typeof data.walk_in_available==="boolean"){
      walk.disabled=!data.walk_in_available;
      result.textContent=walk.disabled?labels.occupied:"Desk ready locally. W1 has no recorded job. Network status unknown.";
      return;
    }
    if(operation==="preview" && ["ready","already_recorded"].includes(data.state)){
      record.disabled=false;
      if(data.state==="already_recorded")record.textContent="Recover original receipt";
    }
    result.textContent=[labels[data.state],data.context?.join(" / "),data.receipt].filter(Boolean).join(" · ");
  } catch {
    if(current===revision)result.textContent="Result unknown. Check the desk record before retrying.";
  }
}
byId("check").onclick=()=>send("availability");
byId("preview").onclick=()=>send("preview");
walk.onclick=()=>{if(window.confirm("Record this local job at W1?"))send("walk-in",true)};
record.onclick=()=>send("confirm",true);
