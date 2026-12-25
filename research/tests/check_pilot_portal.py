"""Регрессия измерения и интерфейса TECH-01. Запускать только в отдельном пустом тестовом экземпляре."""

import argparse
from contextlib import contextmanager
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
from shutil import which
import subprocess
import sys
import tempfile
from zipfile import ZipFile

from playwright.sync_api import sync_playwright, expect
from test_portal_flow import Visitor, study, portal_cli, technical_record
from check_expert_web_browser import fits, sign_in, open_task
from portal.transfer import fixture_wav

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from research.annotation.comparison.schema import check as schema_check


def check_hashes(files):
    index = json.loads(files["index.json"])
    assert set(index["files"]) == set(files) - {"index.json"}
    for n, h in index["files"].items():
        assert hashlib.sha256(files[n]).hexdigest() == h


def response_zip(data):
    with ZipFile(BytesIO(data)) as z:
        assert not z.testzip()
        return {k: z.read(k) for k in z.namelist()}


def wait_save(page):
    expect(page.locator("#save-state")).to_contain_text(
        "Черновик сохранён", timeout=6000
    )


def health(origin):
    assert Visitor(origin).ok("/api/health").json() == {
        "ready": True,
        "technical": True,
        "service": "dialoglab-portal",
    }


@contextmanager
def isolated(project, local_socket):
    if project:
        assert re.fullmatch("dl-s2tech-(?:compose-qa|browser-[a-f0-9]{8})", project)
        origin = "http://127.0.0.1:8789"
        health(origin)
        base = ["docker"]
        if local_socket:
            base.append("--host=unix:///var/run/docker.sock")
        parent = Path(__file__).resolve().parents[1] / "annotation/portal"
        base += ["compose", "-p", project, "-f", str(parent / "compose.technical.yaml")]
        assert (
            subprocess.check_output(base + ["port", "app", "8780"], text=True).strip()
            == "127.0.0.1:8789"
        )

        def command(*args):
            return subprocess.check_output(
                base + ["exec", "-T", "app", "python", "-m", *args], text=True
            ).strip()

        meta = json.loads(command("portal.stand", "status"))
        assert (
            meta["enabled"]
            and not meta["coordinator"]
            and meta["duration"] == 8
            and meta["fixture"]
            and not meta["primary_count"]
        )
        yield origin, command("portal.manage", "coordinator", "--code", "TESTCO")
    else:
        with study() as s:
            health(s.origin)
            yield s.origin, portal_cli("coordinator", "--code", "TESTCO")


def profile(pw, folder, width, errors):
    ctx = pw.chromium.launch_persistent_context(
        str(folder.resolve()),
        headless=True,
        executable_path=which("chromium"),
        viewport={"width": width, "height": 875},
        is_mobile=width < 500,
        has_touch=width < 500,
        locale="ru-RU",
    )
    page = ctx.pages[0]
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("dialog", lambda d: d.accept())
    page.set_default_timeout(10000)
    return ctx, page


def exercise(page, width, expert, shots):
    demo = technical_record(expert)
    assert page.locator(".fixture").is_visible()
    assert page.locator(".observation:visible").count() == 1
    assert page.locator(".matrix button").count() == 9
    for px in (320, 390, 768, 1024, 1280, width):
        page.set_viewport_size(dict(width=px, height=875))
        fits(page)
        # Вся видимая плашка должна совпадать с областью нажатия, в том числе у NA и ND.
        assert page.locator("#item-K1 .choice").evaluate_all(
            """labels => labels.length === 6 && labels.every(label => {
                const a = label.getBoundingClientRect();
                const b = label.querySelector('input').getBoundingClientRect();
                return a.width >= 32 && a.height >= 40 &&
                    ['x', 'y', 'width', 'height'].every(k => Math.abs(a[k] - b[k]) < 1);
            })"""
        ), px
    page.click("#clock-box summary")
    page.click("#timer-brief")
    assert page.locator(".form-body").evaluate("a=>a.inert")
    page.click("#timer-work")
    page.locator("#item-K1 summary").click()
    assert page.locator("#item-K1 li").count() == 4
    page.locator("#item-K1 summary").click()
    player = page.locator("#audio")
    expect(player).to_have_js_property("duration", 8)
    assert not player.evaluate("a=>a.muted") and player.evaluate("a=>a.volume") > 0
    page.click("h1")
    page.keyboard.press("Space")
    page.wait_for_function("()=>document.querySelector('audio').currentTime >= .45")
    if width > 500:
        page.keyboard.press("i")
    else:
        page.click("#mark-start")
    page.wait_for_function("()=>document.querySelector('audio').currentTime >= 1.48")
    if width > 500:
        page.keyboard.press("o")
        page.keyboard.press("Enter")
    else:
        page.click("#mark-end")
        page.click("#mark-add")
    assert page.locator("#marks").input_value() == "0"
    page.click("#K1-insert")
    interval = [page.input_value("#K1-" + s) for s in ("start", "end")]
    assert 0.35 < float(interval[0]) < float(interval[1]) < 4
    page.click("#nav-K2")
    assert page.input_value("#K2-start") == "" and not page.input_value("#K2-note")
    page.click("#K2-insert")
    assert interval == [page.input_value("#K2-" + s) for s in ("start", "end")]
    assert page.locator("#item-K2 input:checked").count() == 0 and not page.input_value(
        "#K2-note"
    )
    page.select_option("#role", demo["role"])
    # Заполнение на фоне плеера. Введённые тестовые поля взяты из прежнего сценария TECH.
    page.fill("#K2-note", demo["skills"]["K2"]["note"])
    page.locator("#K2-note").press("9")
    assert page.locator("#item-K2").is_visible()
    page.fill("#K2-note", demo["skills"]["K2"]["note"])
    page.wait_for_function("()=>document.querySelector('audio').ended", timeout=12000)
    wait_save(page)
    page.click("#go-mark")
    page.click("h1")
    page.keyboard.press("Space")
    page.wait_for_function(
        "()=>!document.querySelector('audio').paused && document.querySelector('audio').currentTime>1.3"
    )
    page.keyboard.press("Space")
    expect(player).to_have_js_property("paused", True)
    at = player.evaluate("a=>a.currentTime")
    assert 1.28 < at < 5
    page.click("#nav-K1")
    page.locator("#item-K1 label.choice").filter(
        has_text=re.compile("^" + demo["skills"]["K1"]["value"] + "$")
    ).click()
    page.fill("#K1-note", demo["skills"]["K1"]["note"])
    if shots:
        page.screenshot(path=shots / ("expert-" + str(width) + ".png"), full_page=True)
    page.click("#clock-box summary")
    page.click("#timer-pause")
    expect(page.locator("#timer-pause")).to_contain_text("Продолжить")
    wait_save(page)
    assert page.locator(".form-body").evaluate("a=>a.inert")
    return at, interval


def resume(page, origin, expert, at, interval):
    demo = technical_record(expert)
    page.goto(origin)
    expect(page.locator("[data-task]")).to_contain_text("Черновик")
    open_task(page)
    expect(page.locator("#K1-note")).to_have_value(demo["skills"]["K1"]["note"])
    assert interval == [page.input_value("#K1-" + s) for s in ("start", "end")]
    expect(page.locator("#timer-pause")).to_be_visible()
    page.wait_for_function(
        "v=>Math.abs(document.querySelector('audio').currentTime-v)<0.05", arg=at
    )
    page.click("#timer-pause")
    assert page.locator("#marks").input_value() == "0"
    page.click("#submit-final")
    expect(page.locator("#message")).to_have_class(re.compile("problem"))
    for k, item in demo["skills"].items():
        page.click("#nav-" + k)
        page.locator(f"#item-{k} label.choice").filter(
            has_text=re.compile("^" + item["value"] + "$")
        ).click()
        page.fill("#" + k + "-note", item["note"])
        if k not in ("K1", "K2", "K7", "K8"):
            page.click("#" + k + "-insert")
    page.click("h1")
    page.keyboard.press("9")
    page.select_option("#outcome-select", demo["outcome"]["value"])
    page.fill("#outcome-note", demo["outcome"]["note"])
    page.click("#outcome-insert")
    expect(page.locator("#filled")).to_contain_text("10 из 10")
    page.click("#save-draft")
    wait_save(page)
    with page.expect_response(lambda r: r.url.endswith("/final") and r.ok):
        page.click("#submit-final")
    expect(page.locator("#tasks")).to_contain_text("Отправлено")
    open_task(page)
    expect(page.locator("#role")).to_be_disabled()
    assert page.locator("#submit-final").count() == 0
    fits(page)


def download(page, selector):
    with page.expect_download() as downloaded:
        page.locator(selector).click()
    return response_zip(downloaded.value.path().read_bytes())


def run(project, local_socket, method, shots):
    errors = []
    with (
        isolated(project, local_socket) as (origin, token),
        tempfile.TemporaryDirectory() as tmp,
        sync_playwright() as pw,
    ):
        work = Path(tmp)
        ca, cp = profile(pw, work / "coord", 1170, errors)
        cp.goto(origin)
        cp.fill("#invite-code", token)
        cp.click("#login")
        expect(cp.locator("#expert-code")).to_be_visible()
        assert Visitor(origin).request("/api/login", {"code": token}).status == 401
        invites = {}
        for code in ("E01", "E02"):
            cp.fill("#expert-code", code)
            cp.click("#new-expert")
            expect(cp.locator("#new-invite")).to_be_visible()
            invites[code] = cp.locator("#new-invite").text_content()
            alias = cp.locator("[data-assign]").get_attribute("data-assign")
            cp.select_option("#assign-" + alias, code)
            cp.click("[data-assign]")
            expect(cp.locator("#new-invite")).to_have_count(0)
        assert len(set(invites.values())) == 2
        assert Visitor(origin).request("/audio/" + alias).status == 401
        assert cp.request.get(origin + "/audio/" + alias).status == 403
        assert Visitor(origin).request("/api/admin/timing").status == 401
        for code, width in [("E01", 1280), ("E02", 390)]:
            ctx, p = profile(pw, work / code, width, errors)
            sign_in(p, origin, invites[code])
            open_task(p)
            task = origin + "/api/tasks/" + alias
            assert p.request.get(origin + "/api/admin/timing").status == 403
            assert p.request.get(origin + "/api/admin/cases/" + alias).status == 403
            own = p.request.get(task).json()
            assert own["record"] is None and own["workspace"] is None
            assert all(
                s not in json.dumps(own)
                for s in [
                    "TECH-01",
                    "E02" if code == "E01" else "E01",
                    "transcript",
                    "prediction",
                    "evidence_file",
                    "qc_revision",
                ]
            )
            audio = p.request.get(origin + "/audio/" + alias)
            assert (
                audio.body() == fixture_wav()
                and "no-store" in audio.headers["cache-control"]
            )
            assert (
                p.request.get(
                    origin + "/audio/" + alias, headers={"Range": "bytes=0-43"}
                ).status
                == 206
            )
            at, interval = exercise(p, width, code, shots)
            ctx.close()
            ctx, p = profile(pw, work / code, width, errors)
            resume(p, origin, code, at, interval)
            final = p.request.get(task).json()
            assert final["status"] == "final"
            assert final["workspace"]["timing"]["break_ms"] > 0
            resp = p.request.post(
                task + "/draft",
                headers={
                    "Origin": origin,
                    "X-CSRF": p.request.get(origin + "/api/me").json()["csrf"],
                },
                data={"record": final["record"], "revision": final["revision"]},
            )
            assert resp.status == 409
            ctx.close()
            if code == "E01":
                case = cp.request.get(origin + "/api/admin/cases/" + alias).json()
                assert not case["ready"] and not case["entries"]
                early = response_zip(
                    cp.request.get(origin + "/api/admin/export").body()
                )
                assert all("/primary/" not in n for n in early)
        cp.reload()
        timing = download(cp, "#timing-export")
        for file in ("timing.json", "fixture-timing.json"):
            schema_check("timing", json.loads(timing[file]))
        assert not json.loads(timing["timing.json"])["rows"]
        measured = json.loads(timing["fixture-timing.json"])["rows"]
        assert len(measured) == 2
        for row in measured:
            assert (
                row["initial_ms"]
                and row["replay_ms"]
                and row["form_ms"]
                and row["briefing_ms"]
                and row["break_ms"]
            )
        assert all(r["valid_first_pass"] for r in measured), [
            (x["slot"], x["issues"])
            for x in json.loads(timing["status.json"])["records"]
        ]
        for field in (b"outcome", b"note", b'record"', b"marks", b"role", b"skills"):
            assert field not in timing["fixture-timing.json"]
        cp.click("[data-compare]")
        expect(cp.locator("#main")).to_contain_text("K1, исход")
        before = response_zip(cp.request.get(origin + "/api/admin/export").body())
        check_hashes(before)
        assert before["ml.jsonl"] == before["fixture.jsonl"] == b""
        primaries = {n: b for n, b in before.items() if "/primary/" in n}
        assert len(primaries) == 2
        for name, value in primaries.items():
            raw = json.loads(value)
            assert not ({"workspace", "timing", "marks"} & raw.keys())
            own = raw["records"][alias]
            assert set(own) == {"role", "skills", "outcome", "deal_evidence"}
            assert (
                own["skills"]["K7"]["value"] == "NA"
                and own["skills"]["K8"]["value"] == "ND"
            )
            assert raw["expert"] in name
        cp.select_option("#decision-K1", "1")
        cp.select_option("#decision-outcome", "O1")
        cp.select_option("#decision-method", method)
        cp.fill("#decision-note", "Штатная техническая проверка маршрута без речи.")
        cp.click("#decision-submit")
        expect(cp.get_by_role("button", name="Посмотреть решение")).to_be_visible()
        after = download(cp, 'a[href="/api/admin/export"]')
        check_hashes(after)
        for k, b in before.items():
            if k != "index.json" and k != "fixture.jsonl":
                assert after[k] == b
        decision = json.loads(after[f"calls/{alias}/decision.json"])
        assert decision["method"] == method
        assert (
            not after["ml.jsonl"]
            and json.loads(after["fixture.jsonl"])["technical_fixture"] is True
        )
        cp.click("#logout")
        expect(cp.locator("#login")).to_be_visible()
        ca.close()
        assert not errors, errors
        return dict(
            browser="Chromium",
            backend="Docker" if project else "local fixture",
            method=method,
            profiles_relaunched=2,
            widths=[320, 390, 768, 1024, 1280],
            technical_forms=len(primaries),
            ml_rows=0,
            real_forms=0,
            errors=errors,
            timers=[
                {
                    k: v
                    for k, v in row.items()
                    if k.endswith("_ms") or k == "valid_first_pass"
                }
                for row in measured
            ],
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project")
    p.add_argument("--local-socket", action="store_true")
    p.add_argument(
        "--method", choices=["consensus", "arbitration"], default="consensus"
    )
    p.add_argument("--shots", type=Path)
    opt = p.parse_args()
    print(json.dumps(run(opt.project, opt.local_socket, opt.method, opt.shots)))
