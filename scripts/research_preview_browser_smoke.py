"""Real browser smoke for the isolated research preview, not a hosted-site check."""
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.request import urlopen

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "browser-verification"
URL = "http://127.0.0.1:8501"


def ready(process):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("Streamlit process exited")
        try:
            with urlopen(URL + "/_stcore/health", timeout=2) as response:
                if response.status == 200:
                    return
        except OSError:
            time.sleep(1)
    raise RuntimeError("Streamlit health endpoint not ready")


def inspect(page, label, heading, screenshot):
    expect(page.get_by_role("heading", name=heading, exact=True)).to_be_visible(timeout=120000)
    expect(page.locator('[data-testid="stException"]')).to_have_count(0)
    expect(page.locator('[data-testid="stAlert"]').filter(has=page.locator('[data-testid="stAlertContentError"]'))).to_have_count(0)
    page.screenshot(path=str(OUT / f"{label}-{screenshot}.png"), full_page=False, timeout=30000)


def select_us(page):
    page.get_by_test_id("stRadio").first.get_by_text("미국", exact=True).click(timeout=30000)
    expect(page.get_by_test_id("stRadio").first.get_by_role("radio", name="미국")).to_be_checked(timeout=30000)


def click_link(page, label):
    page.get_by_role("link", name=label, exact=True).click(timeout=120000)


def browser_check(browser, label, viewport):
    context = browser.new_context(viewport=viewport, device_scale_factor=1,
                                  is_mobile=(label == "mobile"), has_touch=(label == "mobile"))
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    # Refuse third-party traffic from the browser in this offline preview.
    page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(URL + "/")
               else route.abort())
    page.goto(URL, wait_until="domcontentloaded", timeout=120000)
    click_link(page, "🔎 투자 종목 발굴 (검증용 미리보기)")
    inspect(page, label, "투자 종목 발굴", "board-kr")
    select_us(page)
    expect(page.get_by_test_id("stMetric").nth(1)).to_contain_text("0", timeout=30000)
    inspect(page, label, "투자 종목 발굴", "board-us")
    click_link(page, "테마별 분석")
    inspect(page, label, "테마별 종목 발굴", "themes-kr")
    select_us(page)
    inspect(page, label, "테마별 종목 발굴", "themes-us")
    click_link(page, "기업 실적 · 뉴스 · 공시 분석")
    inspect(page, label, "기업 종합 분석 · 투자 발굴", "company-kr")
    select_us(page)
    for name in ("연간 실적 조회", "공시 조회", "기업 발표 조회", "뉴스 조회"):
        expect(page.get_by_role("button", name=name, exact=True)).to_be_disabled(timeout=30000)
    inspect(page, label, "기업 종합 분석 · 투자 발굴", "company-us")
    if errors:
        raise RuntimeError("Browser page errors: " + "; ".join(errors)[:1000])
    context.close()
    print(f"{label}: navigation, both markets and disabled live buttons passed")


def main():
    OUT.mkdir(exist_ok=True)
    env = dict(os.environ, ENABLE_RESEARCH_LIVE_PROVIDERS="0")
    for name in ("OPENDART_API_KEY", "SEC_USER_AGENT", "REVIEWED_VALUATION_PATH"):
        env.pop(name, None)
    with (OUT / "streamlit.log").open("w", encoding="utf-8") as log:
        process = subprocess.Popen([sys.executable, "-m", "streamlit", "run", "app.py",
            "--server.headless=true", "--server.address=127.0.0.1", "--server.port=8501",
            "--browser.gatherUsageStats=false"], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            ready(process)
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                browser_check(browser, "desktop", {"width": 1440, "height": 900})
                browser_check(browser, "mobile", {"width": 390, "height": 844})
                browser.close()
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == "__main__":
    main()
