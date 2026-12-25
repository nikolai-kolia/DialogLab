"use strict";
const $=id=>document.getElementById(id);
const bind=(id,fn)=>$(id).addEventListener("click",fn);
const txt=(id,value)=>{$(id).textContent=value;};
const el=(tag,caption)=>{const node=document.createElement(tag);node.textContent=caption;return node;};
const app=JSON.parse($("meta").textContent), transport=JSON.parse($("sounds").textContent);
$("sounds").remove();
const player=$("audio"), scope=$("scope"), storage="DialogLab.owner.v1."+MANIFEST;
let key="T01-B", current=key, selectedBlob, url, peaks, generation=0, stopAt=0, audioOK=false;
let entries={}, pending=null, memoryOK=true, saveStep=0, dirty=false, snapshot=null;
const locallyLoaded=new Map();
const past=Object.keys(app.history);
const list=()=>scope.value==="past"?past:app[scope.value];
const row=()=>app.copies[current], card=()=>app.cards[key], old=()=>scope.value==="past";
const own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
const assert=(x,why)=>{if(!x)throw new Error(why);};
const fmt=v=>(v/1000).toFixed(2).replace(".",",");
const stamp=ms=>String(Math.floor(ms/60000)).padStart(2,"0")+":"+fmt(ms%60000).padStart(5,"0");
const span=([a,b])=>fmt(a)+"–"+fmt(b);
const canonical=v=>Array.isArray(v)?"["+v.map(canonical).join(",")+"]":v!==null&&typeof v==="object"?
    "{"+Object.keys(v).sort().map(k=>JSON.stringify(k)+":"+canonical(v[k])).join(",")+"}":JSON.stringify(v);
async function sha(bytes){
  const u=new Uint8Array(await crypto.subtle.digest("SHA-256",bytes));
  return [...u].map(i=>i.toString(16).padStart(2,"0")).join("");
}
const digest=v=>sha(new TextEncoder().encode(canonical(v)));
function message(value,bad=false){
  txt("message",value); $("message").classList.toggle("bad",bad);
}
function download(name,blob){
  const a=el("a","");
  a.href=URL.createObjectURL(blob); a.download=name; document.body.append(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(a.href),30000);
}
function record(){
  return entries[key]??{code:key,version:app.copies[key].version,wav_sha256:app.copies[key].wav,
                        comment:"",full:false,answers:{},when:""};
}
function complete(k){
  const e=entries[k];
  return e?.full===true && app.cards[k].questions.every(q=>own(e.answers,q));
}
function hold(k){
  const a=entries[k]?.answers??{};
  return Object.values(a).some(v=>["risk","uncertain","hold","lost"].includes(v)) ||
       (k==="T01-B" && a.version==="prior" || a.meaning==="partial");
}
function object(v){return v && typeof v==="object"&&!Array.isArray(v);}
function fields(value,names){return object(value)&&canonical(Object.keys(value).sort())===canonical([...names].sort());}
async function validated(raw){
  assert(new TextEncoder().encode(raw).length<=262144,"Слишком большой JSON.");
  const env=JSON.parse(raw);
  assert(fields(env,["payload","sha256"])&&await digest(env.payload)===env.sha256,"Не совпадает SHA-256 ответов.");
  const p=env.payload;
  assert(fields(p,["schema","manifest","copies","entries","purpose"])&&p.purpose==="notes_only"&&
      p.schema==="dialoglab-owner-listen/1"&&p.manifest===MANIFEST&&canonical(p.copies)===canonical(app.copies),
      "Другая версия очереди, карты или аудио.");
  assert(object(p.entries),"Несовместимый набор ответов.");
  for(const [k,e] of Object.entries(p.entries)){
    const meta=app.copies[k];
    assert(own(app.cards,k)&&fields(e,["when","answers","full","comment","code","version","wav_sha256"])&&
        e.code===k && e.version===meta.version && e.wav_sha256===meta.wav,"Другая запись или версия WAV.");
    assert(typeof e.full==="boolean"&&typeof e.comment==="string"&&e.comment.length<=1000&&object(e.answers)&&
           typeof e.when==="string"&&/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$/.test(e.when)&&
           new Date(e.when).toISOString()===e.when,"Повреждён ответ.");
    for(const [q,v] of Object.entries(e.answers)){
      assert(app.cards[k].questions.includes(q)&&typeof v==="string"&&own(app.questions[q].choices,v),"Недопустимый вариант ответа.");
    }
  }
  return p.entries;
}
async function envelope(){
  const data={schema:"dialoglab-owner-listen/1",manifest:MANIFEST,purpose:"notes_only",copies:app.copies,
              entries:JSON.parse(JSON.stringify(entries))};
  return JSON.stringify({payload:data,sha256:await digest(data)},null,2);
}
async function store(){
  const step=++saveStep;
  dirty=true;txt("saved","Сохраняю…");
  try{
    const raw=await envelope();
    if(step!==saveStep)return;
    if(memoryOK){
      if(localStorage.getItem(storage)!==snapshot)throw Error("конфликт вкладок");
      localStorage.setItem(storage,raw);
      if(localStorage.getItem(storage)!==raw)throw Error("запись не удалась");
      snapshot=raw;txt("saved","Сохранено в этом браузере");
      return;
    }
  }catch{memoryOK=false;}
  txt("saved","Только в памяти. Скачайте JSON!");
  message("Невозможно безопасно обновить локальное хранилище. Скачайте ответы перед закрытием. Проверьте другие вкладки.",true);
}
function changed(mut){
  if(old())return;
  const e=record();mut(e);e.when=new Date().toISOString();entries[key]=e;
  renderProgress();renderState();store();
}
function renderProgress(){
  const order=list(), total=order.length;
  const scrollLeft=$("list").scrollLeft,scrollTop=$("list").scrollTop;
  const n=order.filter(k=>old()?app.history[k]:complete(k)).length;
  $("done").max=total;$("done").value=n;
  txt("count",old()?"По вашему сообщению · "+n+" из "+total:"Заполнено "+n+" из "+total+" · без допуска");
  const box=$("list");box.replaceChildren();
  for(const k of order){
    const button=el("button",k==="T01-B"?"T01 · Б":k);
    const status=old()?"история":complete(k)?(hold(k)?"есть вопрос":"записано"):entries[k]?"черновик":stamp(app.copies[k].duration);
    button.append(el("small",status));
    button.dataset.key=k;
    button.classList.toggle("active",k===key);
    button.onclick=()=>openCard(k);
    box.append(button);
  }
  box.scrollTop=scrollTop;box.scrollLeft=scrollLeft;
  txt("estimate",{
    now:"Один полный проход · около 2–3 минут с ответами. T00 повторять не нужно.",
    short:"Только после выбора волны. Эти 10 входят и в большой план. Аудио 22 мин 24 с.",
    more:"Только для расширения. Подключите Wave6.dlm или проверенные WAV из папки Owner/audio.",
    past:"Исходные версии. Повторное прослушивание необязательно."
  }[scope.value]);
}
function renderState(){
  if(old())return;
  for(const b of document.querySelectorAll("[data-q]")){
    b.setAttribute("aria-pressed",String(record().answers[b.dataset.q]===b.dataset.choice));
  }
  const readA=current!==key;
  txt("warn",readA?"Сейчас звучит А. Вернитесь к Б, чтобы записать наблюдения.":!audioOK?"Заметки доступны после сверки WAV.":"");
  for(const b of document.querySelectorAll("#answers input,#answers button,#answers textarea")){
    b.disabled=readA||!audioOK;
  }
  txt("decision",hold(key)?"Есть сомнение. Сохраните заметки и отложите выдачу.":complete(key)?
      "Заметки заполнены. Формальный QC проводится отдельно.":"Ответьте на вопросы и укажите факт полного прослушивания лично.");
  txt("next",list().length===1||list().every(complete)?"Скачать ответы ↓":"Следующая карточка");
}
function renderQuestions(){
  $("answers").hidden=old();$("readOnly").hidden=!old();
  if(old())return;
  const box=$("questions");box.replaceChildren();
  card().questions.forEach((q,i)=>{
    const section=el("div",""),group=el("div","");
    group.className="actions";group.setAttribute("role","group");
    group.setAttribute("aria-label",app.questions[q].title);
    section.append(el("p",(i+1)+". "+app.questions[q].title),group);
    for(const [v,label] of Object.entries(app.questions[q].choices)){
      const b=el("button",label);b.dataset.q=q;b.dataset.choice=v;
      b.onclick=()=>changed(e=>{if(e.answers[q]===v)delete e.answers[q];else e.answers[q]=v;});
      group.append(b);
    }
    box.append(section);
  });
  $("listenAll").checked=record().full; $("comment").value=record().comment;
  txt("explicit","Я лично прослушал всю копию "+app.copies[key].name+" в указанной версии.");
  txt("saved",memoryOK?(entries[key]?"Есть локальные заметки":"Автосохранение"):"Скачайте JSON");
  renderState();
}
async function exportNotes(){
  const step=saveStep;
  try{
    const bytes=await envelope(); await validated(bytes);
    download("DialogLab-Notes-"+new Date().toISOString().replaceAll(":","-")+".json",new Blob([bytes],{type:"application/json"}));
    if(step===saveStep)dirty=false;
    message("JSON подготовлен. Проверьте файл в «Загрузках» и храните отдельно от комплекта. Закрытые заметки не передавайте экспертам.");
  }catch{message("Не удалось выгрузить JSON. Не закрывайте страницу.",true);}
}
function applyPending(){
  if(!pending)return;
  entries={...entries,...pending};pending=null;
  $("conflict").close();renderProgress();renderQuestions();store();
  message("Совместимые заметки загружены. Версии и контрольные суммы совпали.");
}
async function importNotes(file){
  try{
    assert(file.size<=262144,"Проверьте размер JSON.");
    pending=await validated(await file.text());
    const conflicts=Object.keys(pending).filter(k=>own(entries,k)&&canonical(entries[k])!==canonical(pending[k]));
    if(conflicts.length){
      txt("diff","Расходятся карточки "+conflicts.join(", ")+". Остальные имеющиеся заметки сохранятся.");
      $("conflict").showModal();
    }else applyPending();
  }catch(error){pending=null;message("Импорт отменён. "+(error instanceof SyntaxError?"Повреждён JSON.":error.message),true);}
}


function bytes64(b64){
  const chars=atob(b64),out=new Uint8Array(chars.length);
  for(let n=0;n<out.length;n++)out[n]=chars.charCodeAt(n);
  return out;
}
function makeWav(x,positiveScale){
  const buffer=new ArrayBuffer(44+x.length*2), dv=new DataView(buffer);
  const str=(i,s)=>[...s].forEach((letter,j)=>dv.setUint8(i+j,letter.charCodeAt(0)));
  const u32=(i,v)=>dv.setUint32(i,v,true),u16=(i,v)=>dv.setUint16(i,v,true);
  str(0,"RIFF");u32(4,36+2*x.length);str(8,"WAVEfmt ");u32(16,16);u16(20,1);u16(22,1);
  u32(24,16000);u32(28,32000);u16(32,2);u16(34,16);str(36,"data");u32(40,2*x.length);
  for(let i=0;i<x.length;i++)dv.setInt16(44+2*i,Math.max(-32768,Math.min(32767,Math.round((x[i]<0 ? 32768 : positiveScale)*x[i]))),true);
  return buffer;
}
async function verifiedWav(k){
  const c=app.copies[k];
  let buf;
  if(locallyLoaded.has(k))buf=await locallyLoaded.get(k).arrayBuffer();
  else{
    assert(transport[k],"Подключите Wave6.dlm из второго комплекта или одноимённый WAV версии owner-derived-1.");
    const raw=bytes64(transport[k]);
    assert(await sha(raw)===c.flac,"Изменены данные FLAC.");
    const offline=new OfflineAudioContext(1,1,16000);
    const decoded=await offline.decodeAudioData(raw.buffer);
    assert(decoded.sampleRate===16000 && decoded.numberOfChannels===1&&decoded.length===c.frames,"Неполное декодирование.");
    // Chromium переводит положительные значения через 32767, некоторые сборки через 32768.
    // Допускается только побайтовое совпадение исходного WAV и его PCM.
    const samples=decoded.getChannelData(0);
    buf=makeWav(samples,32767);
    if(await sha(buf)!==c.wav)buf=makeWav(samples,32768);
  }
  assert(await sha(buf)===c.wav&&await sha(new Uint8Array(buf,44))===c.pcm,"Сумма WAV не совпала. Попробуйте обновлённый Chrome или Edge либо проверенный WAV.");
  return buf;
}
async function loadFiles(files){
  try{
    assert(files.length>0&&files.length<=19,"Выберите до 19 копий.");
    const plus={}, local=new Map();
    for(const f of files){
      if(f.name.toLowerCase().endsWith(".dlm")){
        assert(f.size<=24*1024*1024,"Неожиданный размер.");
        const obj=JSON.parse(await f.text());
        assert(obj.schema==="pilot-extra/1" && obj.manifest===MANIFEST&&
            fields(obj.tracks,app.more),"Другая поставка.");
        for(const k of app.more){
          assert(await sha(bytes64(obj.tracks[k]))===app.copies[k].flac,"Изменён FLAC "+k);
          plus[k]=obj.tracks[k];
        }
      }else{
        assert(f.size<=12*1024*1024,"Неподходящий WAV.");
        const h=await sha(await f.arrayBuffer());
        const k=Object.keys(app.copies).find(s=>app.copies[s].wav===h);
        assert(k,"Этот WAV не входит в манифест.");
        local.set(k,f);
      }
    }
    Object.assign(transport,plus);
    for(const [k,v] of local)locallyLoaded.set(k,v);
    if(Object.keys(plus).length&&scope.value!=="more")scope.value="more";
    await openCard(list().includes(key)?key:list()[0]);
    if(audioOK)message("Копии сверены. Для следующего сеанса подключите дополнение повторно.");
  }catch{message("Подключение отменено. Проверьте комплект, версию и SHA-256 выбранных файлов.",true);}
}
function time(){
  txt("time",stamp(Math.floor(player.currentTime*1000))+" / "+stamp(row().duration));
  $("seek").value=player.currentTime*1000;
  draw();
}
function draw(){
  const c=$("wave"), ratio=Math.min(2,window.devicePixelRatio||1);
  const w=Math.round(c.clientWidth*ratio),h=Math.round(c.clientHeight*ratio);
  if(!w||!h)return;
  c.width=w;c.height=h;
  if(!peaks)return;
  const g=c.getContext("2d"),scale=w/row().duration;
  function tint([a,b],col){g.fillStyle=col;g.fillRect(a*scale,0,(b-a)*scale,h);}
  for(const s of row().masks)tint(s,"#ccd6dd");
  if(!old())tint(card().spot,"#ffe1a6");
  const x=player.currentTime*1000*scale;
  const bars=Math.max(1,Math.floor(w/(2.7*ratio)));
  for(let i=0;i<bars;i++){
    let amp=0;
    for(let n=Math.floor(i*peaks.length/bars);n<(i+1)*peaks.length/bars;n++)amp=Math.max(amp,peaks[n]);
    const height=Math.max(1,Math.sqrt(amp/32768)*h*.95);
    g.fillStyle=(i*w/bars)<x?"#078475":"#34597a";g.fillRect(i*w/bars,(h-height)/2,w/bars*.65,height);
  }
  for(const [a] of row().parts.slice(1)){g.fillStyle="#7957ae";g.fillRect(a*scale,0,2*ratio,h);}
  g.fillStyle="#ba460d";g.fillRect(Math.min(w-2*ratio,x),0,2*ratio,h);
}
function freezeAudio(flag){
  audioOK=!flag;
  for(const k of ["play","back","whole","spot","context","seek","rate","audioFile"])$(k).disabled=flag;
  renderState();
}
async function openCard(k,version=k,position=0){
  const tick=++generation;
  player.pause();stopAt=0;peaks=null;selectedBlob=null;
  player.removeAttribute("src");player.load();
  if(url){URL.revokeObjectURL(url);url=null;}
  key=k;current=version;
  const c=row();
  $("seek").max=c.duration;
  renderProgress();renderQuestions();freezeAudio(true);
  txt("status",old()?"История · только чтение":key==="T01-B"?"Перед калибровкой":"Только при выборе контакта");
  txt("title",key==="T01-B"?"T01 · "+(current===key?"новое окончание Б":"прежняя версия А"):key+" · полная копия");
  txt("prompt",old()?"Это предыдущая версия. Новые ответы здесь не записываются.":key==="T01-B"?
      "Прослушайте всю Б при 1×. В конце обратите внимание на тихий второй голос. Для сравнения выберите А или Б.":card().hint);
  $("compare").hidden=key!=="T01-B";
  $("vB").setAttribute("aria-pressed",String(current===key));$("vA").setAttribute("aria-pressed",String(current!==key));
  $("spot").hidden=$("context").hidden=old();
  txt("mask",key==="T01-B"?"Маска "+span(c.masks[0])+" с":"Масок "+c.masks.length+(c.parts.length>1?" · стык отмечен фиолетовым":""));
  txt("check",old()?"":"Проверка "+span(card().spot)+" с");$("check").hidden=old();
  txt("mode",key==="T01-B"&&current!==key?"В А зона сравнения полностью заглушена.":"Смена скорости не изменяет таймкоды. Воспроизведение не подтверждает проверку.");
  txt("hash",c.name+" · "+c.version+"\nSHA-256 "+c.wav+"\nМаски, с\n"+(c.masks.map(span).join("\n")||"нет"));
  txt("integrity","Проверяю WAV…");$("integrity").classList.remove("bad");time();
  try{
    const buf=await verifiedWav(current);
    if(generation!==tick)return;
    const pcm=new Int16Array(buf,44);
    peaks=new Uint16Array(2200);
    for(let n=0;n<pcm.length;n++){
      const i=Math.floor(n*peaks.length/pcm.length);
      peaks[i]=Math.max(peaks[i],Math.abs(pcm[n]));
    }
    selectedBlob=new Blob([buf],{type:"audio/wav"});
    url=URL.createObjectURL(selectedBlob);
    await new Promise((ok,fail)=>{
      const timer=setTimeout(()=>failed(),10000);
      function clear(){clearTimeout(timer);player.removeEventListener("loadedmetadata",ready);player.removeEventListener("error",failed);}
      function ready(){clear();ok();}
      function failed(){clear();fail(Error("Браузер не открыл WAV."));}
      player.addEventListener("loadedmetadata",ready);player.addEventListener("error",failed);
      player.src=url;player.load();
    });
    if(generation!==tick)return;
    assert(Math.abs(player.duration*1000-c.duration)<1,"Длительность не совпала.");
    player.currentTime=Math.max(0,Math.min(position,c.duration/1000));
    player.playbackRate=Number($("rate").value);player.muted=false;player.volume=1;
    txt("integrity","✓ SHA-256 совпал");freezeAudio(false);time();
  }catch(e){
    if(generation!==tick)return;
    txt("integrity","Аудио недоступно");$("integrity").classList.add("bad");
    txt("mode",e.message);freezeAudio(true);
  }
}
function clip(context){
  let [a,b]=card().spot;
  const part=row().parts.find(([s,e])=>s<=a&&b<=e);
  if(context){
    a=Math.max(part?part[0]:0,a-5000);b=Math.min(part?part[1]:row().duration,b+5000);
    if(key==="T01-B")a=32000;
  }
  playBetween(a,b,"Фрагмент "+span([a,b])+" с"+(current!==key&&!context?". В А здесь цифровая тишина.":""));
}
function playBetween(a,b,label){
  if(!audioOK)return;
  stopAt=b/1000;player.currentTime=a/1000;
  txt("mode",label);
  player.play().catch(()=>txt("mode","Повторите запуск в активном окне."));
}
function frame(){
  if(player.paused)return;
  if(stopAt&&player.currentTime>=stopAt){
    player.pause();player.currentTime=stopAt;stopAt=0;
  }else requestAnimationFrame(frame);
  time();
}
player.onplay=()=>{txt("play","Ⅱ Пауза");requestAnimationFrame(frame);};
player.onpause=()=>{txt("play","▶ Слушать");time();};
player.onended=()=>{stopAt=0;time();};
player.ontimeupdate=()=>{if(stopAt&&player.currentTime>=stopAt&&!player.paused){player.pause();stopAt=0;}time();};
window.addEventListener("resize",draw);
$("seek").oninput=()=>{stopAt=0;player.currentTime=Number($("seek").value)/1000;time();};
$("rate").onchange=()=>{player.playbackRate=Number($("rate").value);};
bind("back",()=>{stopAt=0;player.currentTime=Math.max(0,player.currentTime-3);time();});
bind("whole",()=>playBetween(0,row().duration,"Вся запись. Прослушайте без пропусков. Подтверждение остаётся за вами."));
bind("spot",()=>clip(false));bind("context",()=>clip(true));
bind("play",()=>{if(!player.paused){player.pause();return;}if(player.ended)player.currentTime=0;
  player.play().catch(()=>txt("mode","Не удалось начать. Повторите запуск."));});
bind("audioFile",()=>{if(audioOK&&selectedBlob)download(row().name,selectedBlob);});
bind("vA",()=>openCard(key,"T01",player.currentTime));
bind("vB",()=>openCard(key,"T01-B",player.currentTime));
bind("save",exportNotes);bind("oldSave",exportNotes);
bind("load",()=>$("json").click());
bind("add",()=>$("files").click());
$("json").onchange=async e=>{const f=e.target.files[0];e.target.value="";if(f)await importNotes(f);};
$("files").onchange=async e=>{const f=[...e.target.files];e.target.value="";if(f.length)await loadFiles(f);};
bind("cancel",()=>{pending=null;$("conflict").close();});bind("apply",applyPending);
$("listenAll").onchange=()=>changed(e=>{e.full=$("listenAll").checked;});
$("comment").oninput=()=>changed(e=>{e.comment=$("comment").value;});
bind("next",()=>{
  if(list().length===1||list().every(complete)){exportNotes();return;}
  const idx=list().indexOf(key);
  const next=[...list().slice(idx+1),...list().slice(0,idx)].find(k=>!complete(k));
  if(!next){exportNotes();return;}
  openCard(next);$("player").scrollIntoView();
});
scope.onchange=()=>openCard(list()[0]);
bind("past",()=>{scope.value="past";openCard("T01");});
bind("goNow",()=>{scope.value="now";openCard("T01-B");});
window.addEventListener("beforeunload",e=>{if(dirty&&!memoryOK){e.preventDefault();e.returnValue="";}});
window.addEventListener("storage",e=>{if((e.key===storage||e.key===null)&&e.newValue!==snapshot){
  memoryOK=false;message("Другая вкладка изменила хранилище. Скачайте эту версию отдельно.",true);
}});
async function init(){
  assert(window.isSecureContext&&crypto.subtle,"Откройте извлечённый HTML локально в новом Chrome или Edge.");
  assert(await digest(app)===MANIFEST,"Манифест не совпадает. Распакуйте проверенный архив.");
  txt("historyInfo",past.map(k=>k+" · "+(app.history[k]?"прослушано целиком по вашему сообщению":"нет отметки")).join(". ")+
     (app.probe.overall==="not_checked"?". Для А общая узнаваемость осталась без отметки.":""));
  try{
    snapshot=localStorage.getItem(storage);
    if(snapshot!==null)entries=await validated(snapshot);
    message("");
  }catch{memoryOK=false;message("Локальная копия недоступна или несовместима. Загрузите свой JSON. Обязательно скачайте свежий перед закрытием.",true);}
  await openCard(key);
}
init().catch(e=>{message(e.message,true);$("review").hidden=true;document.querySelector("aside").hidden=true;$("save").disabled=$("load").disabled=true;});
