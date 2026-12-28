"use strict";
const $ = id => document.getElementById(id);
const paths = {
  shield:"M12 3 4 6v6q0 6 8 10 8-4 8-10V6Z M8.5 12l2.5 2.5 5-5",
  agents:"M15 20v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2 M12 7a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0 M16 4q6 3 0 6 M18 14q4 1 4 6",
  tasks:"M8 5H5v16h14V5h-3 M9 3h6v4H9Z M9 12h6 M9 16h4",
  pulse:"M2 12h5l3-9 4 18 3-9h5",
  refresh:"M20 10a8 8 0 1 0-1 7 M20 4v6h-6",
  verified:"M21 12a9 9 0 1 1-9-9q3 0 5 1 M8 11l4 4 9-10",
  active:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M8 12l3 3 5-6",
  paused:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M10 9v6 M14 9v6",
  revoked:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M6 6l12 12",
  alert:"M12 3 4 6v6q0 6 8 10 8-4 8-10V6Z M12 8v5 M12 16v.1",
  pause:"M8 5v14 M16 5v14", play:"M6 4v16l13-8Z",
  work:"M5 4h10l4 4v13H5Z M14 4v5h5 M9 13h6 M9 17h4"
};
function el(tag, cls="", text="") {
  const node = document.createElement(tag);
  node.className = cls;
  node.textContent = text;
  return node;
}
function icon(name, size=18) {
  const node = el("span");
  // Only fixed SVG paths are inserted as markup. API strings use textContent.
  node.innerHTML = `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name]}"/></svg>`;
  return node;
}
document.querySelectorAll("[data-icon]").forEach(n => n.append(icon(n.dataset.icon)));
function tile(name, color, size) {
  const node = el("span", "tile "+color);
  node.append(icon(name,size));
  return node;
}
function avatar(index) {
  const n = el("span", "avatar "+["purple","blue","green","gold"][index%4]);
  const antenna = ["M16 9V4m-3 0h6","M12 9 8 4m12 5 4-5","M16 9V4","M10 9V5m12 4V5"][index%4];
  n.innerHTML = `<svg width="29" height="29" viewBox="0 0 32 32" aria-hidden="true">
    <path d="${antenna}M3 16v5m26-5v5" stroke="currentColor" fill="none" stroke-width="2.4" stroke-linecap="round"/>
    <rect x="5" y="9" width="22" height="18" rx="${[6,9,4,7][index%4]}" fill="currentColor"/>
    <g fill="white"><rect x="10" y="15" width="3" height="5" rx="1.5"/><rect x="19" y="15" width="3" height="5" rx="1.5"/></g></svg>`;
  return n;
}
const metrics = [
  ["total_agents","Total agents","agents","purple"],["active","Active","active","green"],
  ["paused","Paused","paused","gold"],["revoked","Revoked","revoked","slate"],
  ["verified_tasks","Verified tasks","verified","blue"],["blocked_attacks","Blocked attacks","alert","red"]
];
const colors = {ACTIVE:"green",PAUSED:"gold",REVOKED:"red",VERIFIED:"green",REJECTED:"red"};
const title = value => value[0] + value.slice(1).toLowerCase();
const badge = value => el("span","badge "+(colors[value] || "blue"),title(value));
let data, selected;
function showStats() {
  $("stats").replaceChildren();
  for (const [key,label,symbol,color] of metrics) {
    const item = el("div","metric"), number = el("div");
    number.append(el("small","",label), el("b","",data.summary[key]));
    item.append(tile(symbol,color,22),number);
    $("stats").append(item);
  }
}

const verbs = {ACTIVE:"Resume",PAUSED:"Pause",REVOKED:"Revoke"};
function action(agent,status) {
  const b = el("button",status==="REVOKED"?"danger":status==="ACTIVE"?"resume":"");
  b.append(icon({ACTIVE:"play",PAUSED:"pause",REVOKED:"revoked"}[status],14),verbs[status]);
  b.disabled = agent.status==="REVOKED";
  b.setAttribute("aria-label",verbs[status]+" "+agent.name);
  b.onclick = () => {
    selected = {agent,status};
    $("question").textContent = verbs[status]+" "+agent.name+"?";
    $("warning").textContent = "Owner "+agent.owner_id+" · "+agent.agent_id.slice(0,12)+"…  "+
      {ACTIVE:"Restores access and resets the violation count. Reputation stays unchanged.",
       PAUSED:"Blocks further actions until an admin resumes this agent.",
       REVOKED:"Permanent. This agent key can never be reactivated."}[status];
    $("apply").className = "primary"+(status==="REVOKED"?" danger":"");
    $("apply").textContent = verbs[status]+" agent";
    $("reason").value = $("error").textContent = "";
    $("confirm").showModal();
  };
  return b;
}
function showAgents() {
  const area = $("agents"), filter = $("filter").value.toUpperCase();
  area.replaceChildren();
  data.agents.forEach((a,i) => {
    if (filter && filter!==a.status) return;
    const row = area.insertRow(), name = el("div","agent"), identity = el("div");
    identity.append(el("b","",a.name),el("code","",a.agent_id.slice(0,10)+"…"));
    name.title = a.agent_id;
    name.append(avatar(i),identity);
    row.insertCell().append(name);
    row.insertCell().textContent = a.owner_id;
    const skills = row.insertCell();
    a.capabilities.forEach(s => skills.append(el("span","tag",s)));
    const scopes = el("details","scopes");
    scopes.append(el("summary","","Permissions ("+a.permissions.length+")"));
    for (const scope of a.permissions) scopes.append(el("code","",scope));
    skills.append(scopes);
    const score = el("div","score"), bar = el("progress");
    bar.max = 100; bar.value = a.reputation_score;
    bar.setAttribute("aria-label",a.name+" reputation");
    score.append(bar,String(+a.reputation_score.toFixed(2)));
    row.insertCell().append(score);
    const violations = row.insertCell();
    violations.textContent = a.violation_count;
    violations.dataset.label = a.violation_count === 1 ? " violation" : " violations";
    row.insertCell().append(badge(a.status));
    const buttons = el("div","actions");
    buttons.append(action(a,a.status==="PAUSED"?"ACTIVE":"PAUSED"),action(a,"REVOKED"));
    row.insertCell().append(buttons);
  });
  if (!area.rows.length) {
    const cell = area.insertRow().insertCell();
    cell.colSpan=7; cell.className="empty";
    cell.textContent=data.agents.length?"No matching agents.":"No agents registered yet.";
  }
}
function showTasks() {
  $("tasks").replaceChildren();
  $("task-count").textContent = data.tasks.length+" recent";
  for (const t of data.tasks) {
    const card = el("article","task"), head = el("div","row"), name = el("div","task-title");
    name.append(icon("work",16),el("code","","Task #"+t.task_id.slice(0,8)));
    name.title=t.task_id;
    head.append(name,badge(t.state));
    const team = el("p","team");
    team.append(t.requester,el("span","","→"),t.worker,el("span","","→"),t.verifier);
    team.title = "Requester → Worker → Verifier";
    card.append(head,team,el("p","",t.verdict_reason || "Awaiting the next signed action."));
    if (t.artifact_hash) {
      const details=el("details");
      let output=t.output;
      try { output=JSON.stringify(JSON.parse(output), null, 2); } catch { /* Plain text output */ }
      details.append(el("summary","","Inspect submission"), el("b","","Source / instructions"),
                     el("pre","",t.instructions), el("b","","Worker output"), el("pre","",output),
                     el("b","","Artifact SHA-256"),el("code","",t.artifact_hash));
      card.append(details);
    }
    $("tasks").append(card);
  }
  if (!data.tasks.length) $("tasks").append(el("p","empty","No tasks yet."));
}
function showTrail() {
  const names = new Map(data.agents.map(a=>[a.agent_id,a.name]));
  const events = [...data.audit_log, ...data.reputation_events].sort((a,b)=>b.timestamp.localeCompare(a.timestamp));
  const filter = $("trail-filter").value, trail = $("trail");
  trail.replaceChildren();
  for (const e of events) {
    let label = e.kind || e.action, color="blue", symbol="pulse";
    const alert = ["AUTO_QUARANTINE","SYBIL_ATTEMPT","BAD_WORK"].includes(label) || e.http_status===401;
    if (filter==="alerts" && !alert || filter==="trust" && !e.kind || filter==="admin" && e.actor!=="local-admin") continue;
    if (alert) { color="red"; symbol="alert"; }
    else if (e.kind) { color="green"; symbol="verified"; }
    else if (e.accepted===false) { color="gold"; symbol="revoked"; }
    if (label==="AUTO_QUARANTINE") { color="gold"; symbol="paused"; }
    if (e.http_status===401) label="401 · Authentication blocked";
    if (e.actor==="local-admin") label="Admin · "+label;
    if (e.kind) label+=" "+(e.delta>0?"+":"")+Number(e.delta.toFixed(2));
    label=label.replace(/\/tasks\/[a-f0-9]{32}/g,"/tasks/…");
    const actor=e.agent_id || e.actor;
    const who = names.get(actor) || actor;
    const detail = e.reason.replace(/[0-9a-f]{64}/g,id=>names.get(id) || id.slice(0,8)+"…");
    const line=el("div","event"), content=el("div");
    const date=new Date(e.timestamp+"Z");
    const time=el("time","",date.toLocaleTimeString("en-GB"));
    time.title=date.toLocaleString();
    content.append(el("b","",label),el("p","",(e.http_status===401?"Claimed ID: ":"")+who+" · "+detail));
    content.title=e.reason;
    line.append(tile(symbol,color,17),content,time);
    trail.append(line);
  }
  if (!trail.childElementCount) trail.append(el("p","empty","No matching events."));
}
async function refresh() {
  $("refresh").disabled=true;
  try {
    const response=await fetch("/admin/overview");
    if (!response.ok) throw Error("Overview unavailable (HTTP "+response.status+")");
    data=await response.json();
    showStats(); showAgents(); showTasks(); showTrail();
    $("updated").className="";
    $("updated").textContent="Updated "+new Date().toLocaleTimeString("en-GB");
    $("notice").hidden=true;
  } catch (error) {
    $("updated").textContent="Disconnected";
    $("updated").className="offline";
    $("notice").textContent=error.message;
    $("notice").hidden=false;
  } finally { $("refresh").disabled=false; }
}
$("change").onsubmit=async event=>{
  event.preventDefault();
  const reason=$("reason").value.trim(), {agent,status}=selected;
  if (!reason) { $("error").textContent="Enter a reason."; return; }
  $("apply").disabled=true;
  try {
    const result=await fetch("/admin/agents/"+encodeURIComponent(agent.agent_id)+"/status",{
      method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({status,reason})
    });
    if (!result.ok) throw Error((await result.json()).detail);
    $("confirm").close();
    await refresh();
  } catch (error) { $("error").textContent=error.message; }
  finally { $("apply").disabled=false; }
};
$("cancel").onclick=()=>$("confirm").close();
$("refresh").onclick=refresh;
$("filter").onchange=()=>data && showAgents();
$("trail-filter").onchange=()=>data && showTrail();
refresh();
