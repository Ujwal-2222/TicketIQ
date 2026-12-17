"use strict";
(() => {
  const area = element("section","","reports");
  const toggle = element("button","View analytics");
  toggle.type="button";
  const content=element("div","");
  const controls=element("div","","report-controls");
  const period=element("select","");
  period.setAttribute("aria-label","Ticket creation period");
  for (const n of [0,7,30,90]) period.add(new Option(n?"Last "+n+" days":"All dates",n));
  const dept=element("select","");
  dept.setAttribute("aria-label","Department");
  const refresh=element("button","Refresh charts");
  const heading=element("h2","Service analytics");
  controls.append(period,dept,refresh);
  const report=element("div","");
  report.append(heading, controls,content);
  area.append(toggle,report);
  byId("team").after(area);
  let data=null, generation=0;
  function show(on){
    report.hidden=!on;
    toggle.textContent=on?"Hide analytics":"View analytics";
    toggle.setAttribute("aria-expanded",String(on));
  }
  function clear(){
    generation++;
    data=null;
    dept.replaceChildren();
    content.replaceChildren();
    period.value="0";
    area.hidden=true;
    show(false);
  }
  clear();
  window.addEventListener("ticketiq-reset",clear);
  window.addEventListener("ticketiq-loaded",()=>{
    if(!admin()) return clear();
    area.hidden=false;
    if(!report.hidden) fetchStats();
  });
  toggle.onclick=()=>{
    show(report.hidden);
    if(!report.hidden) fetchStats();
  };
  refresh.onclick=fetchStats;
  period.onchange=dept.onchange=draw;
  const departmentName=id=>departments.find(d=>d.department_id===id)?.department_name || "No department";
  async function fetchStats(){
    const id=++generation;
    const sessionVersion=version;
    data=null;
    content.textContent="Loading reports…";
    try {
      const result=await api("/admin/analytics");
      if(id!==generation || sessionVersion!==version || !admin()) return;
      data=result;
      const selected=dept.value;
      dept.replaceChildren(new Option("All departments",""));
      for(const d of departments) dept.add(new Option(d.department_name,d.department_id));
      if(data.records.some(t=>t.department_id==null)) dept.add(new Option("No department","null"));
      if([...dept.options].some(o=>o.value===selected)) dept.value=selected;
      draw();
    }catch(err){if(id===generation) content.textContent=err.message;}
  }
  function draw(){
    if(!data) return;
    const n=Number(period.value);
    const day=86400000, today=Date.parse(data.today);
    const rows=data.records.filter(t=>(!dept.value||String(t.department_id)===dept.value)&&
      (!n||(Date.parse(t.opened)>=today-(n-1)*day && Date.parse(t.opened)<=today)));
    content.replaceChildren();
    if(!rows.length){content.textContent="No tickets created in this selection.";return;}
    const done=t=>["resolved","closed"].includes(t.status);
    const active=rows.filter(t=>!done(t));
    const avg=(field,unit)=>{
      const a=rows.filter(t=>done(t)&&t[field]!=null);
      return a.length?(a.reduce((s,t)=>s+Number(t[field]),0)/a.length).toFixed(1)+unit:"—";
    };
    const cards=element("div","","figures");
    for(const [name,val] of [["Tickets",rows.length],["Still active",active.length],
      ["Avg. resolution",avg("minutes"," min")],["Avg. rating",avg("rating"," / 5")]]){
      const card=element("div",name);
      card.append(element("strong",val)); cards.append(card);
    }
    content.append(cards,element("p","Filters use creation dates. Averages use the latest resolution on each currently resolved or closed ticket and skip missing values."));
    const charts=element("div","","charts");
    content.append(charts);
    function bars(title,values,color){
      const panel=element("section","");
      panel.append(element("h3",title));
      const max=Math.max(1,...values.map(v=>v[1]));
      if(!values.length) panel.append(element("p","No active tickets."));
      for(const [key,value] of values){
        const row=element("div","","measure");
        const track=element("div","","track"), bar=element("div","");
        bar.style.width=100*value/max+"%";bar.style.background=color;
        track.append(bar);
        row.append(element("span",key),track,element("b",value));
        panel.append(row);
      }
      charts.append(panel);
    }
    const count=(field,keys)=>keys.map(k=>[label(k),rows.filter(t=>t[field]===k).length]);
    bars("Current status",count("status",["open","assigned","in_progress","reopened","resolved","closed"]),"#6550da");
    bars("Priority",count("priority",["critical","high","medium","low"]),"#bd5724");
    const groups=(items,fn)=>{
      const map=new Map();
      for(const t of items){const k=fn(t);map.set(k,(map.get(k)||0)+1);}
      return [...map].sort((a,b)=>b[1]-a[1]);
    };
    const depts=groups(rows,t=>departmentName(t.department_id));
    bars("Tickets by department",depts,"#2564bf");
    bars("Active workload",groups(active,t=>t.assigned_to?ownerName(t.assigned_to)+" (#"+t.assigned_to+")":"Unassigned"),"#138174");
    const panel=element("section","","trend");
    panel.append(element("h3",n?"Tickets created per day":"Tickets created per month"));
    const buckets=new Map();
    const key=s=>n?s:s.slice(0,7);
    if(n) for(let i=n-1;i>=0;i--) buckets.set(new Date(today-i*day).toISOString().slice(0,10),0);
    for(const t of rows) if(t.opened){const k=key(t.opened);buckets.set(k,(buckets.get(k)||0)+1);}
    const points=[...buckets].sort(([a],[b])=>a.localeCompare(b));
    if(!n) panel.append(element("p","Only months with tickets are shown."));
    const max=Math.max(1,...buckets.values());
    const strip=element("div","","strip");
    for(const [date,val] of points){
      const col=element("div","","col");
      const bar=element("div","");
      bar.style.height=val*90/max+"px";
      col.append(element("b",val),bar,element("small",n?date.slice(5):date));
      col.title=date+" · "+val;
      strip.append(col);
    }
    panel.append(strip);charts.append(panel);
  }
})();
