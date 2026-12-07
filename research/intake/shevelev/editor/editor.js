"use strict";
const $ = (id) => document.getElementById(id);
const roles = {
  unknown: "Не определена",
  seller: "Продавец",
  client: "Клиент",
  other: "Третья сторона / ведущий",
};
let source,
  draft,
  token,
  active = 0,
  dirty = false,
  busy = false,
  stopAt = null;
const el = (tag, text) => {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text;
  return e;
};
function option(value, text) {
  const e = el("option", text);
  e.value = value;
  return e;
}
function button(text, click) {
  const b = el("button", text);
  b.onclick = click;
  return b;
}
function label(text, node) {
  const n = el("label", text);
  n.append(node);
  return n;
}
function roleSelect(value, onchange) {
  const s = el("select");
  for (const [v, t] of Object.entries(roles)) s.append(option(v, t));
  s.value = value;
  s.onchange = () => {
    onchange(s.value);
    changed();
  };
  return s;
}
function status(text) {
  $("status").textContent = text;
}
const flags = {
  unclear: "Неразборчиво",
  overlap: "Наложение",
  edit: "Монтаж",
  pii: "Персональные данные",
};
let viewMode = null;
let steps = {},
  progress = {},
  selected = 0,
  peaks = null,
  timer = null,
  saving = null,
  generation = 0,
  recoverable = null;
let storageId = crypto.randomUUID();
try {
  storageId = sessionStorage.getItem("DialogLab-QC-tab") || storageId;
  sessionStorage.setItem("DialogLab-QC-tab", storageId);
} catch {}
function cachePrefix() {
  return "DialogLab-QC:" + source.analysis_sha256 + ":";
}
function cacheKey() {
  return cachePrefix() + storageId;
}
function keepDraft() {
  try {
    localStorage.setItem(
      cacheKey(),
      JSON.stringify({
        revision: draft.revision,
        parts: draft.parts,
        at: Date.now(),
        id: source.id,
      }),
    );
    return true;
  } catch {
    return false;
  }
}
function changed() {
  dirty = true;
  generation++;
  clearTimeout(timer);
  status(
    keepDraft()
      ? "Черновик сохранён в этом браузере"
      : "Хранилище браузера недоступно. Сохраните версию перед выходом.",
  );
  timer = setTimeout(() => persist(true), 1600);
}
function download(name, obj) {
  const a = el("a"),
    url = URL.createObjectURL(
      new Blob([JSON.stringify(obj, null, 2)], { type: "application/json" }),
    );
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}
function state() {
  return (
    draft.events.filter((x) => x.revision === draft.revision).at(-1)?.step ||
    "pending"
  );
}
function refreshProgress() {
  progress[source.id] = { revision: draft.revision, step: state() };
  for (const opt of $("call").options) {
    const v = progress[opt.value];
    opt.textContent =
      opt.value +
      " · " +
      steps[v.step] +
      (v.revision ? " · v" + v.revision : "");
  }
  $("qcState").textContent = steps[state()];
  const seq = Object.keys(steps),
    next = seq[seq.indexOf(state()) + 1];
  $("qcStep").replaceChildren();
  if (next) $("qcStep").append(option(next, steps[next]));
  if (state() !== "pending")
    $("qcStep").append(option("pending", "Переоткрыть для исправлений"));
  $("qcStep").onchange = () => {
    $("expertField").hidden = $("qcStep").value !== "expert";
    $("proof").hidden = !["deidentified", "expert"].includes($("qcStep").value);
  };
  $("qcStep").onchange();
  $("qcLog").replaceChildren(
    ...draft.events.map((e) =>
      el(
        "li",
        new Date(e.at).toLocaleString("ru-RU") +
          " · v" +
          e.revision +
          " · " +
          e.reviewer +
          " · " +
          steps[e.step],
      ),
    ),
  );
  $("version").textContent =
    "Версия " +
    draft.revision +
    (draft.saved
      ? " · " + new Date(draft.saved).toLocaleString("ru-RU")
      : " · исходный черновик ASR");
}
function recover() {
  recoverable = null;
  $("rescueExport").hidden = true;
  let keys;
  try {
    keys = Object.keys(localStorage).filter((k) => k.startsWith(cachePrefix()));
  } catch {
    return;
  }
  const entries = keys
    .flatMap((k) => {
      try {
        return [{ key: k, value: JSON.parse(localStorage.getItem(k)) }];
      } catch {
        return [];
      }
    })
    .sort((a, b) => b.value.at - a.value.at);
  if (!entries.length) return;
  const item = entries[0];
  if (
    item.value.revision === draft.revision &&
    state() === "pending" &&
    confirm("Восстановить несохранённый черновик этой записи?")
  ) {
    draft.parts = item.value.parts;
    changed();
  } else {
    recoverable = item.value;
    $("rescueExport").hidden = false;
    status("Сохранена аварийная копия. Её можно скачать отдельно.");
  }
}
$("rescueExport").onclick = () =>
  download(source.id + "-recovery.json", recoverable);
const seconds = (ms) => (ms / 1000).toFixed(3);
function play(a, b) {
  stopAt = b;
  $("audio").currentTime = a / 1000;
  $("audio")
    .play()
    .catch((e) => status(e.message));
}
$("audio").ontimeupdate = () => {
  if (source) track();
  if (stopAt !== null && $("audio").currentTime * 1000 >= stopAt) {
    $("audio").pause();
    stopAt = null;
  }
};
$("audio").onseeked = () => {
  if (stopAt !== null && $("audio").currentTime * 1000 > stopAt + 100)
    stopAt = null;
};
function timeInput(row, key, p, refresh) {
  const n = el("input");
  n.type = "number";
  n.step = ".001";
  n.min = seconds(p.start);
  n.max = seconds(p.end);
  n.value = row[key] === null ? "" : seconds(row[key]);
  n.oninput = () => {
    row[key] = n.value === "" ? null : Math.round(Number(n.value) * 1000);
    refresh();
    changed();
  };
  return n;
}
function render() {
  const p = source.parts[active],
    d = draft.parts[active];
  $("part").value = String(active);
  const mode = viewMode || d.mode;
  $("mode").value = mode;
  $("mode").disabled = p.excluded;
  $("roles").replaceChildren();
  $("clusters").replaceChildren();
  $("original").replaceChildren();
  $("turns").replaceChildren();
  const clusters = p.clusters[mode];
  if (!clusters.length)
    $("roles").append(
      el(
        "p",
        p.excluded
          ? "Ускоренный фрагмент. Диаризация пропущена."
          : "Интервалы речи не выделены.",
      ),
    );
  for (const [id, value] of Object.entries(d.cluster_roles[mode])) {
    $("roles").append(
      label(
        "Кластер " + id,
        roleSelect(value, (v) => {
          d.cluster_roles[mode][id] = v;
          render();
        }),
      ),
    );
  }
  for (const c of clusters)
    $("clusters").append(
      button(c.cluster + " · " + seconds(c.start) + "–" + seconds(c.end), () =>
        play(c.start, c.end),
      ),
    );
  for (const w of p.asr) {
    const line = el("div");
    line.className = "original-row";
    line.append(
      button(seconds(w.start) + "–" + seconds(w.end), () =>
        play(w.start, w.end),
      ),
      document.createTextNode(w.text || "Пустое окно ASR"),
    );
    $("original").append(line);
  }
  d.turns.forEach((row, i) => {
    const card = el("article");
    card.className = "turn";
    card.addEventListener("focusin", () => {
      selected = i;
      highlight();
    });
    const line = el("div");
    line.className = "line";
    const text = el("textarea");
    text.maxLength = 10000;
    text.setAttribute("aria-label", "Текст реплики " + (i + 1));
    text.value = row.text;
    text.oninput = () => {
      row.text = text.value;
      changed();
    };
    const hint = el("small");
    const showClusters = () => {
      const voices = [
        ...new Set(
          clusters
            .filter((c) => c.start < row.end && row.start < c.end)
            .map((c) => c.cluster),
        ),
      ];
      hint.className = voices.length > 1 ? "warn" : "";
      hint.textContent =
        voices.length && validTime(row, p)
          ? (voices.length > 1 ? "Возможны несколько голосов: " : "Кластер: ") +
            voices
              .map((id) => id + " (" + roles[d.cluster_roles[mode][id]] + ")")
              .join(", ")
          : "";
    };
    showClusters();
    line.append(
      label("Начало, с", timeInput(row, "start", p, showClusters)),
      label("Конец, с", timeInput(row, "end", p, showClusters)),
      label(
        "Роль в реплике",
        roleSelect(row.role, (v) => {
          row.role = v;
        }),
      ),
    );
    const ops = el("div");
    ops.className = "turn-actions";
    ops.append(
      button("Послушать", () => {
        if (validTime(row, p)) play(row.start, row.end);
        else status("Исправьте границы реплики.");
      }),
      button("Разделить у курсора", () => {
        const t = Math.round($("audio").currentTime * 1000);
        if (!validTime(row, p) || t <= row.start || t >= row.end) {
          status("Укажите в плеере точку внутри этой реплики.");
          return;
        }
        const split = text.selectionStart,
          tail = {
            start: t,
            end: row.end,
            role: "unknown",
            text: row.text.slice(split).trimStart(),
            flags: [...(row.flags || [])],
          };
        row.end = t;
        row.text = row.text.slice(0, split).trimEnd();
        d.turns.splice(i + 1, 0, tail);
        changed();
        render();
      }),
      button("Удалить", () => {
        if (confirm("Удалить эту реплику из черновика?")) {
          d.turns.splice(i, 1);
          changed();
          render();
        }
      }),
    );
    const marks = el("div");
    marks.className = "flagset";
    for (const [code, title] of Object.entries(flags)) {
      const box = el("input");
      box.type = "checkbox";
      box.checked = (row.flags || []).includes(code);
      box.onchange = () => {
        row.flags = box.checked
          ? [...(row.flags || []), code]
          : (row.flags || []).filter((f) => f !== code);
        changed();
      };
      marks.append(label(title, box));
    }
    const quick = el("div");
    quick.className = "quick";
    for (const id of ["seller", "client"]) {
      quick.append(
        button(roles[id], () => {
          row.role = id;
          changed();
          render();
        }),
      );
    }
    card.append(line, hint, text, quick, marks, ops);
    $("turns").append(card);
  });
  const locked = state() !== "pending";
  for (const e of document.querySelectorAll(
    "#turns textarea,#turns input,#turns select,#turns button,#roles select,#add",
  ))
    e.disabled = locked && e.textContent !== "Послушать";
  $("save").disabled = locked;
  refreshProgress();
  highlight();
}
function validTime(row, p) {
  return (
    Number.isInteger(row.start) &&
    Number.isInteger(row.end) &&
    p.start <= row.start &&
    row.start < row.end &&
    row.end <= p.end
  );
}
function invalidPart() {
  return draft.parts.findIndex((d, i) =>
    d.turns.some((t) => !validTime(t, source.parts[i])),
  );
}
async function request(path, params) {
  const r = await fetch(path, params);
  if (!r.ok) {
    const detail = await r.json().catch(() => ({}));
    throw Error(detail.error || "HTTP " + r.status);
  }
  return r.json();
}
function freeze(on) {
  busy = on;
  document.querySelector("main").inert = on;
  $("call").disabled = on;
}
async function openCall(id) {
  if (busy) return;
  freeze(true);
  try {
    if (dirty && !(await persist(false))) {
      $("call").value = source.id;
      return;
    }
    const data = await request("/api/call/" + encodeURIComponent(id));
    source = data.source;
    draft = data.draft;
    active = 0;
    selected = 0;
    peaks = null;
    viewMode = null;
    dirty = false;
    stopAt = null;
    $("audio").src = "/audio/" + encodeURIComponent(id);
    $("origin").textContent =
      "Группа " +
      source.group +
      (source.context ? " · контекстный фрагмент" : "");
    $("part").replaceChildren(
      ...source.parts.map((p, i) =>
        option(
          i,
          "Интервал " +
            p.number +
            " · " +
            seconds(p.start) +
            "–" +
            seconds(p.end) +
            " с",
        ),
      ),
    );
    status("Готово к прослушиванию");
    recover();
    render();
    drawWave();
  } catch (e) {
    if (source) $("call").value = source.id;
    status(e.message);
  } finally {
    freeze(false);
  }
}
$("call").onchange = (e) => openCall(e.target.value);
$("part").onchange = (e) => {
  active = Number(e.target.value);
  selected = 0;
  viewMode = null;
  $("audio").pause();
  stopAt = null;
  $("audio").currentTime = source.parts[active].start / 1000;
  render();
};
$("mode").onchange = (e) => {
  if (state() !== "pending") {
    viewMode = e.target.value;
  } else {
    draft.parts[active].mode = e.target.value;
    changed();
  }
  render();
};
$("add").onclick = () => {
  const p = source.parts[active];
  const start = Math.max(
    p.start,
    Math.min(p.end - 1, Math.round($("audio").currentTime * 1000)),
  );
  draft.parts[active].turns.push({
    start,
    end: Math.min(p.end, start + 2000),
    role: "unknown",
    text: "",
  });
  changed();
  render();
  $("turns").lastElementChild.querySelector("textarea").focus();
};
async function persist(auto) {
  clearTimeout(timer);
  if (saving) {
    await saving;
    if (auto) return !dirty;
  }
  if (!dirty) return true;
  if (invalidPart() >= 0) {
    recoverable = {
      id: source.id,
      revision: draft.revision,
      parts: draft.parts,
    };
    $("rescueExport").hidden = false;
    status("Исправьте границы реплики или скачайте аварийный черновик.");
    return false;
  }
  const gen = generation,
    key = cacheKey();
  saving = (async () => {
    try {
      const result = await request("/api/call/" + source.id, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Editor-Token": token,
        },
        body: JSON.stringify({
          analysis_sha256: source.analysis_sha256,
          revision: draft.revision,
          parts: draft.parts,
        }),
      });
      Object.assign(draft, result);
      if (gen === generation) {
        dirty = false;
        try {
          localStorage.removeItem(key);
        } catch {}
        recoverable = null;
        $("rescueExport").hidden = true;
        status("Версия сохранена локально");
      } else {
        keepDraft();
        clearTimeout(timer);
        timer = setTimeout(() => persist(true), 1600);
      }
      refreshProgress();
      return !dirty;
    } catch (e) {
      status(e.message);
      recoverable = {
        revision: draft.revision,
        parts: draft.parts,
        id: source.id,
      };
      $("rescueExport").hidden = false;
      return false;
    }
  })();
  try {
    return await saving;
  } finally {
    saving = null;
  }
}
$("save").onclick = () => persist(false);
$("export").onclick = async () => {
  if (!source || !(await persist(false))) return;
  try {
    download(
      source.id + "-private.json",
      await request("/api/export/" + source.id),
    );
  } catch (e) {
    status(e.message);
  }
};
$("commitQC").onclick = async () => {
  if (!source || busy) return;
  const confirmed = $("attest").checked,
    reviewer = $("reviewer").value.trim();
  if (!confirmed || !reviewer) {
    status("Укажите код проверяющего и подтвердите действие.");
    return;
  }
  if (!(await persist(false))) return;
  freeze(true);
  try {
    draft = await request("/api/qc/" + source.id, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Editor-Token": token },
      body: JSON.stringify({
        analysis_sha256: source.analysis_sha256,
        revision: draft.revision,
        from: state(),
        step: $("qcStep").value,
        reviewer,
        confirmed,
        file: $("proofFile").value.trim(),
        scope: $("scope").value.trim(),
        authorized_experts: $("expertCodes")
          .value.trim()
          .split(/[ ,]+/)
          .filter(Boolean),
      }),
    });
    viewMode = null;
    $("attest").checked = false;
    $("proofFile").value = "";
    $("scope").value = "";
    $("expertCodes").value = "";
    render();
    status("Подтверждение записано в историю");
  } catch (e) {
    status(e.message);
  } finally {
    freeze(false);
  }
};
function highlight() {
  if (!source) return;
  const ms = $("audio").currentTime * 1000;
  document.querySelectorAll(".turn").forEach((el, i) => {
    const r = draft.parts[active].turns[i];
    el.classList.toggle("playing", r.start <= ms && ms < r.end);
    el.classList.toggle("selected", i === selected);
  });
}
function track() {
  const ms = $("audio").currentTime * 1000;
  if (!$("audio").paused && ms >= source.parts[active].end) {
    const next = source.parts.findIndex((p) => p.start <= ms && ms < p.end);
    if (next !== -1 && active !== next) {
      active = next;
      selected = 0;
      viewMode = null;
      render();
    }
  }
  highlight();
  drawWave();
  $("clock").textContent = $("audio").currentTime.toFixed(2) + " с";
}
function go(delta) {
  if (!source) return;
  const locations = draft.parts.flatMap((p, j) =>
    p.turns.map((t, i) => ({ i, j, t })),
  );
  if (!locations.length) return;
  const at = locations.findIndex((x) => x.i === selected && x.j === active);
  const x = locations[Math.max(0, Math.min(locations.length - 1, at + delta))];
  if (active !== x.j) viewMode = null;
  active = x.j;
  selected = x.i;
  stopAt = null;
  $("audio").currentTime = x.t.start / 1000;
  render();
  document
    .querySelectorAll(".turn")
    [selected]?.scrollIntoView({ block: "nearest" });
}
$("next").onclick = () => go(1);
$("prev").onclick = () => go(-1);
function drawWave() {
  const c = $("wave"),
    g = c.getContext("2d");
  g.clearRect(0, 0, c.width, c.height);
  const mid = c.height / 2;
  g.fillStyle = "#266b5d";
  if (peaks)
    for (let i = 0; i < peaks.length; i++) {
      let h = Math.max(1, peaks[i] * mid);
      g.fillRect(i, mid - h, 1, 2 * h);
    }
  if (source) {
    const end = source.parts.at(-1).end;
    g.fillStyle = "#a94321";
    g.fillRect((c.width * $("audio").currentTime * 1000) / end, 0, 2, c.height);
  }
}
$("loadWave").onclick = async () => {
  if (!source) return;
  const id = source.id;
  let ctx;
  try {
    ctx = new AudioContext();
    const r = await fetch("/audio/" + id);
    if (!r.ok) throw Error("Ошибка чтения FLAC");
    const a = await ctx.decodeAudioData(await r.arrayBuffer());
    if (source.id !== id) return;
    const wave = new Float32Array($("wave").width);
    for (let ch = 0; ch < a.numberOfChannels; ch++) {
      const v = a.getChannelData(ch);
      for (let i = 0; i < v.length; i++) {
        const k = Math.floor((i * wave.length) / v.length);
        wave[k] = Math.max(wave[k], Math.abs(v[i]));
      }
    }
    peaks = wave;
    drawWave();
    status("Звуковая волна готова");
  } catch (e) {
    status("Не удалось построить волну: " + e.message);
  } finally {
    if (ctx) await ctx.close();
  }
};
function seek(ms) {
  if (!source) return;
  const last = source.parts.at(-1).end;
  ms = Math.max(0, Math.min(last - 1, ms));
  const j = source.parts.findIndex((p) => p.start <= ms && ms < p.end);
  if (j >= 0 && j !== active) {
    active = j;
    selected = 0;
    viewMode = null;
    render();
  }
  stopAt = null;
  $("audio").currentTime = ms / 1000;
  track();
}
$("wave").onclick = (e) => {
  if (source) {
    const r = e.target.getBoundingClientRect();
    seek(((e.clientX - r.left) / r.width) * source.parts.at(-1).end);
  }
};
$("wave").onkeydown = (e) => {
  if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
    e.preventDefault();
    seek(
      $("audio").currentTime * 1000 + (e.key === "ArrowRight" ? 1000 : -1000),
    );
  }
};
window.onbeforeunload = (e) => {
  if (dirty) {
    e.preventDefault();
    e.returnValue = "";
  }
};
(async () => {
  try {
    const index = await request("/api/index");
    token = index.token;
    steps = index.steps;
    progress = index.progress;
    $("call").append(...index.calls.map((id) => option(id, id)));
    await openCall(index.calls[0]);
  } catch (e) {
    status(e.message);
  }
})();
