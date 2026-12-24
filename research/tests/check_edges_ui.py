"""Offline test of the separate owner view. No QC state, external pages or uploads."""

import json
import os
import shutil
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

AREA = Path(__file__).resolve().parents[2] / "private/S2-edges"
OUTPUT = AREA / "browser"
URL = "http://127.0.0.1/Edges.html"


def wait(page, expression):
    for _ in range(160):
        if page.evaluate(expression):
            return
        page.wait_for_timeout(40)
    raise AssertionError(expression)


def run():
    if not __debug__:
        raise RuntimeError("Run without -O")
    os.umask(0o077)
    OUTPUT.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        source = Path(tmp) / "Edges.html"
        shutil.copyfile(AREA / "delivery/Edges.html", source)
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        logs = []
        for width in (1280, 390):
            page = browser.new_page(
                viewport={"width": width, "height": 920}, offline=True
            )
            errors = []
            page.on("pageerror", lambda e, log=errors: log.append(type(e).__name__))
            page.on(
                "request",
                lambda req, log=errors: (
                    log.append("external")
                    if req.url.startswith("http") and req.url != URL
                    else None
                ),
            )
            page.route(
                URL,
                lambda route: route.fulfill(
                    path=source, content_type="text/html; charset=utf-8"
                ),
            )
            page.goto(URL)
            page.set_default_timeout(4000)
            wait(page, "player.readyState>=1")
            page.screenshot(path=OUTPUT / f"edges-{width}.png", full_page=True)
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            assert page.locator("#rows tr").count() == 47
            for i, c in enumerate(["T00", "T01", "T07"]):
                page.locator("#picks button").nth(i).click()
                assert page.evaluate("code") == c
                for direction in ("before", "after"):
                    page.click("#" + direction + " button")
                    wait(page, "player.currentTime>.13 && !player.paused")
                    details = page.evaluate("""() => ({duration:player.duration,expected:edge[active].ms/1000,
                        active,volume:player.volume,muted:player.muted,source:player.src.split(':')[0]})""")
                    assert (
                        details["active"] == direction
                        and abs(details["duration"] - details["expected"]) < 0.002
                    )
                    assert (
                        not details["muted"]
                        and details["volume"] == 1
                        and details["source"] == "blob"
                    )
                    logs.append([width, c, direction, details["duration"]])
                page.click("#both")
                wait(page, "active==='before' && player.currentTime>.12")
                page.evaluate("player.currentTime=player.duration-.1")
                wait(
                    page,
                    "active==='after' && player.currentTime>.12 && player.currentTime<2 && !player.paused",
                )
            page.select_option("#file", "T34")
            assert (
                page.is_disabled("#before button")
                and page.is_disabled("#both")
                and not page.is_disabled("#after button")
            )
            assert "Начало файла" in page.inner_text("#before")
            page.select_option("#file", "T03")
            assert page.is_disabled("#after button") and page.is_disabled(
                "#before button"
            )
            page.select_option("#file", "T05")
            assert page.is_visible("#files")
            page.set_input_files(
                "#files",
                {"name": "T05.wav", "mimeType": "audio/wav", "buffer": b"bad copy"},
            )
            wait(
                page,
                "document.querySelector('#notice').textContent.includes('не принят')",
            )
            assert page.is_disabled("#after button")
            test = Path(tmp) / "T05.wav"
            shutil.copyfile(
                AREA.parent / "S2-owner-review/results/T05/candidate.wav", test
            )
            page.set_input_files("#files", test)
            wait(page, "!document.querySelector('#after button').disabled")
            page.click("#after button")
            wait(page, "player.currentTime>.12 && !player.paused")
            page.click("#risk summary")
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            for sort, first in (
                ("weak_pct", "T35"),
                ("longest_ms", "T00"),
                ("muted_pct", "T35"),
            ):
                page.select_option("#sort", sort)
                assert page.inner_text("#rows button:first-child") == first
            # Exercise the all-zero UI branch on the disposable in-page state.
            # No sound is created and there is no persistence.
            page.evaluate("""() => {
                const silent = structuredClone(D.visits.T01.edges[0]);
                for (const k of names) {
                    Object.assign(silent[k], {nonzero:0, state:"all_zero", rms_dbfs:null});
                    delete silent[k].audio;
                }
                D.visits.T01.edges=[silent];
                choose("T01",0);
            }""")
            for button in ("#before button", "#after button", "#both"):
                assert page.is_disabled(button)
            assert page.inner_text("#pair").count("Все отсчёты нулевые") == 2
            assert page.evaluate("!player.getAttribute('src') && player.paused")
            assert not errors, errors
            page.close()
        browser.close()
        (OUTPUT / "edge_ui.json").write_text(json.dumps(logs))
        print(
            len(logs),
            "directions; 6 jumps; empty edge, WAV file integrity and risk sorting OK",
        )


if __name__ == "__main__":
    run()
