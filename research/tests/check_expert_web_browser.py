"""Два изолированных профиля Chromium, приватный localhost, фикстура без речи."""

import json
import time
from zipfile import ZipFile
from shutil import which
from playwright.sync_api import expect, sync_playwright
from test_portal_flow import study, portal_cli


def sign_in(page, origin, invite):
    page.goto(origin)
    page.locator("#invite-code").fill(invite)
    page.locator("#login").click()
    expect(page.locator("#tasks [data-task]")).to_have_count(1)


def open_task(page):
    page.locator("#tasks [data-task]").click()
    expect(page.locator("#role")).to_be_visible()


def fits(page):
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def fill(page, expert):
    if page.locator("#display-all").inner_text() == "Все поля":
        page.locator("#display-all").click()
    for i in range(1, 9):
        key = f"K{i}"
        value = {1: "1" if expert == "E01" else "3", 7: "NA", 8: "ND"}.get(i, "2")
        page.locator(f'input[name="{key}"][value="{value}"]').check()
        page.locator(f"#{key}-note").fill("Техническое наблюдение " + expert)
        if value not in {"NA", "ND"}:
            page.locator(f"#{key}-start").fill("0.5")
            page.locator(f"#{key}-end").fill("1.5")
    page.locator("#outcome-select").select_option("O1" if expert == "E01" else "O2")
    page.locator("#outcome-note").fill("Проверка сохранения категории " + expert)
    page.locator("#outcome-start").fill("0.5")
    page.locator("#outcome-end").fill("1.5")


def check():
    with study() as s, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=which("chromium"))
        try:
            coordinator = browser.new_context(
                viewport={"width": 1080, "height": 850}, accept_downloads=True
            )
            cp = coordinator.new_page()
            cp.on("dialog", lambda dialog: dialog.accept())
            cp.goto(s.origin)
            cp.locator("#invite-code").fill(portal_cli("coordinator", "--code", "CO02"))
            cp.locator("#login").click()
            for expert, width in [("E01", 1280), ("E02", 390)]:
                cp.locator("#expert-code").fill(expert)
                cp.locator("#new-expert").click()
                invite = cp.locator("#new-invite")
                expect(invite).to_be_visible()
                invitation = invite.text_content()
                cp.locator("#assign-" + s.call_id).select_option(expert)
                cp.locator("[data-assign]").click()
                expect(cp.locator("#new-invite")).to_have_count(0)
                profile = browser.new_context(
                    viewport={"width": width, "height": 850}, locale="ru-RU"
                )
                try:
                    page = profile.new_page()
                    page.on("dialog", lambda dialog: dialog.accept())
                    sign_in(page, s.origin, invitation)
                    open_task(page)
                    fits(page)
                    player = page.locator("audio")
                    player.evaluate("async a=>{await a.play();}")
                    deadline = time.monotonic() + 6
                    while player.evaluate("a => a.currentTime") <= 0.1:
                        assert time.monotonic() < deadline, (
                            "Не воспроизводится тестовый WAV"
                        )
                        time.sleep(0.05)
                    player.evaluate("a=>{a.pause();a.currentTime=2;}")
                    expect(player).to_have_js_property("currentTime", 2)
                    page.locator("#K1-start-now").click()
                    assert (
                        abs(float(page.locator("#K1-start").input_value()) - 2) < 0.05
                    )
                    page.locator("#role").select_option("first")
                    fill(page, expert)
                    page.locator("#save-draft").click()
                    expect(page.locator("#save-state")).to_contain_text(
                        "Черновик сохранён"
                    )
                    page.close()
                    page = profile.new_page()
                    page.on("dialog", lambda dialog: dialog.accept())
                    page.goto(s.origin)
                    open_task(page)
                    expect(page.locator("#K1-note")).to_have_value(
                        "Техническое наблюдение " + expert
                    )
                    page.locator("#display-all").click()
                    expect(page.locator("#outcome-select")).to_have_value(
                        "O1" if expert == "E01" else "O2"
                    )
                    with page.expect_response(
                        lambda r: r.url.endswith("/final") and r.ok
                    ):
                        page.locator("#submit-final").click()
                    fits(page)
                finally:
                    profile.close()
            case = "/api/admin/cases/" + s.call_id
            result = s.admin.ok(case).json()
            assert (
                result["ready"]
                and len(result["entries"]) == 2
                and set(result["values"]["K1"]) == {"1", "3"}
            )
            cp.reload()
            cp.locator("[data-compare]").click()
            cp.locator("#decision-K1").select_option("2")
            cp.locator("#decision-K1-start").fill("0.5")
            cp.locator("#decision-K1-end").fill("1.5")
            cp.locator("#decision-outcome").select_option("O2")
            cp.locator("#decision-method").select_option("arbitration")
            cp.locator("#decision-note").fill(
                "Технический тест регистрации отдельного решения."
            )
            cp.locator("#decision-submit").click()
            expect(cp.get_by_role("button", name="Посмотреть решение")).to_be_visible()
            with cp.expect_download() as downloaded:
                cp.get_by_role("link", name="Экспорт ответов").click()
            with ZipFile(downloaded.value.path()) as z:
                assert not z.read("ml.jsonl") and not z.testzip()
                row = json.loads(z.read("fixture.jsonl"))
                assert row["targets"]["K1"] == 2 and row["targets"]["outcome"] == "O2"
                assert len([n for n in z.namelist() if "/primary/" in n]) == 2
            coordinator.close()
            print(
                "Chromium: 2 эксперта, 1280 и 390 px, воспроизведение, перемотка и метка времени, черновик после закрытия, 2 раздельные отправки, арбитраж по новому интервалу и скачивание ZIP через панель координатора."
            )
        finally:
            browser.close()


if __name__ == "__main__":
    check()
