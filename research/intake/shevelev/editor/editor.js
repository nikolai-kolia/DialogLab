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
function changed() {
  dirty = true;
  status("Есть несохранённые изменения");
}
const seconds = (ms) => (ms / 1000).toFixed(3);
function play(a, b) {
  stopAt = b;
  $("audio").currentTime = a / 1000;
  $("audio")
    .play()
    .catch((e) => status(e.message));
}
$("audio").ontimeupdate = () => {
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
  $("mode").value = d.mode;
  $("mode").disabled = p.excluded;
  $("roles").replaceChildren();
  $("clusters").replaceChildren();
  $("original").replaceChildren();
  $("turns").replaceChildren();
  const clusters = p.clusters[d.mode];
  if (!clusters.length)
    $("roles").append(
      el(
        "p",
        p.excluded
          ? "Ускоренный фрагмент. Диаризация пропущена."
          : "Интервалы речи не выделены.",
      ),
    );
  for (const [id, value] of Object.entries(d.cluster_roles[d.mode])) {
    $("roles").append(
      label(
        "Кластер " + id,
        roleSelect(value, (v) => {
          d.cluster_roles[d.mode][id] = v;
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
      hint.textContent =
        voices.length && validTime(row, p)
          ? "Кластеры на интервале реплики: " + voices.join(", ")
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
    card.append(line, hint, text, ops);
    $("turns").append(card);
  });
  $("version").textContent =
    "Версия " +
    draft.revision +
    (draft.saved
      ? " · " + new Date(draft.saved).toLocaleString("ru-RU")
      : " · исходный черновик ASR");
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
}
async function openCall(id) {
  if (busy) return;
  if (
    dirty &&
    !confirm("Открыть другую запись и отбросить несохранённые правки?")
  ) {
    $("call").value = source.id;
    return;
  }
  freeze(true);
  try {
    const data = await request("/api/call/" + encodeURIComponent(id));
    source = data.source;
    draft = data.draft;
    active = 0;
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
    render();
    status("Готово к прослушиванию");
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
  $("audio").pause();
  stopAt = null;
  $("audio").currentTime = source.parts[active].start / 1000;
  render();
};
$("mode").onchange = (e) => {
  draft.parts[active].mode = e.target.value;
  changed();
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
$("save").onclick = async () => {
  if (!source || busy) return;
  const bad = invalidPart();
  if (bad >= 0) {
    active = bad;
    render();
    status("Исправьте границы реплик выбранного интервала.");
    return;
  }
  if (!dirty) {
    status("Изменений для сохранения нет.");
    return;
  }
  freeze(true);
  try {
    const result = await request("/api/call/" + encodeURIComponent(source.id), {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Editor-Token": token },
      body: JSON.stringify({
        analysis_sha256: source.analysis_sha256,
        revision: draft.revision,
        parts: draft.parts,
      }),
    });
    Object.assign(draft, result);
    dirty = false;
    render();
    status("Версия сохранена локально");
  } catch (e) {
    status(e.message);
  } finally {
    freeze(false);
  }
};
$("export").onclick = () => {
  if (!source) return;
  const result = {
    format: "DialogLab-manual-1",
    call_id: source.id,
    case_group: source.group,
    source_sha256: source.sha256,
    analysis_sha256: source.analysis_sha256,
    base_revision: draft.revision,
    unsaved_changes: dirty,
    time_unit: "ms_from_clip_start",
    parts: draft.parts,
  };
  const link = el("a");
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(result, null, 2)], { type: "application/json" }),
  );
  link.href = url;
  link.download = source.id + "-private.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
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
    $("call").append(...index.calls.map((id) => option(id, id)));
    await openCall(index.calls[0]);
  } catch (e) {
    status(e.message);
  }
})();
