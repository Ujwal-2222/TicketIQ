(() => {
  const form = byId('create'), title = byId('subject'), description = byId('description');
  const dept = byId('department'), priority = byId('priority');
  const box = element('section', '', 'tools');
  const ask = element('button', 'Suggest department and priority');
  const apply = element('button', 'Apply suggestions', 'primary');
  ask.type = apply.type = 'button';
  const info = element('p', '');
  info.setAttribute('role', 'status');
  box.append(ask, info, apply);
  description.after(box);
  let seq = 0;
  function reset() {
    seq++;
    ask.disabled = false;
    apply.hidden = true;
    apply.onclick = null;
    info.textContent = 'Optional · Include who is affected and how urgent it is.';
  }
  reset();
  form.addEventListener('reset', reset);
  for (const input of [title, description, dept, priority]) input.addEventListener('input', reset);
  ask.onclick = async () => {
    reset();
    if (!title.reportValidity() || !description.reportValidity()) return;
    const id = seq;
    ask.disabled = true;
    info.textContent = 'Checking local models…';
    try {
      const result = await api('/tickets/suggest', {title:title.value, description:description.value});
      if (seq !== id) return;
      const match = Array.from(dept.options).find(o => o.text === result.department && o.value);
      const level = Array.from(priority.options).find(o => o.value.toLowerCase() === result.priority);
      if (!match || !level) throw new Error('No matching option. Select manually or try again.');
      info.textContent = match.text + ' · ' + level.text + ' priority. Check the urgency before applying.';
      apply.hidden = false;
      apply.onclick = () => {
        dept.value = match.value;
        priority.value = level.value;
        apply.hidden = true;
        info.textContent = 'Applied. Review both fields below before submitting.';
      };
    } catch (err) {
      if (seq === id) info.textContent = err.message;
    } finally {
      if (seq === id) ask.disabled = false;
    }
  };
})();

(() => {
  const form=byId("create"), title=byId("subject"), desc=byId("description");
  const check=element("button","Check similar tickets");
  check.type="button";
  check.style.marginTop="14px";
  check.style.width="100%";
  const results=element("div","");
  results.setAttribute("aria-live","polite");
  desc.after(check,results);
  let revision=0;
  function resetMatches(){
    revision++;
    check.disabled=false;
    results.replaceChildren();
  }
  form.addEventListener("reset",resetMatches);
  title.addEventListener("input",resetMatches);
  desc.addEventListener("input",resetMatches);
  check.onclick=async()=>{
    if(!title.reportValidity()) return;
    const id=++revision;
    check.disabled=true;
    results.textContent="Checking your recent tickets…";
    try {
      const data=await api("/tickets/similar",{title:title.value,description:desc.value});
      if(id!==revision) return;
      results.replaceChildren(element("p",data.matches.length?
        "Matches from your last 200 tickets. You can still submit a separate issue.":
        "No close matches in your last 200 tickets."));
      for(const item of data.matches){
        const card=element("section","","tools");
        card.append(element("strong",item.possible_duplicate?"Possible duplicate":"Similar ticket"),
          element("p","#"+item.ticket_id+" · "+item.title),
          element("small",label(item.status)+" · "+Math.round(item.score*100)+"% text similarity"));
        const view=element("button","View ticket #"+item.ticket_id);
        view.type="button";
        view.onclick=async()=>{
          view.disabled=true;
          try{
            const response=await api("/tickets/"+item.ticket_id);
            if(id!==revision) return;
            card.append(element("p",response.ticket.description));
            const latest=response.resolutions.at(-1);
            if(latest && ["resolved","closed"].includes(response.ticket.status)){
              card.append(element("strong","Previous resolution"),element("p",latest.resolution_text));
            }
            view.remove();
          }catch(err){view.disabled=false;view.textContent="Retry viewing ticket";}
        };
        card.append(view);
        results.append(card);
      }
    }catch(err){if(id===revision) results.textContent=err.message;}
    finally{if(id===revision) check.disabled=false;}
  };
})();

