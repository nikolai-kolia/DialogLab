"use strict";
const $ = (id) => document.getElementById(id);
const input = JSON.parse($("inputs").textContent);
$("inputs").remove();
const calls = input.calls,
  sound = $("sound");
const labels = {
  priority: "Спорные",
  sample: "Контроль",
  other: "Остальные",
  all: "Все",
};
const roles = {
  client: "Клиент",
  seller: "Продавец",
  other: "Другой голос",
  unknown: "Не определено",
};
const flags = {
  unclear: "Неясно",
  overlap: "Наложение",
  edit: "Монтаж",
  pii: "Личные данные",
};
const storage = "DialogLab-Listening:" + input.lock;
const pairs = calls.flatMap((c, i) =>
  c.queue.map((q) => ({ ...q, i, id: i + "/" + q.number })),
);
const sec = (v) => (v / 1000).toFixed(2);
const clock = (v) =>
  Math.floor(v / 60000) +
  ":" +
  String(Math.floor(v / 1000) % 60).padStart(2, "0");
const initial = {
  format: "DialogLab-Astra-review-1",
  lock: input.lock,
  version: input.version,
  notes: {},
  records: calls.map((c) => ({
    id: c.qc.call_id,
    parts: c.qc.parts.map((p, j) =>
      p.turns.map((t, r) => ({ ...t, speaker: c.signs[j][r].speaker })),
    ),
  })),
};
function valid(record) {
  if (
    !record ||
    record.format !== initial.format ||
    record.lock !== initial.lock ||
    !Array.isArray(record.records) ||
    record.records?.length !== calls.length ||
    !record.notes ||
    typeof record.notes !== "object" ||
    Array.isArray(record.notes) ||
    !Object.entries(record.notes).every(
      ([k, v]) =>
        pairs.some((q) => q.id === k) && ["done", "later"].includes(v),
    )
  )
    return false;
  return record.records.every(
    (v, i) =>
      v.id === initial.records[i].id &&
      v.parts.length === initial.records[i].parts.length &&
      v.parts.every(
        (part, j) =>
          part.length === initial.records[i].parts[j].length &&
          part.every(
            (t) =>
              Object.keys(t).length === 6 &&
              Number.isInteger(t.start) &&
              Number.isInteger(t.end) &&
              calls[i].bounds[j][0] <= t.start &&
              t.start < t.end &&
              t.end <= calls[i].bounds[j][1] &&
              typeof t.text === "string" &&
              t.text.length <= 10000 &&
              Object.hasOwn(roles, t.role) &&
              ["A", "B", "C", "D", "E", "F", "U"].includes(t.speaker) &&
              Array.isArray(t.flags) &&
              new Set(t.flags).size === t.flags.length &&
              t.flags.every((f) => Object.hasOwn(flags, f)),
          ),
      ),
  );
}
let work = structuredClone(initial),
  filter = "priority",
  selected = null,
  items = [],
  loaded = -1,
  editing = false,
  stop = null;
function status(msg, bad = false) {
  $("state").textContent = msg;
  $("state").classList.toggle("problem", bad);
}
try {
  const saved = JSON.parse(localStorage.getItem(storage));
  if (saved && valid(saved)) {
    work = saved;
    status("Загружен местный черновик");
  }
} catch {
  status("Для сохранения скачайте копию", true);
}
function keep() {
  try {
    localStorage.setItem(storage, JSON.stringify(work));
    status("Черновик сохранён в браузере");
  } catch {
    status("Хранилище недоступно. Скачайте копию.", true);
  }
}
function element(tag, text, cls) {
  const n = document.createElement(tag);
  if (text !== undefined) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
function button(title, fn) {
  const n = element("button", title);
  n.onclick = fn;
  return n;
}
function highlight(node, s, marks) {
  let last = 0;
  for (const [a, b] of marks) {
    node.append(
      document.createTextNode(s.slice(last, a)),
      element("mark", s.slice(a, b)),
    );
    last = b;
  }
  node.append(document.createTextNode(s.slice(last)));
}
function optionSelect(data, value, fn, description) {
  const n = element("select");
  n.setAttribute("aria-label", description);
  Object.entries(data).forEach(([k, title]) => n.add(new Option(title, k)));
  n.value = value;
  n.onchange = () => {
    fn(n.value);
    keep();
  };
  return n;
}
function download(name, obj) {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(obj, null, 2)], { type: "application/json" }),
  );
  const a = element("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}
$("backup").onclick = () => download("review.json", work);
$("import").onclick = () => $("upload").click();
$("upload").onchange = async (e) => {
  try {
    const f = e.target.files[0];
    if (!f) return;
    if (f.size > 8000000) throw Error();
    const data = JSON.parse(await f.text());
    if (!valid(data)) throw Error();
    if (!confirm("Заменить местный черновик выбранной копией?")) return;
    work = data;
    keep();
    refreshList();
    show();
  } catch {
    status("Нужна резервная копия этой версии пилота", true);
  } finally {
    e.target.value = "";
  }
};
$("qc").onclick = () => {
  const i = selected.i;
  const draft = structuredClone(calls[i].qc);
  draft.parts.forEach((part, j) => {
    part.turns = work.records[i].parts[j].map(({ speaker, ...t }) => t);
  });
  draft.base_revision = 1;
  draft.saved = new Date().toISOString();
  download(draft.call_id + "-astra-draft.json", draft);
};
function listen(a, b) {
  const [first, end] = calls[selected.i].bounds[selected.part];
  stop = Math.min(end, b) / 1000;
  sound.currentTime = Math.max(first, a) / 1000;
  sound
    .play()
    .catch(() =>
      status("Откройте копию в Chrome или Edge с поддержкой FLAC.", true),
    );
}
$("play").onclick = () => listen(selected.focus - 1100, selected.focus + 3300);
$("full").onclick = () => listen(selected.start, selected.end);
$("slower").onclick = () => {
  sound.playbackRate = sound.playbackRate === 1 ? 0.8 : 1;
  $("slower").setAttribute("aria-pressed", sound.playbackRate !== 1);
};
function sync() {
  const now = sound.currentTime * 1000;
  if (stop !== null && sound.currentTime >= stop) {
    sound.pause();
    stop = null;
  }
  for (const a of document.querySelectorAll("article")) {
    const t =
      work.records[selected.i].parts[selected.part][Number(a.dataset.idx)];
    a.classList.toggle("playing", t.start <= now && now < t.end);
  }
}
sound.ontimeupdate = sync;
// События timeupdate приходят редко. Ограничиваем прослушивание возле склейки.
let timer;
sound.onplaying = () => {
  clearInterval(timer);
  timer = setInterval(() => {
    if (stop !== null && sound.currentTime >= stop) sync();
  }, 15);
};
sound.onpause = () => {
  if (!sound.paused) return;
  clearInterval(timer);
  stop = null;
};
function editFields(card, t) {
  const row = element("div", undefined, "row");
  row.append(
    optionSelect(
      Object.fromEntries(
        ["A", "B", "C", "D", "E", "F", "U"].map((v) => [v, v]),
      ),
      t.speaker,
      (v) => (t.speaker = v),
      "Голос",
    ),
    optionSelect(roles, t.role, (v) => (t.role = v), "Роль"),
  );
  for (const key of ["start", "end"]) {
    const n = element("input");
    n.type = "number";
    n.step = "0.001";
    n.value = t[key] / 1000;
    n.setAttribute("aria-label", key === "start" ? "Начало, с" : "Конец, с");
    n.onchange = () => {
      const value = Math.round(Number(n.value) * 1000),
        old = t[key];
      t[key] = value;
      if (!n.value || !valid(work)) {
        t[key] = old;
        n.value = old / 1000;
        status("Изменение отменено. Проверьте границы и склейку.", true);
        return;
      }
      keep();
      card.querySelector("button").textContent =
        sec(t.start) + " – " + sec(t.end);
    };
    row.append(n);
  }
  const tx = element("textarea");
  tx.value = t.text;
  tx.maxLength = 10000;
  tx.setAttribute("aria-label", "Текст реплики");
  tx.oninput = () => {
    t.text = tx.value;
    keep();
  };
  const fields = element("div", undefined, "labels");
  for (const [name, title] of Object.entries(flags)) {
    const box = element("input");
    box.type = "checkbox";
    box.checked = t.flags.includes(name);
    box.onchange = () => {
      t.flags = box.checked
        ? [...t.flags, name]
        : t.flags.filter((f) => f !== name);
      keep();
    };
    const label = element("label");
    label.append(box, title);
    fields.append(label);
  }
  card.append(row, tx, fields);
}
function show() {
  const q = selected,
    c = calls[q.i],
    idx = items.indexOf(q);
  sound.pause();
  stop = null;
  if (loaded !== q.i) {
    sound.src = "data:audio/flac;base64," + c.audio;
    loaded = q.i;
    sound.playbackRate =
      $("slower").getAttribute("aria-pressed") === "true" ? 0.8 : 1;
  }
  sound.currentTime = q.focus / 1000;
  $("moment").textContent =
    c.qc.call_id + " · " + sec(q.start) + "–" + sec(q.end) + " с";
  $("meta").textContent =
    "Часть " + (q.part + 1) + " · " + (idx + 1) + " из " + items.length;
  $("diar").textContent =
    "Кластеры в окне · Auto " + q.auto + " / K=2 " + q.two;
  $("prev").disabled = idx <= 0;
  $("next").disabled = idx === items.length - 1;
  $("play").textContent = "Слушать ≈ " + sec(q.focus) + " с";
  $("tags").replaceChildren(
    element("span", labels[q.kind]),
    ...q.cues.map(([ms, label]) => {
      const b = button(label + " · " + sec(ms) + " с", () =>
        listen(ms - 1100, ms + 3300),
      );
      b.className = "warn";
      return b;
    }),
    ...q.hints.map((t) => element("span", t)),
  );
  $("previous").replaceChildren();
  highlight($("previous"), q.text || "Пустое окно ASR", q.diff);
  $("editMode").textContent = editing ? "К сравнению" : "Исправить";
  $("skip").textContent =
    work.notes[q.id] === "later" ? "Вернуть в очередь" : "Отложить";
  $("done").textContent =
    work.notes[q.id] === "done" ? "Снять отметку" : "Прослушано · далее";
  const cards = $("rows");
  cards.replaceChildren();
  for (const r of q.rows) {
    const t = work.records[q.i].parts[q.part][r],
      s = c.signs[q.part][r],
      original = initial.records[q.i].parts[q.part][r];
    const a = element("article");
    a.dataset.idx = r;
    const header = element("div", undefined, "row");
    const play = button(sec(t.start) + " – " + sec(t.end), () =>
      listen(t.start - 180, t.end + 180),
    );
    header.append(play);
    if (!editing)
      header.append(
        element("span", t.speaker + " · " + roles[t.role], "speaker"),
      );
    const indicators = t.flags.map((k) => flags[k]);
    if (s.noise) indicators.push("Фон / шум");
    header.append(element("small", indicators.join(" · ")));
    a.append(header);
    if (editing) editFields(a, t);
    else {
      const p = element("p");
      highlight(p, t.text, t.text === original.text ? s.diff : []);
      a.append(p);
      if (JSON.stringify(t) !== JSON.stringify(original)) {
        const detail = element("details");
        detail.append(
          element(
            "summary",
            "До правки · " + original.speaker + " · " + roles[original.role],
          ),
          element("p", original.text),
        );
        a.append(detail);
      }
    }
    cards.append(a);
  }
  for (const b of $("queue").children)
    b.classList.toggle("current", b.dataset.id === q.id);
  const current = $("queue").querySelector(".current");
  if (current) {
    const list = $("queue"),
      delta =
        current.getBoundingClientRect().top - list.getBoundingClientRect().top;
    if (delta < 0 || delta + current.offsetHeight > list.clientHeight)
      list.scrollTop += delta;
  }
  sync();
}
function move(step) {
  const idx = items.indexOf(selected) + step;
  if (items[idx]) {
    selected = items[idx];
    show();
    if ($("desk").getBoundingClientRect().top < 0) $("desk").scrollIntoView();
  }
}
$("prev").onclick = () => move(-1);
$("next").onclick = () => move(1);
$("editMode").onclick = () => {
  editing = !editing;
  show();
};
function note(value) {
  if (work.notes[selected.id] === value) {
    delete work.notes[selected.id];
    keep();
    refreshList();
    show();
    return;
  }
  work.notes[selected.id] = value;
  keep();
  refreshList();
  show();
  move(1);
}
$("skip").onclick = () => note("later");
$("done").onclick = () => note("done");
function refreshList() {
  const subset = pairs.filter(
    (q) => $("calls").value === "" || Number($("calls").value) === q.i,
  );
  if (!subset.some((q) => q.kind === filter)) filter = "all";
  items = subset.filter((q) => filter === "all" || q.kind === filter);
  if (!items.includes(selected))
    selected = items.find((q) => !work.notes[q.id]) || items[0];
  $("filter").replaceChildren();
  for (const k of ["priority", "sample", "all"]) {
    const n =
      k === "all" ? subset.length : subset.filter((q) => q.kind === k).length;
    const b = button(labels[k] + " " + n, () => {
      filter = k;
      refreshList();
      show();
    });
    b.disabled = !n;
    b.setAttribute("aria-pressed", filter === k);
    $("filter").append(b);
  }
  $("count").textContent =
    "Прослушано " +
    subset.filter((q) => work.notes[q.id] === "done").length +
    " из " +
    subset.length +
    " · отложено " +
    subset.filter((q) => work.notes[q.id] === "later").length;
  $("queue").replaceChildren(
    ...items.map((q) => {
      const b = button("", () => {
        selected = q;
        show();
        if (innerWidth <= 850) $("desk").scrollIntoView();
      });
      b.dataset.id = q.id;
      const tag =
        work.notes[q.id] === "done"
          ? "✓ "
          : work.notes[q.id] === "later"
            ? "↺ "
            : "";
      b.append(
        element(
          "span",
          tag + clock(q.focus) + " · " + (q.labels[0] || labels[q.kind]),
        ),
        element(
          "small",
          calls[q.i].qc.call_id + " · " + clock(q.start) + "–" + clock(q.end),
        ),
      );
      return b;
    }),
  );
}
$("calls").add(new Option("Все разговоры", ""));
calls.forEach((c, i) => $("calls").add(new Option(c.qc.call_id, i)));
$("calls").onchange = () => {
  refreshList();
  show();
};
refreshList();
show();
