"""Старый S2 Report.html. Проверка сигнала в Chromium без сервера и исходных записей."""

import hashlib
import json
import os
import platform
import shutil
import tempfile
import zipfile
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

from playwright.sync_api import sync_playwright

PRIVATE = Path(__file__).resolve().parents[2] / "private"
DELIVERY = PRIVATE / "S2-owner-review/delivery"
OUTPUT = PRIVATE / "S2-edges/browser"
HTML_SHA = "5724b102e38638f384f4d38fca934241415abd5b12b3d74647a3966de83f4aaf"
ZIP_SHA = "6abdb71e855410a200d8e2d6599dbae42a0445a0fd7583b034fd40ef5728560f"
URL = "http://127.0.0.1/Report.html"
CASES = (("Q07", "T00"), ("Q08", "T01"), ("Q09", "T07"))

# Только суммарные уровни сигнала от самого элемента audio во время play().
# Берём короткие снимки, отступая от границ для задержки тракта и ресемплинга.
# Это не побайтовая проверка PCM и не измерение на физических динамиках.
METER = """
() => {
  const {left, a, b, right, masks} = items[current];
  const next = masks.find(([start]) => start >= b)?.[0] ?? right;
  const levels = {};
  function region(key, start, end) {
    levels[key] = {start_ms:start, end_ms:end, windows:0, peak:0, rms:0};
  }
  region("before", left, a);
  region("mask", a, b);
  region("after", b, next);
  if (next < right) region("next_mask", next, right);

  // Один MediaElementAudioSourceNode на элемент, включая смену src.
  if (!window.meter) {
    const ctx = new AudioContext();
    const node = ctx.createMediaElementSource(player);
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 1024;
    node.connect(analyser).connect(ctx.destination);
    window.meter = {ctx, node, analyser};
  }
  const {ctx, analyser} = window.meter;
  const samples = new Float32Array(analyser.fftSize);
  const position = () => player.currentTime * 1000 + offset;
  const guard = 180;
  const run = window.run = {
    scheme:player.currentSrc.split(":")[0], duration_ms:player.duration * 1000,
    ready_state:player.readyState, network_state:player.networkState,
    seek_ms:player.currentTime * 1000, requested_stop_ms:right,
    offset_ms:offset, start_ms:position(), muted:player.muted, volume:player.volume,
    playback_rate:player.playbackRate, sample_rate:ctx.sampleRate,
    samples_per_window:samples.length, guard_ms:guard, levels, bad_states:0
  };
  player.addEventListener("playing", () => {
    run.playing_ms = position();
    const timer = setInterval(() => {
      if (player.paused || player.seeking) return;
      if (player.muted || player.volume !== 1 || player.error || ctx.state !== "running")
        run.bad_states++;
      const t = position();
      const bin = Object.values(levels).find(r => t >= r.start_ms + guard && t < r.end_ms - guard);
      if (!bin) return;
      analyser.getFloatTimeDomainData(samples);
      bin.windows++;
      for (const x of samples) {
        bin.peak = Math.max(bin.peak, Math.abs(x));
        bin.rms += x*x;
      }
    }, 20);
    player.addEventListener("pause", () => {
      clearInterval(timer);
      for (const bin of Object.values(levels))
        bin.rms = bin.windows ? Math.sqrt(bin.rms / (bin.windows*samples.length)) : null;
      run.stop_ms = position();
      run.overshoot_ms = run.stop_ms - right;
      run.ended = player.ended;
      run.media_error = player.error?.code ?? null;
    }, {once:true});
  }, {once:true});
}
"""


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def open_page(browser, html, errors):
    page = browser.new_page(offline=True, service_workers="block")
    page.set_default_timeout(10000)

    def serve(route):
        if route.request.url == URL and route.request.resource_type == "document":
            route.fulfill(path=html, content_type="text/html; charset=utf-8")
        else:
            errors.append("unexpected request")
            route.abort()

    page.route("**/*", serve)
    page.on("pageerror", lambda exc: errors.append(type(exc).__name__))
    page.goto(URL)
    return page


def start(page, index, phase, archive):
    q, code = CASES[index]
    external = phase == "external"
    if external:
        name = f"{code}.wav"
        wav = archive.read(f"Owner/audio/{name}")
        assert hashlib.sha256(wav).hexdigest() == page.evaluate(
            "(code) => data.records[code].wav", code
        )
        page.click("#origin summary")
        page.set_input_files(
            "#files", {"name": name, "mimeType": "audio/wav", "buffer": wav}
        )
        page.wait_for_function(
            "(name) => files.has(name) && player.currentSrc.startsWith('blob:')",
            arg=name,
        )
        # В старой версии «Копия» сохраняет приоритет выбранного WAV.
        page.click("#candidate")
    else:
        if phase == "reloaded":
            page.reload()
        page.locator("#list button").nth(index).click()
    page.wait_for_function(
        """() => !el("play").disabled && player.readyState >= 2 && !player.seeking
          && player.paused && Math.abs(player.currentTime*1000 + offset - items[current].left) < 35"""
    )
    assert page.evaluate(
        """([q,code,external]) => {
          const it=items[current];
          const duration=external ? data.records[code].end : it.right-it.left;
          return mode==="priority" && it.title===q && it.code===code && source==="wav"
            && files.size===Number(external) && !player.error
            && offset===(external ? 0 : it.left)
            && player.currentSrc.startsWith(external ? "blob:" : "data:audio/wav;base64,")
            && Math.abs(player.duration*1000 - duration)<1;
        }""",
        [q, code, external],
    )
    page.evaluate(METER)
    page.click("#play")
    page.wait_for_function("() => run.playing_ms !== undefined")


def verify(run):
    assert run["media_error"] is None and not run["bad_states"]
    assert not run["muted"] and run["volume"] == run["playback_rate"] == 1
    assert abs(run["playing_ms"] - run["start_ms"]) < 150
    # У полного файла timeupdate может сработать позже края контекста.
    # Конец встроенного клипа и конец файла должны совпасть с правой границей.
    if abs(run["offset_ms"] + run["duration_ms"] - run["requested_stop_ms"]) < 1:
        assert run["ended"] and abs(run["overshoot_ms"]) < 1
    else:
        assert -1 <= run["overshoot_ms"] < 500
    for name, region in run["levels"].items():
        assert region["windows"] >= 3
        if name in ("before", "after"):
            assert region["peak"] >= region["rms"] > 0
        else:
            assert region["peak"] == region["rms"] == 0


def main():
    if not __debug__:
        raise RuntimeError("Для сверки SHA и результатов запустите Python без -O")
    os.umask(0o077)
    source = DELIVERY / "Report.html"
    archive = DELIVERY / "Owner-Audio.zip"
    assert sha(archive) == ZIP_SHA
    errors, runs = [], []
    script_sha = sha(Path(__file__))
    with (
        tempfile.TemporaryDirectory() as tmp,
        zipfile.ZipFile(archive) as audio,
        sync_playwright() as pw,
    ):
        html = Path(tmp) / source.name
        shutil.copyfile(source, html)
        assert sha(html) == HTML_SHA
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        chromium = browser.version
        # Раздельные контексты и анализаторы. У каждой страницы собственный плеер.
        pages = [open_page(browser, html, errors) for _ in CASES]
        for phase in ("embedded", "external", "reloaded"):
            for index, page in enumerate(pages):
                start(page, index, phase, audio)
            for (q, code), page in zip(CASES, pages, strict=True):
                page.wait_for_function("() => run.stop_ms !== undefined", timeout=35000)
                run = page.evaluate("window.run")
                runs.append(dict(question=q, code=code, phase=phase, **run))
                print(
                    q, phase, run["scheme"], round(run["overshoot_ms"], 1), flush=True
                )
        browser.close()
    assert sha(source) == HTML_SHA and sha(archive) == ZIP_SHA
    assert sha(Path(__file__)) == script_sha
    result = {
        "measured_utc": datetime.now(UTC).isoformat(),
        "platform": platform.system(),
        "playwright": version("playwright"),
        "chromium": chromium,
        "html_sha256": HTML_SHA,
        "audio_zip_sha256": ZIP_SHA,
        "script_sha256": script_sha,
        "offline": True,
        "errors": errors,
        "runs": runs,
    }
    OUTPUT.mkdir(exist_ok=True, parents=True)
    (OUTPUT / "measured.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    assert not errors, errors
    for run in runs:
        verify(run)
    print("S2 owner report playback OK")


if __name__ == "__main__":
    main()
