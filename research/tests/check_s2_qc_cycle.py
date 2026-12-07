"""Два пилота в отдельной распакованной копии комплекта. Рабочая база проекта не используется."""

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen
import zipfile

from playwright.sync_api import sync_playwright, expect


def check(program, private, audio, wine=None):
    ids = ("w59VrNk4Ib0-07", "w59VrNk4Ib0-10")
    with tempfile.TemporaryDirectory(prefix="DialogLab QC ") as td:
        root = Path(td)
        with zipfile.ZipFile(program) as z:
            z.extractall(root)
        shutil.copyfile(private, root / private.name)
        shutil.copyfile(audio, root / audio.name)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}/"
        if wine:
            command = [str(wine), "cmd.exe", "/c", "launcher.bat"]
        elif os.name == "nt":
            command = ["cmd.exe", "/c", "launcher.bat"]
        else:
            command = [sys.executable, "workstation.py", "start"]

        def utility(action, *args, cwd=root, check=True):
            if wine or os.name == "nt":
                cmd = ([str(wine)] if wine else []) + ["cmd.exe", "/c", action + ".bat"]
            else:
                cmd = [sys.executable, "workstation.py", action]
            return subprocess.run([*cmd, *args], cwd=cwd, input=b"\r\n", check=check)

        with (root / "test.log").open("wb") as log:
            proc = subprocess.Popen(
                [*command, "--no-browser", "--port", str(port)],
                cwd=root,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=os.name != "nt",
            )
        try:
            until = time.monotonic() + 120
            while time.monotonic() < until:
                if proc.poll() is not None:
                    raise RuntimeError(
                        "Launcher terminated: "
                        + (root / "test.log").read_text(errors="replace")[-350:]
                    )
                try:
                    with urlopen(url + "api/index", timeout=1) as r:
                        assert len(json.load(r)["calls"]) == 48
                    break
                except OSError:
                    time.sleep(0.25)
            else:
                raise RuntimeError("Нет ответа от редактора")
            markers = {cid: "[TECH-QA] " + str(i) for i, cid in enumerate(ids)}
            with sync_playwright() as pw:

                def start_browser():
                    return pw.chromium.launch(
                        executable_path=shutil.which("chromium"), args=["--no-sandbox"]
                    )

                b = start_browser()
                for cid in ids:
                    page = b.new_page()
                    page.goto(url)
                    expect(page.locator("#call option")).to_have_count(48)
                    expect(page.locator("#call")).to_be_enabled()
                    page.select_option("#call", cid)
                    expect(page.locator("#audio")).to_have_attribute(
                        "src", "/audio/" + cid
                    )
                    page.locator("#audio").evaluate("(a)=>a.play()")
                    until = time.monotonic() + 6
                    while page.locator("#audio").evaluate("(a)=>a.currentTime") < 0.05:
                        assert time.monotonic() < until
                        time.sleep(0.05)
                    expect(page.locator(".playing").first).to_be_visible()
                    page.locator("#audio").evaluate("(a)=>a.pause()")
                    page.click("#loadWave")
                    expect(page.locator("#status")).to_contain_text("волна готова")
                    expect(page.locator("#roles select")).to_have_count(1)
                    page.select_option("#mode", "two")
                    expect(page.locator("#roles select")).to_have_count(2)
                    page.locator("#roles select").first.select_option("seller")
                    expect(page.locator(".turn select").first).to_have_value("unknown")
                    page.click("#next")
                    page.click("#prev")
                    row = page.locator(".turn").first
                    row.locator("textarea").fill(markers[cid])
                    row.get_by_role("button", name="Клиент", exact=True).click()
                    row.get_by_label("Неразборчиво").check()
                    if cid == ids[0]:
                        page.click("#save")
                    expect(page.locator("#status")).to_contain_text(
                        "Версия сохранена", timeout=8000
                    )
                    assert (
                        page.evaluate(
                            "(id)=>fetch('/api/export/'+id).then(r=>r.json()).then(d=>d.parts[0].turns[0].text)",
                            cid,
                        )
                        == markers[cid]
                    ), "Сервер не сохранил тестовую реплику"
                    page.close()
                b.close()
                b = start_browser()
                for cid in ids:
                    page = b.new_page(accept_downloads=True)
                    page.goto(url)
                    expect(page.locator("#call")).to_be_enabled()
                    page.select_option("#call", cid)
                    expect(page.locator("#audio")).to_have_attribute(
                        "src", "/audio/" + cid
                    )
                    expect(page.locator(".turn textarea").first).to_have_value(
                        markers[cid]
                    )
                    expect(page.locator(".turn select").first).to_have_value("client")
                    expect(page.locator("#roles select").first).to_have_value("seller")
                    expect(page.locator("#mode")).to_have_value("two")
                    with page.expect_download() as ev:
                        page.click("#export")
                    file = root / (cid + ".json")
                    ev.value.save_as(file)
                    d = json.loads(file.read_bytes())
                    assert (
                        d["qc_state"] == "pending"
                        and d["events"] == []
                        and d["parts"][0]["turns"][0]["flags"] == ["unclear"]
                    )
                    assert (
                        d["parts"][0]["turns"][0]["text"] == markers[cid]
                        and d["unsaved_changes"] is False
                    )
                    utility("verify", file.name)
                    page.close()
                b.close()
            utility("return")
            (out,) = (root / "work/return").glob("*.zip")
            utility(
                "verify",
                str(out.relative_to(root)).replace(os.sep, "\\")
                if wine
                else str(out.relative_to(root)),
            )
            repo = Path(__file__).resolve().parents[2]
            batch = (
                repo
                / "data/raw/shevelev"
                / json.loads((root / "transfer.json").read_bytes())["batch"]
            )
            if batch.is_dir():
                subprocess.run(
                    [
                        sys.executable,
                        str(repo / "research/intake/shevelev/windows/workstation.py"),
                        "verify",
                        str(out),
                        "--batch",
                        str(batch),
                    ],
                    check=True,
                )
            utility("backup")
            (backup,) = (root / "work/backups").glob("*.sqlite3")
            fresh = root / "restore-test"
            with zipfile.ZipFile(program) as z:
                z.extractall(fresh)
            shutil.copyfile(backup, fresh / "copy.sqlite3")
            utility("restore", "copy.sqlite3", cwd=fresh)
            with closing(sqlite3.connect(fresh / "work/revisions.sqlite3")) as db:
                latest = db.execute(
                    "select parts from revisions where (source,rev) in (select source,max(rev) from revisions group by source)"
                ).fetchall()
                assert {
                    json.loads(row[0])[0]["turns"][0]["text"] for row in latest
                } == set(markers.values())
            assert (
                utility("restore", "copy.sqlite3", cwd=fresh, check=False).returncode
                != 0
            )
            print(
                "2/2: аудио → Auto/K=2 → независимые роли и текст → сохранение → закрытие браузера → повторное открытие → проверка JSON, ZIP и резервной копии."
            )
        finally:
            if os.name != "nt":
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
            else:
                subprocess.run(
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True
                )
            proc.wait(timeout=15)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--program", required=True, type=Path)
    p.add_argument("--private", required=True, type=Path)
    p.add_argument("--audio", required=True, type=Path)
    p.add_argument("--wine", type=Path)
    a = p.parse_args()
    check(a.program, a.private, a.audio, a.wine)
