"use strict";

/* Вспомогательные данные не попадают в первичный бланк. Аудио хранит только сервер. */
const sections = ["K1","K2","K3","K4","K5","K6","K7","K8","outcome"];
const shortTitles = ["Контакт","Потребности","Слушание","Предложение","Ценность","Возражение","Ясность","Завершение","Исход"];
const illustrations = [
  "Проверьте, как собеседники договорились, кто и когда может говорить. Без слышимого начала данных может не хватать.",
  "Уточнение допустимого срока помогает выявить новое ограничение. Для K3 отдельно ищите реакцию на уже сказанное.",
  "После поправки продавец перепроверяет исходное условие и меняет объяснение. Простое повторение не показывает такой адаптации.",
  "Различайте перечень свойств и объяснение порядка использования. Проверка фактов о товаре сюда не входит.",
  "Ищите связь между свойством и задачей конкретного собеседника. Общее обещание выгоды и разбор ограничения различаются.",
  "Выделите само сомнение и последующую реакцию. Короткий отказ не всегда содержит возражение.",
  "Продавец заметил затруднение и переформулировал объяснение. Одна пауза, акцент или тембр не определяют уровень.",
  "Отличайте понятный следующий шаг от вежливой реплики. При технической потере конца данных для K8 может не хватать."
];
const counterNames = ["initial_ms","replay_ms","form_ms","other_active_ms","break_ms","briefing_ms"];
function msPosition(audio,duration) {
  return Math.min(Math.round(duration*1000), Math.max(0, Math.round(1000*audio.currentTime)));
}
function secs(ms) { return String(ms/1000).replace(".",",") + " с"; }
function rangeLabel(pair) { return pair.map(ms=>String(ms/1000).replace(".",",")).join("–")+" с"; }
function durationOf(spans) { return spans.reduce((s,[x,y])=>s+y-x,0); }
function mergePlayed(a,b) {
  const merged=[];
  for(const [x,y] of [...a,...b].sort((l,r)=>l[0]-r[0])) {
    if(y<=x)continue;
    const prev=merged.at(-1);
    if(prev && x<=prev[1])prev[1]=Math.max(prev[1],y);
    else merged.push([x,y]);
  }
  return merged;
}
function startState() {
  const now=Date.now();
  return {started_ms:now,stopped_ms:now,paused:false,briefing:false,played:[],faults:[],
    ...Object.fromEntries(counterNames.map(name=>[name,0]))};
}

/* Каждый целый миллисекундный отрезок учтён ровно один раз. В плеере очередная
   доля первичного времени ограничена приростом охваченных участков media.played.
   Другие затраты и ручной ввод во время звука отдельно не добавляются. */
class WorkClock {
  constructor(e,audio) {
    this.e=e;this.audio=audio;
    this.duration=Math.round(e.duration*1000);
    this.playing=false;this.filling=false;this.last=Math.round(performance.now());
    this.mode="other_active_ms";
    this.exposed=e.status==="draft"||e.record.role!=="";
    this.restore();
  }
  get data(){return this.e.work.timing;}
  fault(code){if(this.data&&!this.data.faults.includes(code))this.data.faults.push(code);}
  restore(){
    const t=this.data;
    if(!t)return;
    const gap=Date.now()-t.stopped_ms;
    if(gap<0)this.fault("clock");
    if(!t.paused)this.fault("interrupted");
    t.break_ms+=Math.max(0,gap);
    t.stopped_ms+=Math.max(0,gap);
    t.paused=true;this.mode="break_ms";
  }
  start(briefing){
    if(this.data)return;
    this.e.work.timing=startState();
    this.last=Math.round(performance.now());
    if(this.exposed||this.audio.played.length||this.e.dirty||this.audio.currentTime>0)this.fault("late");
    this.data.briefing=briefing;
    this.mode=briefing?"briefing_ms":"other_active_ms";
    this.update();changed(this.e);
  }
  tick() {
    const t=this.data;
    if(!t)return;
    const next=Math.round(performance.now()),dt=Math.max(0,next-this.last);
    this.last=next;
    const drift=Date.now()-t.stopped_ms-dt;
    if(Math.abs(drift)>2000){
      this.fault("clock");
      if(drift>0){t.break_ms+=drift;t.stopped_ms+=drift;}
    }
    t.stopped_ms+=dt;
    if(this.mode==="audio"){
      const played=this.audio.played, intervals=[];
      for(let i=0;i<played.length;i++){
        intervals.push([Math.max(0,Math.round(played.start(i)*1000)),Math.min(this.duration,Math.round(played.end(i)*1000))]);
      }
      const merged=mergePlayed(t.played,intervals);
      if(merged.length>256)this.fault("coverage_limit");
      const fresh=Math.max(0,durationOf(merged)-durationOf(t.played));
      const firstPart=fresh>0&&Math.abs(fresh-dt)<50?dt:Math.min(dt,Math.round(fresh/Math.max(.1,this.audio.playbackRate)));
      t.initial_ms+=firstPart;
      t.replay_ms+=dt-firstPart;
      if(merged.length<=256)t.played=merged;
    }else t[this.mode]+=dt;
  }
  transition(event) {
    const t=this.data;
    this.tick();
    if(event==="playing"){
      this.exposed=true;this.playing=true;
      if(t){
        if(t.paused||t.briefing||document.hidden)this.fault("suspend");
        if(this.audio.playbackRate!==1)this.fault("speed");
        if(this.audio.muted||this.audio.volume===0)this.fault("mute");
      }
    }
    if(["pause","ended","waiting","seeking","error"].includes(event))this.playing=false;
    if(!t)return;
    if(event==="seeking"&&!this.e.restoring&&durationOf(t.played)<this.duration&&
      Math.abs(msPosition(this.audio,this.e.duration)-(t.played[0]?.[1]||0))>80)this.fault("seek");
    if(event==="error")this.fault("media");
    if(this.playing && (this.audio.muted||this.audio.volume===0))this.fault("mute");
    if(this.playing && this.audio.playbackRate!==1)this.fault("speed");
    this.mode=t.paused?"break_ms":t.briefing?"briefing_ms":this.playing?"audio":this.filling?"form_ms":"other_active_ms";
    this.update();
  }
  input(active) { this.filling=active;this.transition("input"); }
  pause() {
    if(!this.data||this.data.paused)return;
    this.audio.pause();this.transition("pause");
    this.data.paused=true;this.transition("break");
  }
  resume() { this.data.paused=false;this.transition("resume"); }
  endBriefing(){this.data.briefing=false;this.transition("work");}
  update() {
    const t=this.data;
    if(!t||this.e!==editor)return;
    const audio=t.initial_ms+t.replay_ms;
    const active=t.stopped_ms-t.started_ms-t.break_ms;
    const label=t.paused?"Перерыв":t.briefing?"Инструктаж":"Замер";
    $("elapsed").textContent=label+" "+clock(active/1000)+" · звук "+clock(audio/1000)+" · форма "+clock(t.form_ms/1000);
    $("timing-detail").textContent="Первый проход "+secs(t.initial_ms)+", повторы "+secs(t.replay_ms)+
      ", прочее "+secs(t.other_active_ms)+", перерывы "+secs(t.break_ms)+", инструктаж "+secs(t.briefing_ms)+
      (t.faults.length?". Замер требует проверки. Ответы сохраняются отдельно.":".");
    $("timer-start").hidden=$("timer-brief").hidden=true;
    $("timer-pause").hidden=false;
    $("timer-problem").hidden=t.faults.includes("technical");
    $("timer-pause").textContent=t.paused?"Продолжить работу":"Перерыв";
    $("timer-work").hidden=!t.briefing||t.paused;
    $("clock-box").classList.toggle("break",t.paused);
    this.e.formBody.inert=t.paused||t.briefing;
    $("audio-tools").inert=t.paused||t.briefing;
    if(t.paused||t.briefing)$("clock-box").open=true;
  }
}
function initTools(e,audio,data) {
  e.work=data.workspace||{section:"K1",position_ms:0,marks:[],selected:null,timing:null};
  e.audio=audio;e.single=true;
  e.pendingStart=null;e.pendingEnd=null;
  e.readonly=e.status==="final";
  if(e.readonly)return;
  e.clock=new WorkClock(e,audio);
  e.checkpoint=setInterval(()=>{
    if(e!==editor||e.readonly||e.status==="final"||e.committing||!e.clock.data||e.clock.data.paused)return;
    e.clock.tick();e.clock.update();
    if(!e.dirty&&!e.saving)changed(e);
  },12000);
  e.counter=setInterval(()=>{
    if(e===editor && e.clock.data && !e.committing && e.status!=="final"){e.clock.tick();e.clock.update();}
  },500);
  for(const type of ["playing","pause","waiting","seeking","seeked","ended","ratechange","volumechange","error"]){
    audio.addEventListener(type,()=>{
      if(editor!==e||e.committing||e.status==="final")return;
      e.clock.transition(type);
      if(["pause","ended","seeked"].includes(type)&&!e.restoring)changed(e);
      if(type==="seeked")e.restoring=false;
    });
  }
  audio.addEventListener("loadedmetadata",()=>{
    if(e.work.position_ms>0&&e.work.position_ms<Math.round(e.duration*1000)){
      e.restoring=true;audio.currentTime=e.work.position_ms/1000;
    }
  },{once:true});
}
function capture(e) {
  if(e.audio.readyState&&!e.restoring)e.work.position_ms=msPosition(e.audio,e.duration);
  if(!e.committing)e.clock?.tick();
  return e.work;
}
function timerPanel(e) {
  const box=el("details",null,"meter");
  box.id="clock-box";
  const label=el("summary","Хронометраж · по согласованию");label.id="elapsed";
  const help=text("Если согласован замер, включите его до прослушивания. Инструктаж учитывают один раз. Первый проход при 1× без перемоток. Отмечайте перерывы.");
  const start=button("Начать замер",()=>{e.clock.start(false);box.open=false;},"","timer-start");
  const briefing=button("С инструктажем",()=>e.clock.start(true),"","timer-brief");
  const begin=button("К работе",()=>{e.clock.endBriefing();box.open=false;changed(e);},"primary","timer-work");
  const pause=button("Перерыв",async()=>{
    if(e.clock.data.paused){e.clock.resume();box.open=false;}
    else e.clock.pause();
    changed(e);await saveDraft(e);
  },"","timer-pause");
  begin.hidden=pause.hidden=true;
  const details=text("");details.id="timing-detail";
  const issue=button("Отметить сбой",()=>{
    if(!e.clock.data)throw Error("Замер ещё не начат.");
    if(!confirm("Исключить этот замер из расчёта из-за технической проблемы? Бланк сохранится."))return;
    e.clock.fault("technical");e.clock.update();changed(e);
  },"","timer-problem");
  issue.hidden=true;
  box.append(label,help,block("inline",start,briefing,begin,pause,issue),details);
  return box;
}

function markPoint(e,idx){
  const at=msPosition(e.audio,e.duration);
  if(idx===0){e.pendingStart=at;e.pendingEnd=null;}
  else e.pendingEnd=at;
  $("range-preview").textContent=(e.pendingStart===null?"…":secs(e.pendingStart))+" → "+(e.pendingEnd===null?"…":secs(e.pendingEnd));
}
function resetMark(e){
  e.pendingStart=e.pendingEnd=null;
  $("range-preview").textContent="Интервал не выбран";
}
function reloadMarks(e){
  const s=$("marks");s.replaceChildren(new Option("Мои интервалы · "+e.work.marks.length,""));
  e.work.marks.forEach((v,i)=>s.add(new Option(rangeLabel(v),String(i))));
  s.value=e.work.selected===null?"":String(e.work.selected);
  for(const btn of document.querySelectorAll(".insert-mark")){
    btn.textContent=e.work.selected===null?"Вставить мой интервал":"Вставить "+rangeLabel(e.work.marks[e.work.selected]);
  }
}
function addMark(e){
  const a=e.pendingStart,b=e.pendingEnd;
  if(a===null||b===null||a>=b||b>Math.round(e.duration*1000))throw Error("Задайте начало и более поздний конец по плееру.");
  let i=e.work.marks.findIndex(p=>p[0]===a&&p[1]===b);
  if(i<0){
    if(e.work.marks.length>=32)throw Error("Сохранено 32 интервала. Удалите ненужную закладку.");
    i=e.work.marks.push([a,b])-1;
  }
  e.work.selected=i;resetMark(e);reloadMarks(e);changed(e);
}
function pasteMark(e,k,it){
  const mark=e.work.marks[e.work.selected];
  if(!mark)throw Error("Отметьте начало и конец в плеере, добавьте закладку и выберите её.");
  if((it.start||it.end)&&!confirm("Заменить только временной интервал этой строки?"))return;
  for(const [i,name] of ["start","end"].entries()){
    it[name]=String(mark[i]/1000);$(k+"-"+name).value=it[name];
  }
  changed(e);
}
function playPause(e){
  if(e.audio.paused)return e.audio.play();e.audio.pause();
}
function markers(e) {
  const hint=el("output","Интервал не выбран");hint.id="range-preview";
  const pick=select([],null,"marks","Мои интервалы");pick.setAttribute("aria-label","Мои интервалы");
  pick.onchange=()=>{e.work.selected=pick.value===""?null:Number(pick.value);reloadMarks(e);changed(e);};
  const go=button("К метке",()=>{const mark=e.work.marks[e.work.selected];if(!mark)throw Error("Выберите интервал.");e.audio.currentTime=mark[0]/1000;},"","go-mark");
  const remove=button("Удалить",()=>{
    const i=e.work.selected;
    if(i===null)return;
    e.work.marks.splice(i,1);e.work.selected=null;reloadMarks(e);changed(e);
  },"","remove-mark");
  const keys=el("details");
  keys.append(el("summary","Клавиши и интервалы"),text("Вне полей ввода пробел управляет плеером, ← и → перемещают на 3 с. I и O задают границы, Enter сохраняет закладку, Esc отменяет выбор. Цифры 1–8 открывают компетенцию, 9 открывает исход. Кнопка вставки переносит только границы в выбранную строку."));
  return block("mark-tools",
    block("inline",button("−3 с",()=>{e.audio.currentTime=Math.max(0,e.audio.currentTime-3);},"","rewind"),
      button("Начало",()=>markPoint(e,0),"","mark-start"),button("Конец",()=>markPoint(e,1),"","mark-end"),
      button("+ Метка",()=>addMark(e),"","mark-add")),
    hint,block("inline",pick,go,remove),keys);
}
function changeSection(e,k,focus=true){
  if(!sections.includes(k))return;
  e.work.section=k;
  for(const id of sections){
    $("item-"+id).hidden=e.single&&id!==k;
    $("nav-"+id).setAttribute("aria-pressed",String(k===id));
  }
  if(focus){
    $("item-"+k).scrollIntoView({block:"nearest"});
    $("heading-"+k).focus({preventScroll:true});
  }
}
function matrix(e){
  const box=block("matrix");
  for(const [idx,k] of sections.entries()){
    const b=button("",()=>changeSection(e,k),"","nav-"+k);
    const status=el("span","·");status.id="value-"+k;
    b.append(el("strong",k==="outcome"?"Итог":k),el("small",shortTitles[idx]),status);
    box.append(b);
  }
  const toggle=button("Все поля",()=>{
    e.single=!e.single;toggle.textContent=e.single?"Все поля":"По одному";
    changeSection(e,e.work.section,false);
  },"","display-all");
  return block("matrix-box panel",block("section-head",el("h2","Ваш бланк"),toggle),box);
}
function nextSection(e){
  const idx=sections.indexOf(e.work.section);
  const todo=new Set(missing(e).map(([field])=>field));
  const k=[...sections.slice(idx+1),...sections.slice(0,idx+1)].find(x=>todo.has(x));
  if(k)changeSection(e,k);
  else if(todo.has("role"))$("role").focus();
  else $("submit-final").focus();
}
function shortcuts(ev){
  const e=editor;
  if(!e||ev.altKey||ev.metaKey||ev.ctrlKey||ev.shiftKey||ev.isComposing||e.committing||
     e.work.timing?.paused||e.work.timing?.briefing||ev.target.closest?.("input,textarea,select,audio,[contenteditable]"))return;
  const k=ev.code;
  if(["Enter","Space"].includes(k)&&ev.target.closest?.("button,a,summary")&&!(k==="Enter"&&ev.target.id==="mark-end"))return;
  let fn;
  if(k==="Space")fn=()=>playPause(e);
  else if(k==="ArrowLeft")fn=()=>{e.audio.currentTime=Math.max(0,e.audio.currentTime-3);};
  else if(k==="ArrowRight")fn=()=>{e.audio.currentTime=Math.min(e.duration,e.audio.currentTime+3);};
  else if(/^Digit[1-9]$/.test(k))fn=()=>changeSection(e,sections[Number(k.slice(-1))-1]);
  else if(!e.readonly)fn={KeyI:()=>markPoint(e,0),KeyO:()=>markPoint(e,1),Enter:()=>addMark(e),Escape:()=>resetMark(e)}[k];
  if(!fn)return;
  ev.preventDefault();if(ev.repeat&&!k.startsWith("Arrow"))return;
  Promise.resolve().then(fn).catch(err=>message(err.message,true));
}
document.addEventListener("keydown",shortcuts);
document.addEventListener("visibilitychange",()=>{
  const e=editor;
  if(!document.hidden||!e||e.readonly||e.committing||e.status==="final")return;
  e.audio.pause();
  if(e.clock.data&&!e.clock.data.paused){e.clock.pause();changed(e);}
  if(e.dirty)saveDraft(e).catch(err=>message(err.message,true));
});
