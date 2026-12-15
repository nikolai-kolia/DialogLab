"use strict";
const $ = (i) => document.getElementById(i),
  doc = JSON.parse($("data").textContent);
$("data").remove();
const p = $("sound"),
  rows = doc.reference,
  key = "reference-" + doc.lock,
  media = new Map();
let work = {},
  ch = 0;
try {
  work = JSON.parse(localStorage.getItem(key)) || {};
} catch {}
rows.forEach((t, i) => $("calls").add(new Option(i + 1 + " · " + t.sample, i)));
const now = () => rows[Number($("calls").value)];
function show() {
  p.pause();
  const t = now();
  $("channel").hidden = !!t.media;
  $("channel").textContent = "Канал " + (ch ? "B" : "A");
  const src = t.media?.path || media.get(t.sha[ch]);
  if (src) {
    p.src = src;
    p.currentTime = t.start / 1000;
  } else p.removeAttribute("src");
  $("answers").value = work[t.sample] || "";
  $("moment").textContent = t.start / 1000 + " – " + t.end / 1000 + " с";
  $("status").textContent = src
    ? "Заполнено " +
      Object.values(work).filter(Boolean).length +
      " из " +
      rows.length
    : "Подключите дорожки IB";
  $("prev").disabled = t === rows[0];
  $("next").disabled = t === rows.at(-1);
}
$("calls").onchange = show;
$("next").onclick = () => {
  $("calls").selectedIndex++;
  show();
};
$("prev").onclick = () => {
  $("calls").selectedIndex--;
  show();
};
$("channel").onclick = () => {
  ch = 1 - ch;
  show();
};
$("play").onclick = () => {
  if (p.getAttribute("src")) {
    p.currentTime = now().start / 1000;
    p.play();
  }
};
setInterval(() => {
  if (!p.paused && p.currentTime >= now().end / 1000) p.pause();
}, 20);
$("answers").oninput = (e) => {
  work[now().sample] = e.target.value;
  try {
    localStorage.setItem(key, JSON.stringify(work));
  } catch {
    $("status").textContent = "Сохраните файл до выхода";
  }
};
$("ib").onclick = () => $("wav").click();
$("wav").onchange = async (e) => {
  $("ib").disabled = true;
  try {
    for (const f of e.target.files) {
      const hash = [
        ...new Uint8Array(
          await crypto.subtle.digest("SHA-256", await f.arrayBuffer()),
        ),
      ]
        .map((x) => x.toString(16).padStart(2, "0"))
        .join("");
      if (rows.some((r) => !r.media && r.sha.includes(hash)))
        media.set(hash, URL.createObjectURL(f));
    }
    if (!now().media) show();
  } finally {
    $("ib").disabled = false;
    e.target.value = "";
  }
};
$("save").onclick = () => {
  let a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob(
      [
        JSON.stringify({
          format: "DialogLab-reference-1",
          lock: doc.lock,
          answers: work,
        }),
      ],
      { type: "application/json" },
    ),
  );
  a.download = "reference.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 3000);
};
show();
