"""Локальная приёмка пилота. Только временные правки и отдельная копия QC."""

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
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
DELIVERY = ROOT / "private/S2-audio-astra/delivery"
BASE = ROOT / "private/S2-QC-delivery"
SID = "733becf48a94cd75661a1073"
RAW = Path("data/raw/shevelev") / SID
MARK = "[TECH-TEST]"
VERIFY = ROOT / "research/intake/shevelev/windows/workstation.py"


def until(page, expression):
    for _ in range(160):
        if page.evaluate(expression):
            return
        time.sleep(0.04)
    raise TimeoutError(expression)


def verify(path):
    data = json.loads(path.read_bytes())
    assert data["qc_state"] == "pending" and data["events"] == []
    subprocess.run(
        [sys.executable, str(VERIFY), "verify", str(path), "--batch", str(ROOT / RAW)],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    return data


def download(page, selector, filename):
    with page.expect_download() as e:
        page.click(selector)
    e.value.save_as(filename)


def check_queue(browser, root):
    page = browser.new_page(accept_downloads=True)
    page.set_default_timeout(5000)
    # Отдаём только один файл из памяти тестового процесса. Внешние запросы запрещены.
    url = "http://127.0.0.1:8768/"
    errors = []
    page.on("pageerror", lambda e: errors.append(type(e).__name__))
    page.route(
        "**/*",
        lambda r: (
            r.fulfill(path=DELIVERY / "DialogLab-Astra.html", content_type="text/html")
            if r.request.url == url
            else r.abort()
        ),
    )
    page.goto(url)
    assert page.evaluate("valid(initial)")
    for i, n in [(0, 31), (1, 6), (2, 52)]:
        page.locator("#filter button").nth(i).click()
        assert page.locator("#queue button").count() == n
    assert page.evaluate("""calls.every(c => c.signs.every((p,i) => p.every((_,j)=>
       c.queue.some(w=>w.part===i && w.rows.includes(j)))))""")
    ids = page.evaluate("calls.map(c=>c.qc.call_id)")
    assert len(set(ids)) == 6
    for i, cid in enumerate(ids):
        page.select_option("#calls", str(i))
        until(
            page,
            "sound.readyState>=1 && Math.abs(sound.duration*1000-calls[selected.i].bounds.at(-1)[1])<2",
        )
        page.click("#play")
        until(
            page,
            "!sound.paused && sound.currentTime>Math.max(calls[selected.i].bounds[selected.part][0],selected.focus-1100)/1000+0.05",
        )
        page.evaluate("sound.pause()")
        assert page.evaluate("sound.currentTime<selected.focus/1000+1")
        download(page, "#qc", root / "draft.json")
        assert verify(root / "draft.json")["call_id"] == cid
    page.select_option("#calls", "3")
    page.locator("#tags button").first.click()
    until(page, "sound.paused && sound.currentTime>=5.33")
    assert page.evaluate("sound.currentTime<5.55")
    page.click("#next")
    page.locator("#tags button").first.click()
    until(page, "!sound.paused && sound.currentTime>5.34")
    assert page.evaluate("selected.part===1 && sound.currentTime<6")
    page.select_option("#calls", "0")
    page.click("#editMode")
    page.set_viewport_size({"width": 375, "height": 812})
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.locator("#rows textarea").first.fill(MARK)
    page.get_by_label("Голос", exact=True).first.select_option("D")
    page.get_by_label("Роль", exact=True).first.select_option("client")
    page.click("#done")
    backup = root / "review.json"
    download(page, "#backup", backup)
    page.reload()
    assert page.evaluate("work.records[0].parts[0][0].text") == MARK
    page.evaluate("localStorage.clear()")
    page.reload()
    assert page.evaluate("work.records[0].parts[0][0].text") != MARK
    page.once("dialog", lambda d: d.accept())
    page.set_input_files("#upload", backup)
    until(page, "work.records[0].parts[0][0].speaker==='D'")
    assert page.evaluate("work.notes['0/0']==='done'")
    assert not errors
    page.close()
    print(
        "Queue OK · 52 windows, six playbacks/exports, splice, edits and backup",
        flush=True,
    )
    return ids


@contextmanager
def editor(root, wine):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    command = (
        [str(wine), "cmd.exe", "/c", "Astra.bat"]
        if wine
        else [sys.executable, "-I", "Astra/open_qc.py"]
    )
    with (root / "test.log").open("wb") as file:
        proc = subprocess.Popen(
            [*command, "--no-browser", "--port", str(port)],
            cwd=root,
            stdout=file,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
    try:
        url = f"http://127.0.0.1:{port}/"
        for _ in range(160):
            if proc.poll() is not None:
                raise RuntimeError(
                    (root / "test.log").read_text(errors="replace")[-350:]
                )
            try:
                with urlopen(url + "api/index", timeout=1) as r:
                    assert len(json.load(r)["calls"]) == 6
                break
            except OSError:
                time.sleep(0.25)
        else:
            raise TimeoutError("Не запущен редактор")
        yield url
    finally:
        if proc.poll() is None:
            if os.name == "nt":
                proc.terminate()
            else:
                os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(timeout=12)


def check_editor(root, browser, ids, wine):
    for name in (
        BASE / "DialogLab_QC_Windows_x64.zip",
        BASE / "DialogLab_QC_Private.zip",
        DELIVERY / "DialogLab-Astra-QC.zip",
    ):
        with zipfile.ZipFile(name) as z:
            z.extractall(root)
    (root / RAW / "calls").mkdir(exist_ok=True)
    for cid in ids:
        path = RAW / "calls" / (cid + ".flac")
        shutil.copyfile(ROOT / path, root / path)
    sentinel = root / "work/revisions.sqlite3"
    sentinel.parent.mkdir(exist_ok=True)
    sentinel.write_bytes(b"untouched")
    with editor(root, wine) as url:
        count = 0
        for cid in ids:
            with urlopen(url + "api/export/" + cid, timeout=4) as r:
                d = json.load(r)
            assert (
                d["base_revision"] == 1
                and not d["events"]
                and d["qc_state"] == "pending"
            )
            count += sum(len(p["turns"]) for p in d["parts"])
        assert count == 260
    shutil.copyfile(root / "review.json", root / "Astra/review.json")
    for run in (1, 2):
        with editor(root, wine) as url:
            page = browser.new_page(accept_downloads=True)
            page.goto(url)
            page.select_option("#call", ids[0])
            first = page.locator(".turn textarea").first
            assert first.input_value() == MARK * run
            if run == 1:
                first.fill(MARK * 2)
                page.click("#save")
                until(
                    page,
                    "document.querySelector('#status').textContent.includes('Версия сохранена')",
                )
            download(page, "#export", root / "qc.json")
            d = verify(root / "qc.json")
            assert (
                d["base_revision"] == 2
                and d["parts"][0]["turns"][0]["text"] == MARK * 2
            )
            page.close()
    assert sentinel.read_bytes() == b"untouched"
    assert len(list((root / "Astra/work").glob("*/revisions.sqlite3"))) == 2
    print(
        "QC OK · 6 pending, 260 turns, isolated histories, restart, validated revision 2"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--wine", type=Path)
    args = parser.parse_args()
    with (
        tempfile.TemporaryDirectory(prefix="DialogLab Astra ") as td,
        sync_playwright() as pw,
    ):
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        try:
            root = Path(td)
            ids = check_queue(browser, root)
            check_editor(root, browser, ids, args.wine)
        finally:
            browser.close()
