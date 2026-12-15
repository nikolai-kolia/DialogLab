"""Private QC integration test. All browser writes in disposable profiles and databases."""

import argparse
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import zipfile
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
W = ROOT / "private/S2-audio-full"


def wait(p, expr):
    for _ in range(160):
        if p.evaluate(expr):
            return
        time.sleep(0.025)
    print(
        p.evaluate(
            "[sound.currentTime,sound.duration,sound.error?.message,sound.paused,sound.readyState,sound.seekable.length,document.getElementById('mediaStatus')?.textContent]"
        )
    )
    raise RuntimeError(expr)


def download(p, selector, dest):
    with p.expect_download() as e:
        p.click(selector)
    e.value.save_as(dest)


@contextmanager
def serve(path):
    sys.path.insert(0, str(ROOT / "research/intake/shevelev/full"))
    from preview import handler

    Handler = handler(path, "/")
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as srv:
        thread = Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{srv.server_port}/"
        finally:
            srv.shutdown()
            thread.join()


def check_ui(browser, url, root, doc):
    errors = []
    p = browser.new_page(accept_downloads=True, viewport={"width": 1360, "height": 920})
    p.on("pageerror", lambda e: errors.append(type(e).__name__))
    p.set_default_timeout(7000)
    p.goto(url + "start.html")
    p.click("a[href='index.html']")
    p.wait_for_selector("#queue button")
    assert (
        p.evaluate("Object.keys(work.marks).length+Object.keys(work.edits).length") == 0
    )
    p.screenshot(path=str(W / "layout.png"))
    p.set_viewport_size({"width": 375, "height": 810})
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    p.set_viewport_size({"width": 1360, "height": 920})
    if any(not r["media"] for r in doc["records"]):
        p.set_input_files("#wav", sorted((ROOT / "data/raw/S1/infobay").glob("*.wav")))
        wait(
            p,
            "!document.getElementById('ib').disabled && media.size==="
            + str(sum(len(r["sha"]) for r in doc["records"] if not r["media"])),
        )
    expected = {r["code"]: r for r in doc["records"]}
    assert p.evaluate("important.length") == sum(
        len(r["questions"]) for r in expected.values()
    )
    clicked = 0
    # Native clicks, actual playback clock and seek on every owner question.
    for i in range(p.evaluate("important.length")):
        p.locator("#queue button").nth(i).click()
        code, start, end, part, refs = p.evaluate(
            "[current.r.code,...current.listen,current.w.part,current.refs]"
        )
        r = expected[code]
        lo, hi = r["bounds"][part - 1]
        assert (
            lo <= start < end <= hi
            and start == r["windows"][refs[0]]["listen"][0]
            and end == r["windows"][refs[-1]]["listen"][1]
        )
        if r["media"]:
            assert p.get_attribute("#sound", "src") == r["media"]["path"]
        else:
            assert p.evaluate("sound.src===media.get(current.r.sha[ch])")
        wait(
            p,
            "sound.readyState>=1 && Math.abs(sound.duration*1000-current.r.bounds.at(-1)[1])<2",
        )
        p.click("#play")
        wait(
            p,
            "!sound.paused && sound.currentTime*1000>current.listen[0]+25 && sound.currentTime*1000<current.listen[1]",
        )
        p.evaluate("sound.pause()")
        p.evaluate("sound.currentTime=(current.listen[0]+current.listen[1])/2000")
        wait(
            p,
            "!sound.seeking && Math.abs(sound.currentTime*1000-(current.listen[0]+current.listen[1])/2)<60",
        )
        clicked += 1
    print("Questions played & seeked", clicked, flush=True)
    p.locator("#tabs button").last.click()
    for r in doc["records"]:
        p.select_option("#calls", r["code"])
        p.locator("#queue button").first.click()
        wait(
            p,
            "sound.readyState>=1 && Math.abs(sound.duration*1000-current.r.bounds.at(-1)[1])<2",
        )
        for ch in range(len(r["sha"])):
            if ch:
                p.click("#channel")
            p.click("#play")
            wait(p, "!sound.paused && sound.currentTime>0.02")
            p.evaluate("sound.pause()")
            if ch:
                p.click("#channel")
    played = 0
    checks = 0
    for r in doc["records"]:
        p.select_option("#calls", r["code"])
        for w in r["windows"]:
            for channel in range(len(r["sha"])):
                # Click the actual list item in the page and check actual playback
                # start/time plus independent seek position in the middle.
                result = p.evaluate(
                    """async ([j,c])=>{
                  if(ch!==c)$('channel').click()
                  $('queue').children[j].click()
                  $('play').click()
                  const until=performance.now()+5000;
                  async function waitFor(fn){
                    while(!fn()){
                      if(performance.now()>until)throw new Error('media timeout')
                      await new Promise(a=>setTimeout(a,10))
                    }
                  }
                  await waitFor(()=>!sound.paused&&!sound.seeking&&sound.currentTime*1000>current.listen[0]+15)
                  const pos=sound.currentTime*1000;
                  sound.pause()
                  const target=(current.start+current.end)/2;
                  sound.currentTime=target/1000;
                  await waitFor(()=>!sound.seeking&&Math.abs(sound.currentTime*1000-target)<60)
                  const r=current.r
                  return [r.code,current.w.key,current.listen,sound.getAttribute('src')===(r.media?.path||media.get(r.sha[c])),pos];
                }""",
                    [w["n"], channel],
                )
                assert (
                    result[:4] == [r["code"], w["key"], w["listen"], True]
                    and w["listen"][0] < result[4] < w["listen"][1]
                )
                played += 1
                checks += int(w["conflict"] or w["sample"])
    print(
        "All windows with channels",
        played,
        "including conflicts and controls",
        checks,
        flush=True,
    )
    first = doc["records"][0]
    p.select_option("#calls", first["code"])
    p.locator("#queue button").first.click()
    p.click("#slow")
    p.click("#play")
    wait(p, "sound.playbackRate===0.8 && sound.currentTime>.04")
    p.evaluate("sound.pause()")
    p.click("#flow")
    wait(p, "continuous && !sound.paused")
    p.evaluate("sound.pause()")
    p.click("#unsure")
    p.click("#undo")
    p.click("#keep")
    p.click("#undo")
    assert p.evaluate("Object.keys(work.marks).length") == 0
    p.click("#edit")
    p.locator("#turns textarea").first.fill("[TECH-ONLY]")
    p.click("#edit")
    download(p, "#save", root / "review.json")
    p.close()
    p = browser.new_page()
    p.goto(url + "index.html")
    p.once("dialog", lambda dialog: dialog.accept())
    p.set_input_files("#file", root / "review.json")
    wait(p, "Object.values(work.edits)[0]?.text==='[TECH-ONLY]'")
    p.reload()
    wait(p, "Object.values(work.edits)[0]?.text==='[TECH-ONLY]'")
    damaged = (root / "review.json").read_bytes().replace(b"TECH-ONLY", b"CORRUPTED")
    (root / "damaged.json").write_bytes(damaged)
    p.set_input_files("#file", root / "damaged.json")
    wait(p, "document.querySelector('#status').classList.contains('bad')")
    assert p.evaluate("Object.values(work.edits)[0].text") == "[TECH-ONLY]"
    p.goto(url + "reference.html")
    assert p.locator("#calls option").count() == len(expected)
    assert (
        p.locator("#answers").input_value() == "" and not p.locator("#versions").count()
    )
    if any(not r["media"] for r in doc["records"]):
        p.set_input_files("#wav", sorted((ROOT / "data/raw/S1/infobay").glob("*.wav")))
        wait(
            p,
            "!document.getElementById('ib').disabled && media.size==="
            + str(sum(len(r["sha"]) for r in doc["records"] if not r["media"])),
        )
    p.click("#play")
    wait(
        p,
        "!document.querySelector('audio').paused && document.querySelector('audio').currentTime*1000>now().start+25",
    )
    p.locator("#answers").fill("[TECH-ONLY]")
    download(p, "#save", root / "reference.json")
    assert len(json.loads((root / "reference.json").read_bytes())["answers"]) == 1
    p.reload()
    assert p.locator("#answers").input_value() == "[TECH-ONLY]"
    p.close()
    assert not errors
    print("Backup, undo, import, isolation and blind form OK", flush=True)


def check_qc(browser, root, doc, wine):
    dest = root / "QC"
    for name in ["DialogLab_QC_Windows_x64.zip", "DialogLab_QC_Private.zip"]:
        with zipfile.ZipFile(ROOT / "private/S2-QC-delivery" / name) as z:
            z.extractall(dest)
    shutil.copytree(root / "ui/Full", dest / "Full")
    shutil.copyfile(root / "ui/FullQC.bat", dest / "FullQC.bat")
    batch = Path("data/raw/shevelev") / doc["batch"]
    items = [r for r in doc["records"] if r["media"]]
    for r in items:
        path = batch / r["kind"] / (r["id"] + ".flac")
        (dest / path).parent.mkdir(exist_ok=True)
        shutil.copyfile(ROOT / path, dest / path)
    sentinel = dest / "work/revisions.sqlite3"
    sentinel.parent.mkdir(exist_ok=True)
    sentinel.write_bytes(b"UNCHANGED")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    command = [sys.executable, "-I", "Full/import_qc.py"]
    shutil.copyfile(root / "damaged.json", dest / "Full/review.json")
    assert subprocess.run(
        [*command, "--check"], cwd=dest, capture_output=True, check=False
    ).returncode
    assert not (dest / "Full/work").exists()
    shutil.copyfile(root / "review.json", dest / "Full/review.json")
    if wine:
        command = [str(wine), "cmd.exe", "/c", "FullQC.bat"]
    for i in range(2):
        with (root / "run.log").open("wb") as out:
            proc = subprocess.Popen(
                [*command, "--no-browser", "--port", str(port)],
                cwd=dest,
                stdout=out,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
            )
        try:
            url = f"http://127.0.0.1:{port}/"
            for _ in range(180):
                if proc.poll() is not None:
                    raise RuntimeError(
                        (root / "run.log").read_text(errors="replace")[-350:]
                    )
                try:
                    with urlopen(url + "api/index", timeout=1) as stream:
                        assert set(json.load(stream)["calls"]) == {
                            r["id"] for r in items
                        }
                    break
                except OSError:
                    time.sleep(0.2)
            else:
                raise TimeoutError()
            for r in items:
                with urlopen(url + "api/export/" + r["id"]) as stream:
                    d = json.load(stream)
                assert (
                    not d["events"]
                    and d["qc_state"] == "pending"
                    and d["base_revision"] == 1
                )
                if r == items[0]:
                    assert d["parts"][0]["turns"][0]["text"] == "[TECH-ONLY]"
            p = browser.new_page()
            p.goto(url)
            p.wait_for_selector(".turn textarea")
            assert p.locator(".turn textarea").first.input_value() == "[TECH-ONLY]"
            p.close()
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(timeout=12)
    assert sentinel.read_bytes() == b"UNCHANGED"
    print(
        "QC isolated import, corrupt file rejection, restart and pending OK", len(items)
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--partial", action="store_true")
    parser.add_argument("--wine", type=Path)
    opt = parser.parse_args()
    base = W / ("partial" if opt.partial else "delivery")
    with tempfile.TemporaryDirectory() as td, sync_playwright() as pw:
        root = Path(td)
        with zipfile.ZipFile(base / "DialogLab-Full.zip") as archive:
            assert archive.testzip() is None and not any(
                n.endswith((".wav", "review.json", ".sqlite3"))
                for n in archive.namelist()
            )
            archive.extractall(root / "ui")
        with zipfile.ZipFile(base / "DialogLab-Data.zip") as light:
            assert light.testzip() is None
            assert not any(
                n.endswith((".flac", ".wav", "review.json", ".sqlite3"))
                for n in light.namelist()
            )
            for name in light.namelist():
                assert light.read(name) == (
                    root / "ui" / name
                ).read_bytes() and b"[TECH-ONLY]" not in light.read(name)
        doc = json.loads((root / "ui/Full/machine.json").read_bytes())
        assert len(list((root / "ui/audio").glob("*.flac"))) == sum(
            bool(r["media"]) for r in doc["records"]
        )
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        try:
            with serve(root / "ui") as url:
                check_ui(browser, url, root, doc)
            check_qc(browser, root, doc, opt.wine)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
