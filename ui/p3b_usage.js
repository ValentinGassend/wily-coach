// anonymous usage counters (05/10, the alpha): which views players open and how long (only while the page is seen),
// which buttons they use (a key made of the view and the element's id or data attribute, never a text, an id number, the
// fingerprint of a demo or of a team, nor an answer), the page's errors, the time Live runs during a match. Sent to the local server every minute and when the
// page closes; it adds them up per day and sends a finished day, anonymous, to the coach's site (usage.py).
const USE={view:null,views:{},actions:{},errors:0,live:0,seenErrs:0};
const useOn=()=>D.local&&D.role==="client"&&!!(D.usage&&D.usage.on);
// back: from a part of a page to the page itself, not a new visit
function usageView(v,back){if(!useOn()||!v)return;if(v!==USE.view){USE.view=v;const x=USE.views[v]||(USE.views[v]={visits:0,seconds:0});if(!back)x.visits++}}
const useId=/\d{5,}|[0-9a-f]{8,}/i,useSaid=/^data-(evz|evsite|evalone|site|dyn|lone|fbr|fbt)$/;   // 25/12: "import_<hash>", a team's hash; the places and answers clicked in a match
function usageKey(el){
  let k=el.id&&!useId.test(el.id)?"#"+el.id:"";
  const nm=el.tagName==="SUMMARY"&&el.parentElement&&el.parentElement.dataset.fold?el.parentElement:el;   // a fold goes by its details' name (24/12): which ones are opened
  if(!k)for(const a of nm.attributes){if(!a.name.startsWith("data-"))continue;const val=a.value;
    k=`[${a.name.slice(5)}${/^[a-z0-9_-]{1,24}$/i.test(val)&&!useId.test(val)&&!useSaid.test(a.name)&&val!==(el.textContent||"").trim()?"="+val:""}]`;break}
  if(!k&&el.tagName==="A"){const h=el.getAttribute("href")||"";k=/^https?:/i.test(h)?"a:external":"a:"+h.replace(/\d{5,}|[0-9a-f]{8,}/gi,"#").replace(/[^A-Za-z0-9_.:#=\/-]/g,"").slice(0,30)}
  if(!k)k=el.tagName.toLowerCase()+(typeof el.className==="string"&&el.className?"."+el.className.split(/\s+/)[0]:"");
  return `${USE.view||"?"}:${k}`.replace(/[^A-Za-z0-9_.:#=\[\]\/-]/g,"").slice(0,80)}
document.addEventListener("click",e=>{if(!useOn())return;const el=e.target.closest("button,a,summary,[role=button],input[type=checkbox],input[type=radio],select");
  if(!el||el.closest("#bugdlg,#fb-rate,#fb-tags"))return;const k=usageKey(el);USE.actions[k]=(USE.actions[k]||0)+1},true);
setInterval(()=>{if(!useOn()||document.visibilityState!=="visible"||!USE.view)return;
  USE.views[USE.view].seconds+=5;
  if(USE.view==="ingame"&&typeof gsiFresh==="function"&&gsiFresh())USE.live+=5;
  if(typeof ERRS!=="undefined"&&ERRS.length!==USE.seenErrs){USE.errors+=Math.max(0,ERRS.length-USE.seenErrs);USE.seenErrs=ERRS.length}},5000);
function usageScreen(){const w=window.innerWidth;return w<700?"phone":w<1100?"tablet":w<1500?"laptop":w<2200?"desktop":"wide"}
function usageFlush(beacon){if(!useOn())return;
  const views={};for(const [k,v] of Object.entries(USE.views))if(v.visits||v.seconds)views[k]={visits:v.visits,seconds:v.seconds};
  if(!Object.keys(views).length&&!Object.keys(USE.actions).length&&!USE.errors&&!USE.live)return;
  const body=JSON.stringify({views,actions:USE.actions,errors:USE.errors,live:USE.live,screen:usageScreen()});
  for(const v of Object.values(USE.views)){v.visits=0;v.seconds=0}USE.actions={};USE.errors=0;USE.live=0;
  try{if(beacon&&navigator.sendBeacon)navigator.sendBeacon("/api/usage",new Blob([body],{type:"application/json"}));
    else fetch("/api/usage"+bgq("?"),{method:"POST",headers:{"Content-Type":"application/json"},body,keepalive:true}).catch(()=>{})}catch(e){}}
setInterval(()=>usageFlush(false),60000);
addEventListener("pagehide",()=>usageFlush(true));
document.addEventListener("visibilitychange",()=>{if(document.visibilityState==="hidden")usageFlush(true)});
// the first time: what is counted, and the switch (Settings has it too)
// (10/10: the anonymized matches too, on by default on a player's copy; "Turn both off" stops both)
function usageNotice(){const n=$("#usage-note");if(!n||!D.local||D.role!=="client"||!D.usage||D.usage.noticed)return;
  const room=()=>{document.body.style.paddingBottom=n.hidden?"":n.offsetHeight+24+"px"};   // the page scrolls clear of the notice
  n.hidden=false;room();addEventListener("resize",room);
  const done=async on=>{n.hidden=true;room();try{const r=await api("/api/usage/set",{noticed:true,...(on===false?{on:false}:{})});D.usage={on:r.on,noticed:true};
    if(on===false)await api("/api/contrib/set",{on:false})}catch(e){}};
  $("#un-ok",n).onclick=()=>done();$("#un-off",n).onclick=()=>done(false);$("#un-more",n).onclick=()=>{done();go("settings")}}
