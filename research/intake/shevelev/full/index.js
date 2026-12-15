"use strict";
const $ = (i) => document.getElementById(i),
  data = JSON.parse($("data").textContent);
$("data").remove();
const roles = {
    client: "Клиент",
    seller: "Продавец",
    unknown: "Не определено",
    other: "Другой голос",
  },
  flags = {
    unclear: "Неясно",
    overlap: "Наложение",
    edit: "Обрыв / монтаж",
    pii: "Личные данные",
    music: "Музыка",
    masked: "Маска",
    noise: "Фон",
  };
const tags = {
  ...flags,
  extra: "Доп. голос",
  short: "Короткие ответы",
  role: "Возможная смена роли",
  words: "Варианты слов",
  missing: "Возможный пропуск",
  priority: "Спорное в пилоте",
  asr: "Отличие от ASR",
  negative: "Отрицание",
  number: "Числа / время",
  commitment: "Договорённость",
  splice: "Склейка",
  empty_asr: "Пустой ASR",
  gap: "Проверить пропуск",
  quiet: "Тихая речь",
};
const fmt = (t) => (t / 1000).toFixed(2),
  time = (t) =>
    Math.floor(t / 60000) +
    ":" +
    String(Math.floor(t / 1000) % 60).padStart(2, "0"),
  range = (t) => fmt(t.start) + " – " + fmt(t.end);
const sound = $("sound"),
  key = "DL-full-" + data.lock,
  media = new Map(),
  historyEdits = [];
const node = (tag, text, cls) => {
  let n = document.createElement(tag);
  if (text !== undefined) n.textContent = text;
  if (cls) n.className = cls;
  return n;
};
function button(s, fn) {
  let n = node("button", s);
  n.onclick = fn;
  return n;
}
function status(s, bad = false) {
  $("status").textContent = s;
  $("status").classList.toggle("bad", bad);
}
const sha = async (buf) =>
  [...new Uint8Array(await crypto.subtle.digest("SHA-256", buf))]
    .map((x) => x.toString(16).padStart(2, "0"))
    .join("");
const all = [],
  important = [],
  samples = [];
$("calls").add(new Option("Все источники", ""));
for (const r of data.records) {
  $("calls").add(
    new Option(
      r.batch +
        " · " +
        r.id +
        (r.kind === "context"
          ? " · контекст"
          : r.kind === "calibration"
            ? " · калибровка"
            : ""),
      r.code,
    ),
  );
  const group = (refs, rank) => {
    const a = r.windows[refs[0]],
      b = r.windows[refs.at(-1)];
    return {
      r,
      w: a,
      refs,
      rank,
      start: a.start,
      end: b.end,
      listen: [a.listen[0], b.listen[1]],
      rows: [...new Set(refs.flatMap((j) => r.windows[j].rows))],
    };
  };
  for (const w of r.windows) {
    const t = group([w.n], w.rank);
    all.push(t);
    if (w.sample) samples.push(t);
  }
  for (const q of r.questions) important.push(group(q.refs, q.rank));
}
important.sort((a, b) => b.rank - a.rank);
const lists = [important, samples, all],
  names = ["Нужно решение", "Проверить выборочно", "Все записи"];
let work = { lock: data.lock, edits: {}, marks: {} },
  current = null,
  shown = [],
  tabIndex = important.length ? 0 : 2,
  edit = false,
  stop = null,
  continuous = false,
  ch = 0;
function valid(x) {
  if (
    x?.lock !== data.lock ||
    ![x.edits, x.marks].every(
      (y) => y && typeof y === "object" && !Array.isArray(y),
    ) ||
    Object.keys(x).sort().join() !== "edits,lock,marks"
  )
    return false;
  for (const [k, m] of Object.entries(x.marks))
    if (
      !all.some((a) => a.w.key === k) ||
      !["keep", "unsure", "edit"].includes(m)
    )
      return false;
  return Object.entries(x.edits).every(([k, t]) => {
    const [id, n] = k.split("/"),
      r = data.records.find((s) => s.code === id),
      u = r?.turns[n];
    if (
      !u ||
      id + "/" + u.n !== k ||
      Object.keys(t).sort().join() !== "end,flags,role,speaker,start,text"
    )
      return false;
    const [a, b] = r.bounds[u.part - 1];
    return (
      Number.isInteger(t.start) &&
      Number.isInteger(t.end) &&
      a <= t.start &&
      t.start < t.end &&
      t.end <= b &&
      typeof t.text === "string" &&
      t.text.length <= 10000 &&
      Object.hasOwn(roles, t.role) &&
      /^[A-Z]$/.test(t.speaker) &&
      Array.isArray(t.flags) &&
      new Set(t.flags).size === t.flags.length &&
      t.flags.every((f) => Object.hasOwn(flags, f))
    );
  });
}
try {
  const x = JSON.parse(localStorage.getItem(key));
  if (valid(x)) {
    work = x;
    status("Открыт местный черновик");
  }
} catch {
  status("Скачайте копию перед выходом", true);
}
function keep() {
  try {
    localStorage.setItem(key, JSON.stringify(work));
    status("Черновик сохранён в браузере");
  } catch {
    status("Скачайте копию перед выходом", true);
  }
  $("undo").disabled = !historyEdits.length;
}
$("save").onclick = async () => {
  try {
    const payload = JSON.stringify(work),
      checksum = await sha(new TextEncoder().encode(payload));
    const link = node("a");
    link.href = URL.createObjectURL(
      new Blob(
        [JSON.stringify({ format: "DialogLab-owner-1", checksum, payload })],
        { type: "application/json" },
      ),
    );
    link.download = "review.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 3000);
  } catch {
    status("Для экспорта откройте файл локально в Edge или Chrome.", true);
  }
};
$("load").onclick = () => $("file").click();
$("file").onchange = async (e) => {
  try {
    const f = e.target.files[0];
    if (!f || f.size > 16000000) throw Error();
    const v = JSON.parse(await f.text()),
      x = JSON.parse(v.payload);
    if (
      Object.keys(v).sort().join() !== "checksum,format,payload" ||
      v.format !== "DialogLab-owner-1" ||
      v.checksum !== (await sha(new TextEncoder().encode(v.payload))) ||
      !valid(x)
    )
      throw Error();
    if (!confirm("Открыть копию вместо текущего черновика?")) return;
    remember();
    work = x;
    keep();
    refresh();
    show();
  } catch {
    status("Копия повреждена или от другой версии", true);
  } finally {
    e.target.value = "";
  }
};
$("ib").onclick = () => $("wav").click();
$("wav").onchange = async (e) => {
  $("ib").disabled = true;
  try {
    for (const f of e.target.files) {
      const hash = await sha(await f.arrayBuffer());
      if (data.records.some((r) => !r.media && r.sha.includes(hash)))
        media.set(hash, URL.createObjectURL(f));
    }
    status("Дорожек IB подключено " + media.size);
    if (!current.r.media) show();
  } finally {
    $("ib").disabled = false;
    e.target.value = "";
  }
};
function remember() {
  historyEdits.push([
    structuredClone(work),
    current,
    tabIndex,
    $("calls").value,
  ]);
  if (historyEdits.length > 60) historyEdits.shift();
}
$("undo").onclick = () => {
  if (!historyEdits.length) return;
  [work, current, tabIndex, $("calls").value] = historyEdits.pop();
  keep();
  refresh();
  show();
};
function mark(t) {
  return work.marks[t.w.key];
}
function decide(value) {
  remember();
  for (const n of current.refs) work.marks[current.r.windows[n].key] = value;
  keep();
  refresh();
  move(1);
}
$("keep").onclick = () => decide("keep");
$("unsure").onclick = () => decide("unsure");
function move(n) {
  current = shown[shown.indexOf(current) + n] || current;
  show();
  if ($("desk").getBoundingClientRect().top < 0) $("desk").scrollIntoView();
}
$("prev").onclick = () => move(-1);
$("next").onclick = () => move(1);
function useMedia(r) {
  const src = r.media?.path || media.get(r.sha[ch]);
  $("channel").hidden = !!r.media;
  $("channel").textContent = "Канал " + (ch ? "B" : "A");
  if (!src) {
    sound.removeAttribute("src");
    sound.load();
    $("mediaStatus").textContent =
      "Подключите исходные WAV InfoBay кнопкой «Дорожки IB».";
    return;
  }
  $("mediaStatus").textContent = "";
  if (sound.getAttribute("src") !== src) sound.src = src;
  sound.defaultPlaybackRate = sound.playbackRate =
    $("slow").getAttribute("aria-pressed") === "true" ? 0.8 : 1;
}
$("channel").onclick = () => {
  ch = 1 - ch;
  show();
};
sound.onerror = () => {
  $("mediaStatus").textContent =
    "Не найден звук. Откройте полную распакованную копию или подключите WAV.";
};
function play(a, b) {
  if (!sound.hasAttribute("src")) return;
  continuous = b === null;
  stop = b === null ? null : b / 1000;
  sound.currentTime = a / 1000;
  sound.play().catch((e) => {
    if (e.name !== "AbortError") status("Проверьте доступность звука.", true);
  });
}
$("play").onclick = () => play(...current.listen);
$("slow").onclick = () => {
  sound.defaultPlaybackRate = sound.playbackRate =
    sound.playbackRate === 1 ? 0.8 : 1;
  $("slow").setAttribute("aria-pressed", sound.playbackRate !== 1);
};
$("flow").onclick = () => {
  if (continuous && !sound.paused) {
    sound.pause();
    return;
  }
  play(current.start, null);
};
let timer;
function sync() {
  const pos = sound.currentTime * 1000;
  if (stop !== null && sound.currentTime >= stop) {
    sound.pause();
    stop = null;
  }
  if (
    continuous &&
    current &&
    !sound.paused &&
    (pos >= current.end || pos < current.start)
  ) {
    const next = all.find(
      (t) => t.r === current.r && t.start <= pos && pos < t.end,
    );
    if (next) {
      tabIndex = 2;
      current = next;
      refresh();
      show(true);
    }
  }
  for (const a of document.querySelectorAll("article")) {
    const t = turn(Number(a.dataset.n));
    a.classList.toggle("playing", pos >= t.start && pos < t.end);
  }
}
sound.ontimeupdate = sync;
sound.onplaying = () => {
  clearInterval(timer);
  timer = setInterval(() => {
    if (stop !== null && sound.currentTime >= stop) sync();
  }, 20);
};
sound.onpause = () => {
  if (sound.paused) {
    clearInterval(timer);
    continuous = false;
    stop = null;
  }
};
function turn(j) {
  return work.edits[current.r.code + "/" + j] || current.r.turns[j];
}
function fields(a, j) {
  const t = turn(j),
    row = node("div", undefined, "row");
  function select(dict, value, label) {
    const n = node("select");
    n.setAttribute("aria-label", label);
    for (const [k, v] of Object.entries(dict)) n.add(new Option(v, k));
    n.value = value;
    row.append(n);
    return n;
  }
  const speaker = select(
    Object.fromEntries(Array.from("ABCDEFGHIJKLMNOPQRSTUVWXYZ", (v) => [v, v])),
    t.speaker,
    "Голос",
  );
  const role = select(roles, t.role, "Роль");
  const [start, end] = ["start", "end"].map((k) => {
    const n = node("input");
    n.type = "number";
    n.step = "0.001";
    n.value = t[k] / 1000;
    n.setAttribute("aria-label", k === "start" ? "Начало, с" : "Конец, с");
    row.append(n);
    return n;
  });
  const tx = node("textarea");
  tx.maxLength = 10000;
  tx.value = t.text;
  tx.setAttribute("aria-label", "Текст");
  const checks = node("div", undefined, "labels");
  for (const [k, v] of Object.entries(flags)) {
    let n = node("input");
    n.type = "checkbox";
    n.value = k;
    n.checked = t.flags.includes(k);
    let label = node("label");
    label.append(n, v);
    checks.append(label);
  }
  a.append(row, tx, checks);
  function apply() {
    const value = {
      speaker: speaker.value,
      role: role.value,
      start: Math.round(Number(start.value) * 1000),
      end: Math.round(Number(end.value) * 1000),
      text: tx.value,
      flags: [...checks.querySelectorAll(":checked")].map((n) => n.value),
    };
    const k = current.r.code + "/" + j;
    if (
      !start.value ||
      !end.value ||
      !valid({ ...work, edits: { [k]: value } })
    ) {
      status("Граница вне части или неверный интервал", true);
      start.value = turn(j).start / 1000;
      end.value = turn(j).end / 1000;
      return;
    }
    if (!tx.dataset.changed || document.activeElement !== tx) remember();
    tx.dataset.changed = "1";
    work.edits[k] = value;
    for (const n of current.refs) work.marks[current.r.windows[n].key] = "edit";
    keep();
    refresh();
    a.querySelector("button").textContent = range(value);
    $("mark").textContent = "Есть правка";
  }
  tx.oninput = apply;
  tx.onblur = () => delete tx.dataset.changed;
  row.onchange = checks.onchange = apply;
}
$("edit").onclick = () => {
  edit = !edit;
  show();
};
function show(running = false) {
  const q = current,
    r = q.r,
    idx = shown.indexOf(q),
    ws = q.refs.map((i) => r.windows[i]);
  if (!running) {
    sound.pause();
    stop = null;
    continuous = false;
    useMedia(r);
    if (sound.hasAttribute("src")) sound.currentTime = q.start / 1000;
  }
  $("moment").textContent = r.id + " · " + range(q) + " с";
  $("meta").textContent =
    r.batch +
    " · часть " +
    q.w.part +
    " · " +
    (idx + 1) +
    " из " +
    shown.length;
  $("prev").disabled = idx <= 0;
  $("next").disabled = idx >= shown.length - 1;
  $("tags").replaceChildren(
    ...[...new Set(ws.flatMap((w) => w.risks))].map((f) =>
      node("span", tags[f] || f, "warn"),
    ),
  );
  if (r.excluded)
    $("tags").append(node("span", "Ускорено · время только для переходов"));
  if (r.kind !== "calls")
    $("tags").append(
      node("span", r.kind === "context" ? "Только контекст" : "Калибровка"),
    );
  $("question").textContent = q.w.decision.question
    ? "Нужно решение владельца"
    : q.w.sample
      ? "Выборочная проверка"
      : q.w.conflict
        ? "Расхождение снято машиной"
        : "Машинное предложение";
  $("basis").textContent = ws.map((w) => w.decision.reason).join(" ");
  $("mark").textContent =
    {
      keep: "Принято в очереди",
      unsure: "Осталось неясным",
      edit: "Есть правка",
    }[mark(q)] || "";
  $("edit").textContent = edit ? "К просмотру" : "Исправить";
  $("undo").disabled = !historyEdits.length;
  $("turns").replaceChildren(
    ...q.rows.map((j) => {
      const t = turn(j),
        a = node("article"),
        h = node("div", undefined, "row");
      a.dataset.n = j;
      h.append(
        button(range(t), () => {
          let u = turn(j);
          const [lo, hi] = r.bounds[q.w.part - 1];
          if (!r.media) {
            ch = r.turns[j].channel;
            useMedia(r);
          }
          play(Math.max(lo, u.start - 200), Math.min(hi, u.end + 200));
        }),
        node(
          "span",
          t.speaker +
            " · " +
            roles[t.role] +
            (r.media ? "" : " · дорожка " + (r.turns[j].channel ? "B" : "A")),
          "speaker",
        ),
        node("small", t.flags.map((f) => flags[f]).join(" · ")),
      );
      a.append(h);
      if (edit) fields(a, j);
      else a.append(node("p", t.text));
      return a;
    }),
  );
  if (!q.rows.length)
    $("turns").append(node("p", "В этом окне нет предложенных реплик."));
  $("versions").replaceChildren();
  for (const [k, title] of [
    ["A", "Первый проход"],
    ["B", "Повторный слепой проход"],
    ["H", "Прежний ASR"],
  ]) {
    const el = node("div");
    el.append(node("h2", title));
    for (const n of new Set(ws.flatMap((w) => w[k]))) {
      const t = r[k][n],
        v =
          k === "B"
            ? r.voice_maps[t.part - 1].mapping[t.speaker] || t.speaker
            : t.speaker;
      el.append(
        node(
          "p",
          range(t) +
            " · " +
            (v
              ? (r.media ? v : "Дорожка " + v) + " / " + roles[t.role]
              : t.channel != null
                ? "Канал " + (t.channel ? "B" : "A")
                : "ASR") +
            " · " +
            (t.text || "[пусто]"),
        ),
      );
    }
    $("versions").append(el);
  }
  for (const j of q.rows) {
    const t = r.turns[j];
    if (
      t.voice_edit != null &&
      !q.rows.some((k) => k < j && r.turns[k].voice_edit === t.voice_edit)
    )
      $("versions").append(
        node("p", "Проверка голоса · " + r.voice_edits[t.voice_edit].reason),
      );
    if (t.support_edit == null) continue;
    const item = r.support[t.support_edit];
    $("versions").append(
      node(
        "p",
        "Дополнительная сверка · было " +
          range(item.before) +
          " · " +
          item.reason,
      ),
    );
  }
  for (const n of $("queue").children)
    n.classList.toggle("on", n.dataset.key === q.w.key);
  const el = $("queue").querySelector(".on");
  if (el) {
    const box = $("queue"),
      dy = el.getBoundingClientRect().top - box.getBoundingClientRect().top;
    if (dy < 0 || dy + el.offsetHeight > box.clientHeight) box.scrollTop += dy;
  }
  if (!running) sync();
}
function refresh() {
  const select = (ls) =>
    ls.filter((t) => !$("calls").value || $("calls").value === t.r.code);
  if (!select(lists[tabIndex]).length) tabIndex = 2;
  shown = select(lists[tabIndex]);
  if (!shown.includes(current))
    current = shown.find((q) => !mark(q)) || shown[0];
  $("tabs").replaceChildren(
    ...names.map((s, i) => {
      const n = select(lists[i]).length;
      let b = button(s + " · " + n, () => {
        tabIndex = i;
        refresh();
        show();
      });
      b.disabled = !n;
      b.setAttribute("aria-pressed", i === tabIndex);
      return b;
    }),
  );
  const count = shown.filter((q) => mark(q)).length;
  $("bar").max = shown.length;
  $("bar").value = count;
  $("progress").textContent =
    "Отмечено " +
    count +
    " из " +
    shown.length +
    " · неясно " +
    shown.filter((q) => mark(q) === "unsure").length;
  $("queue").replaceChildren(
    ...shown.map((q) => {
      const b = button("", () => {
        current = q;
        show();
        if (innerWidth <= 850) $("desk").scrollIntoView();
      });
      b.dataset.key = q.w.key;
      b.classList.toggle("on", q === current);
      b.append(
        node("span", (mark(q) ? "• " : "") + time(q.start) + " · " + q.r.id),
        node(
          "small",
          q.w.decision.reason.slice(0, 63) +
            (q.w.decision.reason.length > 63 ? "…" : ""),
        ),
      );
      return b;
    }),
  );
}
$("calls").onchange = () => {
  refresh();
  show();
};
refresh();
show();
