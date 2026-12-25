"""Браузерная приёмка очереди. Реальный звук только в памяти локального профиля, без заполнения ответов."""

import argparse
import base64
import json
from pathlib import Path
from shutil import which
from zipfile import ZipFile
from playwright.sync_api import sync_playwright, expect
from research.intake.shevelev.pilot_ready.clips import AREA, sha, wav
from research.intake.shevelev.pilot_ready.media import flac
from research.intake.shevelev.pilot_ready.queue import inline
from research.intake.shevelev.pilot_ready.verify_owner import canonical, check_export

URL = "http://127.0.0.1:39775/Review.html"


def isolated(br, html, failures):
    ctx = br.new_context(
        viewport={"width": 1366, "height": 920}, service_workers="block"
    )
    page = ctx.new_page()
    page.set_default_timeout(12000)

    def intercept(req):
        if req.request.url == URL:
            req.fulfill(status=200, body=html, content_type="text/html; charset=utf-8")
        else:
            failures.append("запрос вне документа")
            req.abort()

    ctx.route("**/*", intercept)
    page.on("pageerror", lambda e: failures.append(str(e)))
    page.goto(URL, timeout=60000)
    return page


def ready(page, k):
    expect(page.locator("#integrity")).to_contain_text("совпал")
    expect(page.locator("#hash")).to_contain_text(k + ".wav")
    info = page.locator("audio").evaluate(
        "a=>[a.currentSrc.startsWith('blob:'),a.muted,a.volume,Math.round(a.duration*1000)]"
    )
    assert info[:3] == [True, False, 1]
    return info[-1]


def fixture(html, meta):
    """Только контроль цепочки заметок на технической тишине без личных кодов владельца."""
    ex = json.loads(json.dumps(meta))
    raw = bytes(46530 * 32)
    w = wav(raw)
    blob = flac(w)
    ex["copies"] = {
        "T01-B": dict(
            ex["copies"]["T01-B"],
            version="TECH-local-only",
            wav=sha(w),
            pcm=sha(raw),
            flac=sha(blob),
        )
    }
    ex["cards"] = {"T01-B": ex["cards"]["T01-B"]}
    ex.update(short=[], more=[], history={}, probe={})
    text = html.decode()
    prefix = text.split('id="meta">')[0]
    tail = text.split('id="sounds">')[1].split("</script>", 1)[1]
    test = (
        prefix
        + 'id="meta">'
        + inline(ex)
        + '</script><script type="application/json" id="sounds">'
        + inline({"T01-B": base64.b64encode(blob).decode()})
        + "</script>"
        + tail.replace(sha(canonical(meta)), sha(canonical(ex)))
    )
    return test.encode(), ex


def notes_test(br, html, meta, errors):
    test, ex = fixture(html, meta)
    page = isolated(br, test, errors)
    assert ready(page, "T01-B") == 46530
    page.fill("#comment", "TECH, проверка №1")
    for q in ex["cards"]["T01-B"]["questions"]:
        page.click(f'[data-q="{q}"][data-choice="uncertain"]')
    page.check("#listenAll")
    expect(page.locator("#count")).to_contain_text("1 из 1")
    expect(page.locator("#saved")).to_contain_text("Сохранено")
    page.reload()
    ready(page, "T01-B")
    expect(page.locator("#comment")).to_have_value("TECH, проверка №1")
    expect(page.locator("#listenAll")).to_be_checked()
    with page.expect_download() as downloaded:
        page.click("#save")
    raw = downloaded.value.path().read_bytes()
    assert check_export(raw, ex)["complete_notes"] == 1
    try:
        check_export(raw, meta)
    except ValueError:
        pass
    else:
        raise AssertionError("Смешаны реальные и технические данные")
    page.fill("#comment", "TECH, проверка №2")

    def put(blob):
        page.set_input_files(
            "#json", dict(name="check.json", mimeType="application/json", buffer=blob)
        )

    put(raw.replace(b"TECH,", b"TECH-"))
    expect(page.locator("#message")).to_contain_text("отменён")
    obj = json.loads(raw)
    obj["payload"]["entries"]["T01-B"]["version"] = "TECH-other"
    obj["sha256"] = sha(canonical(obj["payload"]))
    put(canonical(obj))
    expect(page.locator("#message")).to_contain_text("Другая запись")
    put(raw)
    page.click("#cancel")
    expect(page.locator("#comment")).to_have_value("TECH, проверка №2")
    put(raw)
    page.click("#apply")
    expect(page.locator("#comment")).to_have_value("TECH, проверка №1")
    page.context.close()
    page = isolated(br, test, errors)
    ready(page, "T01-B")
    expect(page.locator("#comment")).to_have_value("")
    put(raw)
    expect(page.locator("#comment")).to_have_value("TECH, проверка №1")
    page.context.close()


def run(html, meta, more):
    failures = []
    verified = {}
    with sync_playwright() as pw:
        br = pw.chromium.launch(executable_path=which("chromium"))
        version = br.version
        page = isolated(br, html, failures)
        verified["T01-B"] = ready(page, "T01-B")
        for width in (320, 390, 768, 1024, 1366):
            page.set_viewport_size(dict(width=width, height=890))
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (
                width
            )
        page.select_option("#rate", ".8")
        page.click("#spot")
        page.wait_for_function(
            "()=>!document.querySelector('audio').paused && document.querySelector('audio').currentTime>41.08"
        )
        assert page.locator("audio").evaluate("a=>a.playbackRate") == 0.8
        page.wait_for_function("()=>document.querySelector('audio').paused")
        assert abs(page.locator("audio").evaluate("a=>a.currentTime") - 43.95) < 0.1
        page.click("#vA")
        verified["T01"] = ready(page, "T01")
        expect(page.locator("#comment")).to_be_disabled()
        page.click("#context")
        page.wait_for_function("()=>document.querySelector('audio').currentTime>32.05")
        assert page.locator("audio").evaluate("a=>a.currentTime") < 35
        page.click("#vB")
        ready(page, "T01-B")
        page.click("#whole")
        page.wait_for_function(
            "()=>!document.querySelector('audio').paused && document.querySelector('audio').currentTime>.08"
        )
        assert page.locator("audio").evaluate("a=>a.currentTime") < 2
        page.click("#play")
        expect(page.locator("#listenAll")).not_to_be_checked()
        with page.expect_download() as download:
            page.click("#audioFile")
        assert sha(download.value.path().read_bytes()) == meta["copies"]["T01-B"]["wav"]
        for mode, keys in (
            ("past", ["T00", "T01"]),
            ("short", meta["short"]),
            ("more", meta["more"]),
        ):
            page.select_option("#scope", mode)
            if mode == "more":
                expect(page.locator("#integrity")).to_contain_text("недоступно")
                expect(page.locator("#listenAll")).to_be_disabled()
                page.set_input_files(
                    "#files",
                    dict(
                        name="Wave6.dlm",
                        mimeType="application/octet-stream",
                        buffer=more,
                    ),
                )
            for i, k in enumerate(keys):
                if i:
                    page.click(f'[data-key="{k}"]')
                verified[k] = ready(page, k)
        assert verified == {k: r["duration"] for k, r in meta["copies"].items()}
        assert page.evaluate("localStorage.length") == 0
        page.context.close()
        notes_test(br, html, meta, failures)
        assert not failures, failures
        br.close()
    return dict(
        browser=version,
        delivery="memory route, no network",
        tracks=len(verified),
        total_ms=sum(verified.values()),
        wav_download=True,
        widths=[320, 390, 768, 1024, 1366],
        technical_note_tests=True,
        history_changes=0,
        real_notes_entered=0,
        errors=failures,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--folder", type=Path, default=AREA / "delivery")
    args = p.parse_args()
    base = args.folder
    if (base / "Review.html").is_file():
        html = (base / "Review.html").read_bytes()
        meta = json.loads((base / "QUEUE.json").read_bytes())
        more = (base / "Wave6.dlm").read_bytes()
    else:
        with (
            ZipFile(base / "Owner-Pilot.zip") as a,
            ZipFile(base / "Owner-Plus6.zip") as b,
        ):
            html = a.read("Review.html")
            meta = json.loads(a.read("QUEUE.json"))
            more = b.read("Wave6.dlm")
    print(json.dumps(run(html, meta, more), ensure_ascii=False))
