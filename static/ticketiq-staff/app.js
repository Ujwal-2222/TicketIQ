"use strict";
const byId = id => document.getElementById(id);
const dialog = byId("modal");
let registering = false;
let tickets = [];
let version = 0;

function element(tag, text, css = "") {
  const node = document.createElement(tag);
  node.className = css;
  node.textContent = text;
  return node;
}

// The browser sends Flask's session cookie on each same-origin request.
async function api(url, body, method="POST") {
  const options = {cache:"no-store", credentials:"same-origin"};
  if (body !== undefined) {
    options.method = method;
    options.headers = {"Content-Type":"application/json"};
    options.body = JSON.stringify(body);
  }
  const result = await fetch(url, options);
  const data = await result.json().catch(() => ({}));
  if (!result.ok) {
    if (result.status === 401 && !byId("workspace").hidden) {
      showAuth(false, "Your session ended. Please sign in again.");
    }
    const error = new Error(data.message || "Request failed (" + result.status + ").");
    error.status = result.status;
    throw error;
  }
  return data;
}

function passwordVisibility(visible) {
  byId("password").type = visible ? "text" : "password";
  byId("eye").setAttribute("aria-label", visible ? "Hide password" : "Show password");
  byId("eye").setAttribute("aria-pressed", String(visible));
  byId("slash").toggleAttribute("hidden", !visible);
}
function showAuth(signup, message="", good=false) {
  version++;
  role=null;
  window.dispatchEvent(new Event("ticketiq-reset"));
  engineers=[];
  departments=[];
  byId("metrics").replaceChildren();
  byId("team").textContent="";
  registering = signup;
  dialog.close();
  tickets = [];
  byId("tickets").replaceChildren();
  byId("details").replaceChildren();
  byId("user").textContent = "";
  byId("create").reset();
  byId("workspace").hidden = true;
  byId("auth").hidden = false;
  byId("account").reset();
  passwordVisibility(false);
  byId("heading").textContent = signup ? "Create account" : "Welcome back";
  byId("subtitle").textContent = signup ? "Set up your employee account." : "Sign in to your TicketIQ workspace.";
  byId("nameBox").hidden = byId("hint").hidden = !signup;
  byId("name").required = signup;
  byId("password").autocomplete = signup ? "new-password" : "current-password";
  byId("password").minLength = signup ? 15 : 1;
  byId("password").maxLength = 128;
  byId("action").textContent = signup ? "Create account" : "Sign in";
  byId("prompt").textContent = signup ? "Already registered?" : "New to TicketIQ?";
  byId("toggle").textContent = signup ? "Sign in" : "Create an account";
  byId("notice").textContent = message;
  byId("notice").classList.toggle("good", good);
}

byId("toggle").onclick = () => {
  showAuth(!registering);
  byId(registering ? "name" : "email").focus();
};
byId("eye").onclick = () => passwordVisibility(byId("password").type === "password");
byId("account").onsubmit = async event => {
  event.preventDefault();
  const submit = event.currentTarget.querySelector("[type=submit]");
  submit.disabled = byId("toggle").disabled = true;
  byId("notice").classList.remove("good");
  byId("notice").textContent = "";
  const email = byId("email").value.trim();
  const password = byId("password").value;
  try {
    if (registering) {
      await api("/register", {email,password,full_name:byId("name").value.trim()});
      showAuth(false, "Account created. Sign in to continue.", true);
      byId("email").value = email;
      byId("password").focus();
    } else {
      const data = await api("/login", {email,password});
      byId("account").reset();
      enter(data.user);
    }
  } catch (err) {
    byId("notice").textContent = err.message;
  } finally {
    submit.disabled = byId("toggle").disabled = false;
  }
};
byId("signout").onclick = async () => {
  try {
    await api("/logout", {});
    showAuth(false, "Signed out successfully.", true);
  } catch (err) {
    byId("update").textContent = err.message;
  }
};

const label = value => value.charAt(0).toUpperCase() + value.slice(1).replaceAll("_"," ");
let userId, role, engineers=[], departments=[], requestNo=0;
const admin = () => role==="admin";
const staff = () => admin() || role==="support_engineer";
const ownerName = id => !id ? "Unassigned" : (engineers.find(e=>e.user_id===id)?.full_name || "Engineer #"+id);
function overview(counts) {
  const metrics=byId("metrics");
  metrics.replaceChildren();
  if (!staff()) return;
  for (const [name,total] of [
    [admin()?"All tickets":"Assigned to me",tickets.length],
    [admin()?"Unassigned":"Ready to start",tickets.filter(t=>admin()?(!t.assigned_to && !["resolved","closed"].includes(t.status)):["assigned","reopened"].includes(t.status)).length],
    ["In progress",tickets.filter(t=>t.status==="in_progress").length],
    ["Resolved or closed",tickets.filter(t=>["resolved","closed"].includes(t.status)).length]
  ]) {
    const card=element("div",name);
    card.append(element("b",total));
    metrics.append(card);
  }
  if(counts) byId("team").textContent="Active accounts · "+counts.employee+" employees · "+counts.support_engineer+" support engineers · "+counts.admin+" admins";
}
function controls(box,t,path,latest) {
  const tools=element("section","","tools");
  const dept=departments.find(d=>d.department_id===t.department_id);
  if(staff()) tools.append(element("p",(dept?.department_name || "No department")+" · "+(admin()?ownerName(t.assigned_to):"Assigned to you")));
  box.append(tools);
  function action(title,endpoint,body,method="POST"){
    const button=element("button",title,"primary");
    button.type="button";
    tools.append(button);
    button.onclick=async()=>{
      const data=body();
      if(!data) return;
      byId("error").textContent="";
      const buttons=dialog.querySelectorAll("button");
      buttons.forEach(b=>b.disabled=true);
      dialog.oncancel=e=>e.preventDefault();
      try {
        const result=await api(path+endpoint,data,method);
        dialog.close();
        byId("filter").value="";
        await loadTickets("Ticket #"+t.ticket_id+" · "+result.message);
      } catch(err) {
        byId("error").textContent=err.message;
        byId("error").scrollIntoView({block:"nearest"});
      } finally {
        buttons.forEach(b=>b.disabled=false);
        dialog.oncancel=null;
      }
    };
  }
  if(!staff()){
    if(latest && latest.feedback_rating==null){
      const rating=element("select","");
      rating.required=true;
      rating.add(new Option("Choose a rating",""));
      for(let i=5;i>=1;i--) rating.add(new Option(i+" / 5",i));
      const comment=element("textarea","");
      comment.rows=2;
      comment.maxLength=2000;
      const field=(title,input,id)=>{
        const caption=element("label",title);
        caption.htmlFor=input.id=id;
        tools.append(caption,input);
      };
      field("Rate this resolution",rating,"rating");
      field("Comment (optional)",comment,"comment");
      tools.append(element("p","You can submit feedback once per resolution."));
      action("Submit feedback","/feedback",()=>rating.reportValidity()?{rating:Number(rating.value),comment:comment.value.trim()}:null);
    }
    function change(title,value){
      action(title,"/status",()=>window.confirm(title+" #"+t.ticket_id+"?")?{status:value}:null,"PATCH");
    }
    if(t.status==="resolved") change("Close ticket","closed");
    change("Reopen ticket","reopened");
    return;
  }
  if(admin() && !["resolved","closed"].includes(t.status)){
    const eligible=engineers.filter(e=>e.user_id!==t.assigned_to && (t.department_id==null || e.department_id===t.department_id));
    if(eligible.length){
      const select=element("select","");
      select.setAttribute("aria-label","Support engineer");
      select.required=true;
      select.add(new Option("Choose an engineer",""));
      for(const e of eligible) select.add(new Option(e.full_name+" · #"+e.user_id,e.user_id));
      tools.append(select);
      if(t.status==="in_progress") tools.append(element("p","Reassigning moves this ticket back to Assigned."));
      action(t.assigned_to?"Reassign ticket":"Assign engineer","/assign",()=>select.reportValidity()?{engineer_id:Number(select.value)}:null);
    } else tools.append(element("p",t.assigned_to?"No other active engineer matches this department.":"No active engineer matches this department."));
  }
  function status(title,value){action(title,"/status",()=>({status:value}),"PATCH");}
  if(t.assigned_to && ["assigned","reopened"].includes(t.status)) status("Start work","in_progress");
  if(t.status==="in_progress"){
    const notes=element("textarea","");
    notes.rows=4;
    notes.maxLength=10000;
    notes.required=true;
    notes.placeholder="Describe the fix and how you verified it";
    notes.setAttribute("aria-label","Resolution notes");
    tools.append(notes);
    action("Resolve ticket","/resolve",()=>{
      notes.value=notes.value.trim();
      return notes.reportValidity()?{resolution_text:notes.value}:null;
    });
  }
  if(admin() && t.status==="resolved") status("Close ticket","closed");
  if(admin() && ["resolved","closed"].includes(t.status)) status("Reopen ticket","reopened");
}

function enter(user) {
  userId=user.user_id;
  role=user.role;
  byId("queueTitle").textContent=admin()?"Admin dashboard":staff()?"Assigned tickets":"My tickets";
  byId("new").hidden=!admin() && staff();
  byId("metrics").hidden=!staff();
  byId("team").hidden=!admin();
  version++;
  byId("auth").hidden = true;
  byId("workspace").hidden = false;
  byId("user").textContent = user.full_name + " · " + label(user.role);
  byId("search").value = byId("filter").value = "";
  loadTickets();
}
async function loadTickets(message="") {
  const current = version, seq=++requestNo;
  byId("update").textContent = "Loading tickets…";
  byId("tickets").replaceChildren();
  tickets = [];
  try {
    const [data,people,teams,summary]=await Promise.all([
      api(staff()?"/support/tickets":"/tickets/mine"),
      admin()?api("/admin/engineers"):null,
      staff()?api("/departments"):null,
      admin()?api("/admin/summary"):null
    ]);
    if(seq!==requestNo || current!==version) return;
    engineers=people?.engineers || [];
    departments=teams?.departments || [];
    if (current !== version) return;
    tickets = data.tickets;
    overview(summary?.active_users_by_role);
    window.dispatchEvent(new Event("ticketiq-loaded"));
    render(message);
  } catch (err) {
    if(seq!==requestNo || current!==version) return;
    byId("metrics").replaceChildren();
    byId("team").textContent="";
    byId("update").textContent = message + " " + err.message;
  }
}
function render(message="") {
  const term = byId("search").value.trim().toLowerCase();
  const status = byId("filter").value;
  const matches = tickets.filter(t => (!status || t.status === status) &&
    ("#" + t.ticket_id + " " + t.title).toLowerCase().includes(term));
  const list = byId("tickets");
  list.replaceChildren();
  byId("update").textContent = message || (!tickets.length ? staff()?"No tickets in this queue.":"No tickets yet. Select New ticket to report an issue." :
    !matches.length ? "No matching tickets. Try a different filter." :
    matches.length + (matches.length === 1 ? " ticket" : " tickets"));
  for (const t of matches) {
    const row = element("button", "", "ticket");
    row.append(element("small","#"+t.ticket_id),element("strong",t.title),
      element("span",label(t.priority)+" priority","badge "+t.priority),
      element("span",label(t.status),"badge "+t.status));
    if(admin()) row.insertBefore(element("small",ownerName(t.assigned_to),"assignee"),row.children[2]);
    row.onclick = () => openDetails(t);
    list.append(row);
  }
}
byId("search").oninput = byId("filter").onchange = () => render();
byId("refresh").onclick = () => loadTickets();
let panel = 0;
function openPanel(title, create) {
  byId("dialogTitle").textContent = title;
  byId("create").hidden = !create;
  byId("details").replaceChildren();
  byId("error").textContent = "";
  dialog.showModal();
  return ++panel;
}
byId("close").onclick = () => dialog.close();
async function openDetails(item) {
  const current = openPanel("#"+item.ticket_id+" · "+item.title, false);
  const box = byId("details");
  box.textContent = "Loading…";
  const path = "/tickets/" + item.ticket_id;
  try {
    const [view, log] = await Promise.all([api(path),api(path+"/history")]);
    if (current !== panel || !dialog.open) return;
    const t = view.ticket;
    box.replaceChildren(element("p", label(t.status)+" · "+label(t.priority)+" priority"),
      element("h3","Description"),element("p",t.description));
    if(staff()) controls(box,t,path);
    for (const r of view.resolutions) {
      box.append(element("h3","Resolution #"+r.resolution_id),element("p",r.resolution_text));
      if (r.feedback_rating) box.append(element("p","Rating "+r.feedback_rating+"/5 · "+(r.feedback_comment || "")));
    }
    if(role==="employee" && t.created_by===userId && ["resolved","closed"].includes(t.status)){
      controls(box,t,path,view.resolutions.at(-1));
    }
    box.append(element("h3","Activity"));
    for (const h of log.history.slice().reverse()) {
      const text = h.action === "status" ? label(h.old_value)+" → "+label(h.new_value) :
        label(h.action)+" · "+(h.new_value || "updated");
      box.append(element("p",text),element("small",h.changed_at));
    }
  } catch(err) { if (current === panel) box.textContent = err.message; }
}

byId("new").onclick = async () => {
  byId("create").reset();
  const select = byId("department");
  select.replaceChildren(new Option("Loading…",""));
  const current = openPanel("New ticket",true);
  byId("subject").focus();
  try {
    const data = await api("/departments");
    if (current !== panel) return;
    select.replaceChildren(new Option("Choose a department",""));
    for (const d of data.departments) select.add(new Option(d.department_name,d.department_id));
  } catch(err) { if (current === panel) byId("error").textContent = err.message; }
};
byId("create").onsubmit = async event => {
  event.preventDefault();
  const submit = event.currentTarget.querySelector("[type=submit]");
  submit.disabled = byId("close").disabled = true;
  dialog.oncancel = e => e.preventDefault();
  try {
    const result = await api("/tickets", {
      title:byId("subject").value.trim(), description:byId("description").value.trim(),
      priority:byId("priority").value.toLowerCase(), department_id:Number(byId("department").value)
    });
    dialog.close();
    byId("search").value = byId("filter").value = "";
    const outcome = result.status === "assigned"
      ? " automatically assigned." : " open and awaiting assignment.";
    await loadTickets("Ticket #"+result.ticket_id+outcome);
  } catch (err) { byId("error").textContent = err.message; }
  finally { submit.disabled = byId("close").disabled = false; dialog.oncancel = null; }
};
api("/profile").then(data => enter(data.user)).catch(err =>
  showAuth(false, err.status === 401 ? "" : "Could not load your profile. Check the Flask server."));
window.addEventListener("pageshow", event => { if (event.persisted) location.reload(); });
