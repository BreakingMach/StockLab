"""Manual Chrome release smoke test. Run from stock-app with Playwright installed."""
import argparse
import sys
from pathlib import Path
import threading
import time

import requests
from playwright.sync_api import sync_playwright

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="")
    parser.add_argument("--screenshots", action="store_true")
    args = parser.parse_args()
    url = args.url.rstrip("/")
    if not url:
        import uvicorn
        from app.main import app
        server = uvicorn.Server(uvicorn.Config(app, port=8191, log_level="error"))
        threading.Thread(target=server.run, daemon=True).start()
        for _ in range(200):
            if server.started:
                break
            time.sleep(.05)
        url = "http://127.0.0.1:8191"
    assert requests.get(url+"/health",timeout=90).json()["status"] == "ok"
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width":1440,"height":1050})
        page.set_default_timeout(30000)
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("console",lambda m:errors.append(m.text) if m.type=="error" else None)
        page.on("response",lambda r:print("HTTP",r.status,r.url) if r.status>=400 else None)
        page.goto(url,wait_until="domcontentloaded")
        page.wait_for_selector("#terminal-svg")
        page.wait_for_selector(".estimate-band")
        page.wait_for_selector("#news-panel .news-item, #news-panel [data-retry]")
        print(page.locator("#overview").inner_text(), page.locator("#price-forecast").inner_text()[:140])
        print("News",page.locator("#news-panel").inner_text()[:100])
        assert page.locator("header a").count()==0
        for theme in ("dark","light"):
            if theme=="light":
                page.locator("#theme-toggle").click()
                assert page.locator("html").get_attribute("data-theme")=="light"
            for width in [1440,1024,768,390,375,320]:
                page.set_viewport_size({"width":width,"height":1050 if width>900 else 900})
                page.wait_for_timeout(410)
                extent = page.evaluate("""() => [document.documentElement.scrollWidth, ...Array.from(document.querySelectorAll('body *')).filter(el=>el.getBoundingClientRect().right>innerWidth+1 && el.clientWidth && !el.closest('[hidden]')).slice(0,5).map(e=>e.id||e.tagName)]""")
                print(theme,width,extent)
                assert extent[0] == width and page.locator("#terminal-svg").is_visible()
                if theme=="dark" and width in (390,1440) and args.screenshots:
                    shot = Path(f"terminal-{width}.tmp.jpg")
                    page.screenshot(path=str(shot),type="jpeg",quality=90, full_page=True)
                    shot.replace(f"terminal-{width}.jpg")
        page.emulate_media(reduced_motion="reduce")
        assert page.locator("#submit-btn").evaluate("el=>parseFloat(getComputedStyle(el).transitionDuration)===0")
        page.locator(".line-toggle").first.click()
        page.locator('[data-range="22"]').first.click()
        page.locator("#toggle-ma5").click()
        page.locator(".chart-viewport").first.press("ArrowLeft")
        page.locator("#research-link").click()
        page.wait_for_selector("#breakdown #impacts li")
        print("Audit",page.url,page.evaluate("document.documentElement.scrollWidth"))
        assert page.evaluate("document.documentElement.scrollWidth")==320
        page.locator('a[href^="/?symbol="]').first.click()
        page.wait_for_selector("#terminal-svg")
        for selector,status in [('.line-toggle','true'),('[data-range="22"]','true'),('#toggle-ma5','false')]:
            assert page.locator(selector).first.get_attribute("aria-pressed")==status,selector
        page.locator(".candles-select").first.click()
        page.locator("#symbol-input").fill("NVDA")
        page.wait_for_selector("#matches [role=option]")
        page.keyboard.press("ArrowDown")
        page.keyboard.press("Enter")
        page.wait_for_function("document.querySelector('#overview strong')?.textContent==='NVDA'")
        print("Navigation and search passed",errors)
        browser.close()
    assert not errors,errors

if __name__=="__main__":
    sys.stdout.reconfigure(errors="replace",line_buffering=True)
    main()
