
"use strict";
const byId=id=>document.getElementById(id);
const data={"majors":{"16":{"restarts":50,"slowest":1316,"version":"16.16","stages":[{"stage":"initial","build_s":86.415,"verify_s":44.957,"rows":50000000,"invalid":0,"sum_id":1250000025000000,"table_bytes":1812398080},{"stage":"append","build_s":100.034,"verify_s":99.784,"rows":100000000,"invalid":0,"sum_id":5000000050000000,"table_bytes":3624779776},{"stage":"refresh","build_s":95.6,"verify_s":63.792,"rows":100000000,"invalid":0,"sum_id":5000000050000000,"table_bytes":3624927232}],"models":[["Subscriptions",11,"sensitive"],["Energy platform",5,"sensitive"],["Industrial operations",5,"stable"],["Territories",5,"stable"]]},"17":{"restarts":50,"slowest":1101,"version":"17.12","stages":[{"stage":"initial","build_s":53.331,"verify_s":31.936,"rows":50000000,"invalid":0,"sum_id":1250000025000000,"table_bytes":1812447232},{"stage":"append","build_s":80.935,"verify_s":74.716,"rows":100000000,"invalid":0,"sum_id":5000000050000000,"table_bytes":3624779776},{"stage":"refresh","build_s":165.407,"verify_s":97.244,"rows":100000000,"invalid":0,"sum_id":5000000050000000,"table_bytes":3624820736}],"models":[["Subscriptions",11,"sensitive"],["Energy platform",5,"sensitive"],["Industrial operations",5,"stable"],["Territories",5,"stable"]]},"18":{"restarts":50,"slowest":2589,"version":"18.7","stages":[{"stage":"initial","build_s":35.706,"verify_s":27.944,"rows":50000000,"invalid":0,"sum_id":1250000025000000,"table_bytes":1812488192},{"stage":"append","build_s":130.584,"verify_s":121.662,"rows":100000000,"invalid":0,"sum_id":5000000050000000,"table_bytes":3624869888},{"stage":"refresh","build_s":120.999,"verify_s":93.041,"rows":100000000,"invalid":0,"sum_id":5000000050000000,"table_bytes":3624845312}],"models":[["Subscriptions",11,"sensitive"],["Energy platform",5,"sensitive"],["Industrial operations",5,"stable"],["Territories",5,"stable"]]}},"recovery":[{"name":"DuckDB","recovered":49,"elapsed_ms":600600},{"name":"PostgreSQL","recovered":53,"elapsed_ms":600974}],"fixes":[{"name":"Subscriptions","change":"7 days \u2192 10 days","detail":"The nine-day delay passed. An eleven-day delay still lost a payment.","good":"pass","bad":"block"},{"name":"Energy platform","change":"48 hours \u2192 52 hours","detail":"The 51-hour delay passed. A 53-hour delay still lost a record.","good":"pass","bad":"block"}],"reviews":[{"name":"Pull request","decision":"pass","base":31.577,"head":28.44},{"name":"Merge group","decision":"block","base":24.934,"head":32.127}],"arrivals":[{"title":"Service requests","late":"sensitive","ordered":"stable","model":"stg_311__request_versions"},{"title":"Order snapshots","late":"stable","ordered":"stable","model":"fct_orders"},{"title":"Order events","late":"sensitive","ordered":"stable","model":"fct_orders"},{"title":"Event activity","late":"sensitive","ordered":"stable","model":"fct_events_incremental"},{"title":"E-commerce","late":"sensitive","ordered":"stable","model":"fct_orders"},{"title":"Lakehouse","late":"sensitive","ordered":"stable","model":"fct_orders"}]};
function put(parent,tag,text="",cls=""){
  const n=document.createElement(tag);
  n.textContent=text;
  if(cls)n.className=cls;
  parent.appendChild(n);
  return n;
}
const delta=[-10,-30,5,-10], cuts=[];
let mask=1;
delta.forEach((v,i)=>{
  const event=put(byId("events"),"div","","event");
  put(event,"small","0"+(i+1));
  put(event,"b",v>0?"+"+v:"−"+Math.abs(v));
  if(i===3)return;
  const button=put(byId("events"),"button","","cut");
  button.setAttribute("aria-label","Boundary after transfer "+(i+1));
  put(button,"span");
  button.onclick=()=>{mask ^= (1<<i);render()};
  cuts.push(button);
});
function render(){
  const batches=[[]], fixed=byId("fix").checked;
  delta.forEach((v,i)=>{
    batches.at(-1).push(v);
    if(mask&(1<<i))batches.push([]);
  });
  cuts.forEach((b,i)=>{
    const on=!!(mask&(1<<i));
    b.setAttribute("aria-pressed",on);
    b.firstChild.textContent=on?"−":"+";
  });
  byId("groups").replaceChildren();
  let a=100, lost=0;
  batches.forEach((group,i)=>{
    put(byId("groups"),"i").style.flex=group.length;
    const applied=(fixed||!i)?group:group.slice(-1);
    lost+=group.length-applied.length;
    for(const v of applied)a+=v;
  });
  byId("count").textContent=batches.length+" batch"+(batches.length>1?"es":"");
  byId("values").textContent="A "+a+" · B "+(200-a);
  byId("observed").firstChild.style.width=a/2+"%";
  byId("observed").classList.toggle("bad",a!==55);
  byId("result").className="status "+(a===55?"ok":"fail");
  byId("result").textContent=a===55?"Match · Both balances agree.":"Mismatch · Bin A is "+Math.abs(a-55)+(a>55?" over":" under")+". The total is still 200.";
  byId("why").textContent=fixed?"All four movements count. Every split now matches the full refresh.":lost?"Only the last transfer in each later batch counts. This split drops "+lost+" of the four movements.":"No movement was skipped. Try leaving two or more transfers in a later batch.";
}
byId("fix").onchange=render;
byId("reset").onclick=()=>{mask=1;byId("fix").checked=false;render()};
render();
function activate(parent,selected){
  for(const b of parent.children)b.setAttribute("aria-pressed",b===selected);
}
function showMajor(b){
  activate(byId("major"),b);
  const d=data.majors[b.textContent];
  byId("restarts").textContent="In a separate 10-minute run, PostgreSQL "+d.version+" recovered from "+d.restarts+" immediate server shutdowns with fsync on. Slowest restart to connection · "+(d.slowest/1000).toFixed(3)+" s.";
  byId("projects").replaceChildren();
  for(const [name,matched,outcome] of d.models){
    const row=put(byId("projects"),"div","","row"), left=put(row,"div");
    put(left,"strong",name);
    put(left,"span",matched+" paired checks matched","note");
    put(row,"span",outcome,"tag"+(outcome==="stable"?"":" fail"));
  }
  byId("build").textContent="PostgreSQL "+d.version;
  byId("stages").replaceChildren();
  for(const stage of d.stages){
    const block=put(byId("stages"),"div");
    put(block,"small",stage.stage.toUpperCase(),"mono");
    put(block,"span",stage.rows/1e6+"M");
    put(block,"small",stage.build_s.toFixed(1)+" s");
  }
  byId("timing").textContent="Build times only, fsync off. Separate row checks took "+d.stages.reduce((t,s)=>t+s.verify_s,0).toFixed(1)+" s in total. No ID or amount errors.";
}
for(const b of byId("major").children)b.onclick=()=>showMajor(b);
showMajor(byId("major").lastChild);
byId("soak").textContent=data.recovery.map(r=>r.name+" recovered after "+r.recovered+" writer exits in "+(r.elapsed_ms/60000).toFixed(1)+" min.").join(" ")+" These two runs interrupted clients only.";
for(const r of data.reviews){
  const row=put(byId("checks"),"div","","row"), left=put(row,"div");
  put(left,"strong",r.name);
  put(left,"span",r.base+" s → "+r.head+" s","note");
  put(row,"span",r.decision,"tag"+(r.decision==="pass"?"":" fail"));
}
for(const r of data.fixes){
  const card=put(byId("experiments"),"article","","experiment");
  put(card,"h3",r.name);
  const row=put(card,"div","","row");
  put(row,"b",r.change,"mint");
  put(row,"span","Holdout · "+r.good,"tag");
  put(card,"p",r.detail+" Export for the longer delay","note");
  put(card,"div",r.bad.toUpperCase(),"tag fail space");
}
function arrivals(button){
  activate(byId("arrivals"),button);
  const late=button.textContent==="Late";
  byId("sequence").replaceChildren();
  for(const [index,day] of (late?[15,9,16]:[9,15,16]).entries()){
    const step=put(byId("sequence"),"div","","pulse"+(late&&index===1?" lag":""));
    put(step,"small","Event "+(index+1));put(step,"b","Jan "+day);
  }
  byId("outcomes").replaceChildren();
  let losses=0;
  for(const item of data.arrivals){
    const status=late?item.late:item.ordered;
    const card=put(byId("outcomes"),"div","","case");
    put(card,"strong",item.title);
    put(card,"span",status,"tag"+(status==="stable"?"":" fail"));
    put(card,"small",item.model,"mono");
    if(status!=="stable")losses++;
  }
  byId("impact").textContent=losses?losses+" of 6 first diverge at step 2. The snapshot model stays stable.":"All six cases match a fresh rebuild. Select Late to change just the arrival order.";
}
for(const b of byId("arrivals").children)b.onclick=()=>arrivals(b);
arrivals(byId("arrivals").lastChild);
const guides=[
["Install","Install from source","From the extracted project root, use a clean Python environment. The PostgreSQL requirements include both adapters.","python -m pip install -r requirements-postgres.txt .\nbatchrift --version","Use trusted local models only. dbt runs project code."],
["First replay","Check a file input","Run the included DuckDB model. Compare each result with a fresh rebuild.","batchrift matrix examples/ingest/case.json --engine duckdb --stream --explain --out run.json\nbatchrift diagnose run.json","A stable result covers only the tested inputs and splits."],
["SQL fix","Test a lookback edit","Supply a failing training case and a later case with distinct event timestamps. Adapt the project path and field to your own model.","batchrift repair train.json --project project --derive-from raw.payments.created_at --holdout unseen.json --proposal-out edit.json --out check.json","A blocked check exits with code 1 and exports no edit. Review successful proposals before use."],
["Recovery","Plan a full day","Use a continuously available host. Short rehearsals do not meet the full-day requirement. These commands request a new 24-hour run.","batchrift soak --engine duckdb --seconds 86400 --interval 30 --interrupt-every 10 --max-gap 120 --journal day.txt --out day.json\nbatchrift verify-soak day.json --journal day.txt --min-seconds 86400","The verifier checks the entire journal. Never splice together partial runs."],
["Merge queue","Compare two revisions","The included workflow uses clean Git checkouts and the case stored at the base commit. Run the local simulation with Bash, Git and PostgreSQL 16 tools on PATH.","python validation/review9.py queue-results","A stable pull request passes within the timing limit. The deliberately faulty merge group must be blocked."],
["Evidence","Check a full-day run","Use the ZIP generated by the endurance harness. The default threshold is 86,400 seconds.","python validation/long_run9.py day-run\nbatchrift qualify day-run/evidence.zip","The command cross-checks both journals and returns a blocking decision on short runs. A full run needs a continuously available host."],
["Audit","Replay the archived results","Run the standalone verification from the repository root.","python evidence/v10/day/audit.py","The audit checks the recorded clocks, cycle order, expected restarts and paired summaries."],
["Scale","Start small","Put PostgreSQL 18 server tools on PATH. Use an unprivileged account and a disposable workspace.","python validation/pg_scale9.py 18 smoke.json --rows 10000","Omit the row option to generate 100 million rows. Allow ample disk space for table files, WAL and sorting."]
];
guides.forEach(([name,title,desc,code,end])=>{
  const b=put(byId("topics"),"button",name);
  b.onclick=()=>{
    activate(byId("topics"),b);
    const c=byId("command");
    c.replaceChildren();
    put(c,"h3",title);put(c,"p",desc);put(put(c,"pre"),"code",code);put(c,"p",end);
  };
});
byId("topics").firstChild.click();
