"""Проверка редактора в Chromium на временном техническом FLAC и изолированной базе."""

import json
from http.server import ThreadingHTTPServer
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Thread
from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "intake/shevelev/editor"))
from server import Store, handler_for


def main():
    with tempfile.TemporaryDirectory() as td, sync_playwright() as pw:
        root = Path(td)
        audio = root / "technical.flac"
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=200:duration=2",
                "-ac",
                "2",
                str(audio),
            ],
            check=True,
        )
        chunk = dict(start=0, end=2000, text="")
        clusters = {
            "auto": [dict(start=0, end=2000, cluster="0")],
            "two": [
                dict(start=0, end=1000, cluster="0"),
                dict(start=1000, end=2000, cluster="1"),
            ],
        }
        source = dict(
            id="TECH",
            group="TEST",
            context=False,
            sha256="technical",
            analysis_sha256="technical-analysis",
            parts=[
                dict(
                    number=1,
                    start=0,
                    end=2000,
                    excluded=False,
                    clusters=clusters,
                    asr=[chunk],
                )
            ],
        )
        initial = [
            dict(
                number=1,
                mode="auto",
                cluster_roles={
                    k: {v["cluster"]: "unknown" for v in vs}
                    for k, vs in clusters.items()
                },
                turns=[dict(chunk, role="unknown")],
            )
        ]
        store = Store(root / "revisions.sqlite3")
        with ThreadingHTTPServer(
            ("127.0.0.1", 0),
            handler_for({"TECH": (source, initial)}, {"TECH": audio}, store),
        ) as server:
            Thread(target=server.serve_forever, daemon=True).start()
            browser = pw.chromium.launch(
                executable_path=os.environ.get("CHROMIUM") or shutil.which("chromium"),
                args=["--no-sandbox"],
            )
            try:
                page = browser.new_page(accept_downloads=True)
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                expect(page.locator(".turn")).to_have_count(1)
                page.locator("#audio").evaluate(
                    "(a)=>a.readyState ? null : new Promise(resolve=>a.onloadedmetadata=resolve)"
                )
                page.select_option("#mode", "two")
                expect(page.locator("#roles select")).to_have_count(2)
                page.locator("#roles select").first.select_option("other")
                text = page.locator("textarea").first
                text.fill("проверка редактора")
                text.evaluate("(t)=>t.setSelectionRange(8,8)")
                page.locator("#audio").evaluate(
                    "(a)=>new Promise(resolve=>{a.onseeked=resolve;a.currentTime=1;})"
                )
                page.get_by_role("button", name="Разделить у курсора").click()
                expect(page.locator(".turn")).to_have_count(2)
                expect(page.locator("textarea").last).to_have_value("редактора")
                page.locator(".turn select").first.select_option("other")
                page.locator("#save").click()
                expect(page.locator("#version")).to_contain_text("Версия 1")
                page.reload()
                expect(page.locator(".turn")).to_have_count(2)
                expect(page.locator("#mode")).to_have_value("two")
                expect(page.locator(".turn select").first).to_have_value("other")
                expect(page.locator("#roles select").first).to_have_value("other")
                with page.expect_download() as downloaded:
                    page.locator("#export").click()
                path = root / "export.json"
                downloaded.value.save_as(path)
                export = json.loads(path.read_bytes())
                assert (
                    export["base_revision"] == 1
                    and export["parts"][0]["turns"][0]["end"] == 1000
                    and not export["unsaved_changes"]
                )
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth"
                )
                assert not errors
                print(
                    "Chromium: аудио, выбор K, роли кластеров и реплик, разделение текста, сохранение, повторное открытие, JSON, ширина 390 px — OK"
                )
            finally:
                browser.close()
                server.shutdown()


if __name__ == "__main__":
    main()
