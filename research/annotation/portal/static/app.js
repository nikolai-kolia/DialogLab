"use strict";

const $ = id => document.getElementById(id);
const main = $("main");
const states = {assigned: "Ожидает оценки", draft: "Черновик", final: "Отправлено"};
const ratings = ["0", "1", "2", "3", "NA", "ND"];
const skillKeys = Array.from({length: 8}, (_, i) => "K" + (i + 1));
let session = null;
let editor = null;
let noticeTimer;
let unsavedDecision = false;

function el(tag, text, cls) {
  const x = document.createElement(tag);
  if (text !== null && text !== undefined) x.textContent = text;
  if (cls) x.className = cls;
  return x;
}
function block(cls, ...nodes) {
  const n = el("div", null, cls);
  n.append(...nodes);
  return n;
}
function button(title, fn, cls = "", id = "") {
  const b = el("button", title, cls);
  b.type = "button";
  if (id) b.id = id;
  b.addEventListener("click", async () => {
    b.disabled = true;
    try { await fn(); }
    catch (e) { message(e.message, true); }
    finally { b.disabled = false; }
  });
  return b;
}
function field(name, input) {
  const label = el("label", name, "field");
  label.append(input);
  return label;
}
function select(rows, value, id, empty = "Выберите вариант") {
  const s = el("select");
  if (id) s.id = id;
  if (empty !== null) s.add(new Option(empty, ""));
  for (const [v, title] of rows) s.add(new Option(title, v));
  s.value = value || "";
  return s;
}
function input(id, type = "text") {
  const i = el("input");
  i.type = type;
  i.id = id;
  return i;
}
function text(s) { return el("p", s, "muted"); }
function clock(t) {
  return Math.floor(t / 60) + ":" + String(Math.floor(t % 60)).padStart(2, "0");
}
function message(s, error = false) {
  clearTimeout(noticeTimer);
  const n = $("message");
  n.textContent = s;
  n.classList.toggle("problem", error);
  if (s && !error) noticeTimer = setTimeout(() => { n.textContent = ""; }, 5500);
}
function header(title, extra) {
  const h = block("page-head", el("h1", title));
  if (extra) h.append(extra);
  return h;
}
function progress(n, total, title) {
  const p = el("progress");
  p.max = total || 1;
  p.value = n;
  p.setAttribute("aria-label", title);
  return block("progress", el("strong", title), p);
}
async function request(path, data) {
  const setting = {credentials: "same-origin", cache: "no-store"};
  if (data !== undefined) {
    setting.method = "POST";
    setting.headers = {"Content-Type": "application/json"};
    if (session) setting.headers["X-CSRF"] = session.csrf;
    setting.body = JSON.stringify(data);
    if (path.endsWith("/draft") && document.hidden) setting.keepalive = true;
  }
  let res;
  try { res = await fetch(path, setting); }
  catch { throw Error("Нет связи с сервером. Проверьте подключение и повторите действие."); }
  const value = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = Error(value.error || "Запрос не выполнен (" + res.status + ").");
    err.status = res.status;
    throw err;
  }
  return value;
}
function leaveView() {
  const last = editor;
  editor = null;
  if (last) {
    clearTimeout(last.timer); clearInterval(last.checkpoint); clearInterval(last.counter);
    last.audio.pause(); last.audio.removeAttribute("src"); last.audio.load();
  }
  unsavedDecision = false;
  message("");
  main.replaceChildren();
  window.scrollTo(0, 0);
}
async function leaveSafely() {
  if (unsavedDecision && !window.confirm("Выйти без сохранения решения?")) return false;
  if (editor && editor.status !== "final") {
    const e=editor;
    e.audio.pause();
    if(e.clock.data && !e.clock.data.paused){e.clock.pause();changed(e);}
    if (e.dirty || e.saving) await saveDraft(e);
  }
  return true;
}
async function logout() {
  if (!await leaveSafely()) return;
  await request("/api/logout", {});
  loginPage();
}
function account() {
  const label = session.user.role === "coordinator" ? "Координатор" : "Эксперт";
  $("account").replaceChildren(el("span", label + " · " + session.user.code), button("Выйти", logout, "", "logout"));
}
function loginPage() {
  leaveView();
  session = null;
  $("account").replaceChildren();
  document.title = "DialogLab · Вход";
  const f = el("form", null, "login panel flow");
  const code = input("invite-code", "password");
  code.required = true;
  code.maxLength = 256;
  code.autocomplete = "one-time-code";
  code.spellcheck = false;
  const submit = el("button", "Войти", "primary");
  submit.id = "login";
  const error = el("p", "", "error");
  error.setAttribute("role", "alert");
  f.append(el("h1", "Вход по приглашению"), text("Введите личный код, полученный от координатора исследования."), field("Код приглашения", code), submit, error);
  f.onsubmit = async ev => {
    ev.preventDefault();
    submit.disabled = true;
    try {
      await request("/api/login", {code: code.value.trim()});
      code.value = "";
      await home();
    } catch (e) { error.textContent = e.message; }
    finally { submit.disabled = false; }
  };
  main.append(f);
  request("/api/health").then(result=>{
    if(result.technical&&main.contains(f))f.prepend(el("div","Учебный стенд · 8 с тишины. Используйте только тестовые коды.","fixture"));
  }).catch(()=>{});
}
async function home() {
  session = await request("/api/me");
  if (!session.user) { loginPage(); return; }
  account();
  if (session.user.role === "coordinator") await admin();
  else await tasks();
}
async function tasks() {
  if (!await leaveSafely()) return;
  const data = await request("/api/tasks");
  leaveView();
  document.title = "DialogLab · Назначения";
  const done = data.tasks.filter(t => t.status === "final").length;
  main.append(header("Мои разговоры", progress(done, data.tasks.length, "Оценено " + done + " из " + data.tasks.length)));
  main.append(text("Работайте самостоятельно. При раскрытии личных данных остановитесь и сообщите координатору только код и время. Закрыв черновик, вернитесь к нему в этом профиле или войдите с новым кодом."));
  const list = block("task-list");
  list.id = "tasks";
  for (const t of data.tasks) {
    const b = button("", () => openTask(t.id), "task");
    b.dataset.task = t.id;
    b.append(block("task-text", el("strong", "Эпизод " + t.group + " · контакт " + t.contact), el("span", t.id + " · " + clock(t.duration), "muted")), el("span", states[t.status], "status " + t.status));
    list.append(b);
  }
  if (!data.tasks.length) list.append(block("panel", text("У вас пока нет назначенных разговоров.")));
  main.append(list);
}

const blankItem = () => ({value: "", note: "", start: "", end: ""});
function blank() {
  return {role: "", skills: Object.fromEntries(skillKeys.map(k => [k, blankItem()])), outcome: blankItem(), deal_evidence: "unavailable"};
}
function incomplete(item, duration, k, role) {
  if (!item.value) return "выберите оценку";
  if (!item.note.trim()) return "добавьте обоснование";
  if (k !== "outcome" && role === "unclear" && item.value !== "ND") return "при неопределённой роли требуется ND";
  if (["NA", "ND"].includes(item.value) && !item.start && !item.end) return "";
  const a = Number(item.start), b = Number(item.end);
  if (item.start.trim() === "" || item.end.trim() === "" || !(Number.isFinite(a) && Number.isFinite(b) && a >= 0 && b > a && b <= duration)) {
    return "задайте начало и конец в пределах записи";
  }
  return "";
}
function missing(e) {
  const issues = [];
  if (!e.record.role) issues.push(["role", "укажите голос продавца"]);
  for (const [k, item] of [...Object.entries(e.record.skills), ["outcome", e.record.outcome]]) {
    const reason = incomplete(item, e.duration, k, e.record.role);
    if (reason) issues.push([k, reason]);
  }
  return issues;
}
function refresh(e) {
  const issues = new Map(missing(e));
  const done = 10 - issues.size;
  for(const k of sections){
    const value=(k==="outcome"?e.record.outcome:e.record.skills[k]).value;
    $("value-"+k).textContent=(value || "·")+(issues.has(k)?"":" ✓");
    $("nav-"+k).classList.toggle("complete",!issues.has(k));
    $("nav-"+k).title=issues.get(k)||"Заполнено";
  }
  $("filled").textContent = "Заполнено " + done + " из 10 полей";
  $("field-progress").value = done;
}
function changed(e) {
  e.dirty = true;
  e.generation++;
  refresh(e);
  $("save-state").textContent = "Есть изменения";
  clearTimeout(e.timer);
  e.timer = setTimeout(() => saveDraft(e).catch(err => message(err.message, true)), 1500);
}
async function saveDraft(e) {
  clearTimeout(e.timer);
  while (e.saving) await e.saving;
  if (!e.dirty || e.status === "final" || e !== editor) return;
  const generation = e.generation;
  $("save-state").textContent = "Сохранение…";
  e.saving = request(e.url + "/draft", {record: e.record, revision: e.revision, workspace:capture(e)}).then(result => {
    e.revision = result.revision;
    e.status = result.status;
    e.dirty = generation !== e.generation;
    if (editor === e) $("save-state").textContent = e.dirty ? "Есть изменения" : "Черновик сохранён · версия " + e.revision;
  }).catch(err => {
    if (editor === e) $("save-state").textContent = "Черновик не сохранён. Оставьте вкладку открытой.";
    throw err;
  }).finally(() => { e.saving = null; });
  await e.saving;
  if (e.dirty) await saveDraft(e);
}
function timeFields(key, it, duration, onChange, audio) {
  const box = block("times");
  for (const [name, title] of [["start", "Начало, с"], ["end", "Конец, с"]]) {
    const i = input(key + "-" + name, "number");
    i.min = "0";
    i.max = String(duration);
    i.step = "any";
    i.value = it[name];
    i.oninput = () => { it[name] = i.value; onChange(); };
    const f = block("time-field", field(title, i));
    if (audio) {
      f.append(button("Из плеера", () => {
        i.value = String(Math.min(duration, Math.round(audio.currentTime * 1000) / 1000));
        i.oninput();
      }, "", key + "-" + name + "-now"));
      f.lastChild.setAttribute("aria-label", title + " из плеера для " + key);
    }
    box.append(f);
  }
  return box;
}
function evidenceCard(e, key, title, opts, audio) {
  const isOutcome = key === "outcome";
  const item = isOutcome ? e.record.outcome : e.record.skills[key];
  const fs = el("fieldset", null, "observation panel");
  fs.id = "item-" + key;
  fs.disabled = e.status === "final";
  fs.setAttribute("aria-labelledby", "heading-" + key);
  const h = el("h3", title);
  h.id = "heading-" + key;
  h.tabIndex=-1;
  const content = block("flow", block("score-head", el("strong", isOutcome ? "Итог" : key), h));
  if (isOutcome) {
    const s = select(opts.map(([v, n]) => [v, v + " · " + n]), item.value, "outcome-select");
    const definition = text(opts.find(([v]) => v === item.value)?.[2] || "");
    s.onchange = () => {
      item.value = s.value;
      definition.textContent = opts.find(([v]) => v === s.value)?.[2] || "";
      changed(e);
    };
    content.append(field("Наблюдаемый исход", s), definition);
  } else {
    const choices = block("choices");
    choices.setAttribute("role", "radiogroup");
    choices.setAttribute("aria-labelledby", h.id);
    for (const value of ratings) {
      const radio = input(key + "-" + value, "radio");
      radio.name = key;
      radio.value = value;
      radio.checked = value === item.value;
      radio.onchange = () => { if (radio.checked) { item.value = value; changed(e); } };
      const label = el("label", null, "choice");
      label.append(radio, el("span", value));
      choices.append(label);
    }
    const detail = el("details");
    const list = el("ol");
    list.start = 0;
    for (const v of opts) list.append(el("li", v));
    detail.append(el("summary", "Якоря шкалы 0–3 и пример"), list, text(illustrations[skillKeys.indexOf(key)]));
    content.append(choices, detail);
  }
  const note = el("textarea");
  note.id = key + "-note";
  note.value = item.note;
  note.maxLength = 1000;
  note.oninput = () => { item.note = note.value; changed(e); };
  const times = timeFields(key,item,e.duration,()=>changed(e),audio);
  content.append(times);
  if(!e.readonly)content.append(block("inline",button("Вставить мой интервал",()=>pasteMark(e,key,item),"insert-mark",key+"-insert")));
  note.placeholder="Кратко опишите слышимое действие или причину пропуска. Без имён.";
  note.spellcheck=false;note.autocomplete="off";
  content.append(field("Наблюдение или причина пропуска", note));
  if(!e.readonly)content.append(block("actions",button("К незаполненному полю →",()=>nextSection(e),"next-item")));
  fs.append(content);
  return fs;
}
async function finalize(e) {
  const issues = missing(e);
  if (issues.length) {
    const [key, why] = issues[0];
    if(key!=="role")changeSection(e,key,false);
    const dest = $(key === "role" ? "role" : "item-" + key);
    dest.scrollIntoView({block: "center"});
    (dest.querySelector("select,input,textarea") || dest).focus({preventScroll: true});
    throw Error((key === "outcome" ? "Исход" : key === "role" ? "Роль" : key) + " — " + why + ".");
  }
  e.audio.pause();
  const question=e.technical?"Зафиксировать тестовый ввод на технической тишине?":
    "Вы прослушали весь контакт и проверили свои ответы? Первичный бланк после отправки останется неизменным.";
  if (!window.confirm(question)) return;
  e.clock.transition("pause");
  capture(e);e.committing=true;
  main.inert = true;
  try {
    await saveDraft(e);
    const result = await request(e.url + "/final", {record: e.record, revision: e.revision, workspace:e.work});
    e.status = result.status;
    e.dirty = false;
    await tasks();
    message("Итоговый бланк принят.");
  } finally {
    main.inert = false;
    e.committing = false;
    if(e===editor && e.status!=="final")e.clock.transition("retry");
  }
}
async function openTask(id) {
  const url = "/api/tasks/" + encodeURIComponent(id);
  const data = await request(url);
  const c = data.package.calls[0];
  leaveView();
  const e = {url, id, duration: c.duration, record: data.record || blank(), revision: data.revision, status: data.status, dirty: false, generation: 0};
  editor = e;
  const back = button("← Назначения", tasks, "", "back");
  main.append(header("Оценка разговора", back));
  document.title = "DialogLab · Оценка разговора";
  const audio = el("audio");
  audio.id = "audio";
  audio.controls = true;
  audio.preload = "metadata";
  e.technical=data.package.source==="fixture";
  if(e.technical)main.append(el("div","Технический стенд · восемь секунд тишины. Проверяется интерфейс. Не вводите личные данные.","fixture"));
  initTools(e,audio,data);
  audio.controlsList="nodownload";
  audio.src = "/audio/" + encodeURIComponent(id);
  audio.onerror = () => message("Не удалось воспроизвести запись. Проверьте доступ и подключение.", true);
  const p = progress(0, 10, "");
  p.firstChild.id = "filled";
  p.lastChild.id = "field-progress";
  const meta=text("Эпизод "+c.group+" · "+clock(c.duration)+" · рубрика "+data.package.rubric_version);
  const controls=block("flow",audio);
  controls.id="audio-tools";
  if(!e.readonly)controls.append(markers(e));
  const aside = block("panel player flow", el("h2", "Контакт " + c.contact), meta);
  if(!e.readonly)aside.append(timerPanel(e));
  aside.append(controls,p);
  const form = block("flow form-body");
  e.formBody=form;
  if(!e.readonly){
    form.addEventListener("focusin",()=>e.clock.input(true));
    form.addEventListener("focusout",()=>e.clock.input(false));
    form.addEventListener("input",()=>{e.clock.exposed=true;});
  }
  const role = select(data.package.roles.map(([k,label])=>[k,({first:"Первый голос",other:"Другой голос",unclear:"Не различаю"})[k]||label]),e.record.role,"role");
  const selectedRole = text("");
  selectedRole.id = "role-description";
  const describeRole = () => {
    selectedRole.textContent=data.package.roles.find(([name])=>name===role.value)?.[1]||"Голоса отсчитываются от начала переговоров.";
  };
  describeRole();
  role.disabled = e.status === "final";
  role.onchange = () => { e.record.role = role.value; describeRole(); changed(e); };
  const roleBox=block("panel role-box flow",field("Кто продаёт обсуждаемое предложение?", role), selectedRole,
    text("Слушайте контакт целиком при 1×. Определите роль по предложению. При неразличимой роли требуется ND для всех K. Смену голоса поясните с интервалом."));
  const guide=el("details",null,"rubric-help");
  guide.append(el("summary","Как обосновать оценку"),text("Для каждого решения нужна своя причина. Для 0–3 и O1–O6 укажите слышимый интервал. Для 0 по упущенной возможности покажите, когда она возникла и что последовало. Не восстанавливайте пропуски по догадке. Оценивайте последнюю различимую позицию по основному предложению. Продажа отдельно не подтверждена."));
  const grid=matrix(e);
  grid.append(text("NA · не было возможности. ND · недостаточно данных. Обоснуйте каждый ответ без персональных данных."),guide);
  form.append(roleBox,grid);
  for (const [k, title, ...anchors] of data.package.skills) form.append(evidenceCard(e, k, title, anchors, audio));
  form.append(evidenceCard(e, "outcome", "Позиция сторон по предложению", data.package.outcomes, audio));
  const status = text(e.status === "final" ? "Бланк зафиксирован." : e.status === "draft" ? "Черновик сохранён · версия " + e.revision : "Новый бланк");
  status.id = "save-state";
  status.setAttribute("role","status");
  if (e.status !== "final") form.append(block("actions", button("Сохранить черновик", async () => {
    if (e.status === "assigned" && !e.dirty) changed(e);
    await saveDraft(e);
    message("Черновик сохранён.");
  }, "", "save-draft"), button("Отправить оценку", () => finalize(e), "primary", "submit-final")));
  aside.append(status);
  main.append(block("work", aside, form));
  if(!e.readonly){reloadMarks(e);e.clock.update();}
  const mini=block("quick-links",
    button("Плеер",()=>aside.scrollIntoView({block:"start"}),"","jump-audio"),
    button("Шкалы",()=>grid.scrollIntoView({block:"start"}),"","jump-grid"),
    button("К полю",()=>changeSection(e,e.work.section),"","jump-item"));
  mini.setAttribute("aria-label","Быстрые переходы");
  main.append(mini);
  changeSection(e,e.work.section,false);
  refresh(e);
}

async function admin(invite = null) {
  if (!await leaveSafely()) return;
  const data = await request("/api/admin");
  leaveView();
  document.title = "DialogLab · Координация";
  const timing=el("a","Только время","action");
  timing.id="timing-export"; timing.href="/api/admin/timing";
  const download = el("a", "Экспорт ответов", "action");
  download.href = "/api/admin/export";
  main.append(header("Координация", block("actions",timing,download)));
  if (invite) {
    const code = el("code", invite, "invite");
    code.id = "new-invite";
    main.append(block("panel flow", el("h2", "Одноразовый код приглашения"), text("Передайте код лично соответствующему эксперту по согласованному закрытому каналу. После ухода с этой страницы код исчезнет."), code));
  }
  const people = block("panel flow", el("h2", "Эксперты"));
  const expert = input("expert-code");
  expert.maxLength = 32;
  expert.placeholder = "Например, E01";
  const create = button("Создать приглашение", async () => {
    const code = expert.value.trim();
    if (!/^[A-Za-z0-9_-]{1,32}$/.test(code)) throw Error("Укажите псевдоним из 1–32 латинских букв, цифр, дефисов или подчёркиваний.");
    const r = await request("/api/admin/experts", {expert: code});
    await admin(r.invite);
  }, "primary", "new-expert");
  people.append(field("Код нового эксперта", expert), block("actions", create));
  for (const p of data.experts) {
    const item = block("person", el("strong", p.code));
    if (p.active) {
      item.append(block("actions", button("Новый код", async () => {
        if (!confirm("Заменить приглашение " + p.code + " и закрыть его действующие сессии?")) return;
        const r = await request("/api/admin/invite", {expert: p.code});
        await admin(r.invite);
      }), button("Отозвать доступ", async () => {
        if (!confirm("Отозвать доступ эксперта " + p.code + "?")) return;
        await request("/api/admin/revoke", {expert: p.code});
        await admin();
      }, "danger")));
    } else item.append(text("Доступ отозван"));
    people.append(item);
  }
  const calls = block("panel flow", el("h2", "Назначения и готовность"));
  if (!data.calls.length) calls.append(text("Пока нет записей с допуском для этой площадки."));
  for (const c of data.calls) {
    const item = block("allocation", el("h3", c.call_id), text("Группа " + c.group + " · контакт " + c.contact + " · " + clock(c.duration)));
    const assignments = c.assignments;
    const complete = assignments.filter(a => a.status === "final").length;
    item.append(progress(complete, assignments.length, "Получено " + complete + " из " + assignments.length));
    for (const a of assignments) {
      const row = block("inline", el("span", a.expert), el("span", states[a.status] || a.status, "status " + a.status));
      if (!c.finalized && !c.locked && a.status !== "final") row.append(button("Снять назначение", async () => {
        if (!confirm("Снять назначение для " + a.expert + "?")) return;
        await request("/api/admin/unassign", {expert: a.expert, id: c.id});
        await admin();
      }));
      item.append(row);
    }
    const available = c.eligible.filter(code => data.experts.some(p => p.code === code && p.active) && !assignments.some(a => a.expert === code));
    if (!c.finalized && !c.locked && available.length) {
      const pick = select(available.map(code => [code, code]), "", "assign-" + c.id, "Выберите эксперта");
      const assign = button("Назначить", async () => {
        if (!pick.value) throw Error("Выберите получателя.");
        await request("/api/admin/assign", {expert: pick.value, id: c.id});
        await admin();
      });
      assign.dataset.assign = c.id;
      item.append(field("Допущенные получатели", pick), block("inline", assign));
    }
    if (c.finalized || (complete >= 2 && complete === assignments.length)) {
      const open = button(c.finalized ? "Посмотреть решение" : "Сравнить оценки", () => adminCase(c));
      open.dataset.compare = c.id;
      item.append(block("actions", open));
    } else if (complete < 2) item.append(text("Для сравнения нужны минимум два независимых бланка."));
    else item.append(text("Ожидаются остальные назначенные бланки."));
    calls.append(item);
  }
  main.append(block("admin-grid", people, calls));
}
function recordItem(row, key) {
  return key === "outcome" ? row.outcome : row.skills[key];
}
async function adminCase(c) {
  const url = "/api/admin/cases/" + encodeURIComponent(c.id);
  const data = await request(url);
  leaveView();
  document.title = "DialogLab · Сравнение оценок";
  main.append(header("Сравнение оценок", button("← Координация", () => admin(), "", "back")));
  main.append(text(c.call_id + " · группа " + c.group + " · контакт " + c.contact));
  if (!data.ready) {
    main.append(block("panel", text("Индивидуальные бланки откроются после завершения независимой оценки.")));
    return;
  }
  const choices = {role: data.roles, outcome: data.outcomes.map(([v, n]) => [v, v + " · " + n])};
  const titles = {role: "Голос продавца", outcome: "Наблюдаемый исход"};
  for (const [k, title] of data.skills) {
    choices[k] = ratings.map(v => [v, v]);
    titles[k] = k + " · " + title;
  }
  const diff = Object.entries(data.values).filter(([, values]) => values.length > 1).map(([k]) => k === "role" ? "роль" : k === "outcome" ? "исход" : k);
  main.append(block("panel", el("strong", diff.length ? "Расхождения по полям: " + diff.join(", ") : "Первичные категории совпали по всем полям.")));
  const fields = block("panel flow");
  const values = {}, intervals = {};
  const decision = data.decision;
  for (const key of ["role", ...skillKeys, "outcome"]) {
    const section = block("decision-field", el("h3", titles[key]));
    const options = choices[key];
    const labelOf = value => options.find(([v]) => v === value)?.[1] || value;
    for (const {expert, record} of data.entries) {
      const observation = key === "role" ? {value: record.role} : recordItem(record, key);
      let line = expert + " · " + labelOf(observation.value);
      if (observation.start !== undefined && observation.start !== "") line += " · " + observation.start + "–" + observation.end + " с";
      section.append(el("strong", line));
      if (observation.note) section.append(text(observation.note));
    }
    const ds = data.values[key];
    values[key] = decision?.values[key] || (ds.length === 1 ? ds[0] : "");
    const s = select([...options, ["unresolved", "Оставить нерешённым"]], values[key], "decision-" + key);
    s.disabled = Boolean(decision);
    section.append(field("Итоговая категория", s));
    const interval = {start: "", end: ""};
    intervals[key] = interval;
    const times = timeFields("decision-" + key, interval, c.duration, () => { unsavedDecision = true; });
    const newEvidence = block("flow", text("Для новой категории укажите интервал наблюдения в допущенной копии."), times);
    function updateInterval() {
      const required = !decision && key !== "role" && !["", "NA", "ND", "unresolved", ...ds].includes(values[key]);
      newEvidence.classList.toggle("hide", !required);
    }
    s.onchange = () => { values[key] = s.value; unsavedDecision = true; updateInterval(); };
    updateInterval();
    section.append(newEvidence);
    fields.append(section);
  }
  main.append(fields);
  if (decision) {
    main.append(block("panel flow", el("h2", "Зафиксированное решение"), text((decision.method === "arbitration" ? "Арбитраж" : "Согласование") + " · " + decision.actor + " · " + new Date(decision.at).toLocaleString("ru-RU")), el("p", decision.rationale)));
    return;
  }
  const method = select([["consensus", "Согласование"], ["arbitration", "Арбитраж"]], "", "decision-method", "Выберите процедуру");
  const note = el("textarea");
  note.id = "decision-note";
  note.maxLength = 3000;
  method.onchange = note.oninput = () => { unsavedDecision = true; };
  const submit = button("Зафиксировать итоговую метку", async () => {
    if (!method.value || !note.value.trim() || Object.values(values).includes("")) throw Error("Заполните все итоговые категории, процедуру и основание.");
    const evidence = {};
    for (const [k, bounds] of Object.entries(intervals)) {
      if (k === "role" || ["ND", "NA", "unresolved", ...data.values[k]].includes(values[k])) continue;
      if (!bounds.start.trim() || !bounds.end.trim() || !(+bounds.start >= 0 && +bounds.end > +bounds.start && +bounds.end <= c.duration)) throw Error("Проверьте интервал для " + k + ".");
      evidence[k] = bounds;
    }
    if (!confirm("Зафиксировать отдельное итоговое решение?")) return;
    await request(url + "/decision", {method: method.value, values, rationale: {note: note.value.trim(), evidence}});
    unsavedDecision = false;
    await admin();
    message("Итоговая метка зафиксирована отдельно от первичных ответов.");
  }, "primary", "decision-submit");
  main.append(block("panel flow", el("h2", "Итоговое решение"), field("Процедура", method), field("Основание и результат обсуждения", note), block("actions", submit)));
}
window.addEventListener("beforeunload", ev => {
  if (editor?.dirty || editor?.saving || unsavedDecision) {
    ev.preventDefault();
    ev.returnValue = "";
  }
});
home().catch(err => {
  if (err.status === 401) loginPage();
  else {
    main.replaceChildren(block("panel flow", el("h1", "Не удалось открыть портал"), text(err.message), button("Повторить", () => location.reload())));
  }
});
