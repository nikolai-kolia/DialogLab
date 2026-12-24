"""Local-only owner report acceptance. No server, submission or human state."""

import shutil
import tempfile
import zipfile
from pathlib import Path

from playwright.sync_api import sync_playwright

PRIVATE = Path(__file__).resolve().parents[2] / "private"
HOME = PRIVATE / "S2-owner-review"
DEL = HOME / "delivery"
MEDIA = PRIVATE / "S2-audio-full/delivery/425910d32454/audio"


def wait(page, expression):
    for _ in range(150):
        if page.evaluate(expression):
            return
        page.wait_for_timeout(40)
    raise AssertionError(expression)


def main():
    (HOME / "regression").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        base = Path(tmp) / "Owner"
        with zipfile.ZipFile(DEL / "Owner-Review.zip") as z:
            z.extract("Owner/Report.html", tmp)
        assert (base / "Report.html").read_bytes() == (DEL / "Report.html").read_bytes()
        (base / "audio").mkdir()
        for i in range(47):
            name = f"T{i:02}"
            shutil.copyfile(
                HOME / "results" / name / "candidate.wav",
                base / "audio" / (name + ".wav"),
            )
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        for width in (1280, 390):
            page = browser.new_page(
                viewport={"width": width, "height": 920}, offline=True
            )
            page.set_default_timeout(5000)
            errors = []
            url = "http://127.0.0.1/Report.html"
            page.on("pageerror", lambda e, log=errors: log.append(type(e).__name__))
            page.on(
                "request",
                lambda req, log=errors, local=url: (
                    log.append("network")
                    if req.url.startswith("http") and req.url != local
                    else None
                ),
            )
            page.route(
                url,
                lambda route: route.fulfill(
                    path=base / "Report.html", content_type="text/html; charset=utf-8"
                ),
            )
            page.goto(url)
            page.wait_for_selector("#play:enabled")
            page.screenshot(
                path=HOME / "regression" / f"report-{width}.png", full_page=True
            )
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.click("#play")
            wait(page, "player.currentTime>0.15 && !player.paused")
            page.click("#original")
            assert page.is_disabled("#play")
            page.set_input_files(
                "#files",
                {"name": "T00.flac", "mimeType": "audio/flac", "buffer": b"invalid"},
            )
            wait(
                page,
                "document.querySelector('#local').innerText.includes('Отклонено 1')",
            )
            assert page.is_disabled("#play")
            page.set_input_files("#files", [MEDIA / "T00.flac", base / "audio/T01.wav"])
            wait(
                page,
                "!document.querySelector('#play').disabled && player.currentTime>120",
            )
            page.click("#play")
            wait(page, "player.currentTime>126.45 && !player.paused")
            page.click("#candidate")
            page.click("#next")
            wait(
                page,
                "player.currentTime>32 && !document.querySelector('#play').disabled",
            )
            page.click("#prev")
            page.set_input_files("#files", sorted((base / "audio").glob("*.wav")))
            wait(
                page,
                "document.querySelector('#local').innerText.includes('Принято 47')",
            )
            tabs = page.locator("#tabs button")
            assert tabs.count() == 6
            count = 0
            for i, n in enumerate((3, 5, 6, 164, 34, 47)):
                tabs.nth(i).click()
                buttons = page.locator("#list button")
                assert buttons.count() == n
                for k in range(n) if width == 1280 else [0, n - 1]:
                    buttons.nth(k).evaluate("(b)=>b.click()")
                    wait(
                        page,
                        "!document.querySelector('#play').disabled && player.readyState>=1",
                    )
                    assert page.evaluate(
                        "Math.abs(player.currentTime*1000+offset-items[current].left)<35"
                    )
                    count += 1
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            assert not errors, errors
            print(width, count, "offline OK")
            page.close()
        browser.close()


if __name__ == "__main__":
    main()
