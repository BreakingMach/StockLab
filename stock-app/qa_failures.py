"""Offline browser regression. Run python qa_failures.py with Playwright and Chrome installed."""
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

from tests.test_api_ui import _make_test_client
from tests.test_terminal import bars
from app.price_forecast import PriceForecastModel


def main():
    client, _ = _make_test_client()
    prices = bars()
    charts = {s: client.get("/api/chart", params={"symbol": s}).json() for s in ("AAPL", "MSFT")}
    forecasts = {s: PriceForecastModel().predict(prices, s, as_of=prices.index[-1]) for s in charts}
    failures = set()
    pending = []
    errors = []
    calls = []

    def intercept(route):
        url = urlsplit(route.request.url)
        params = parse_qs(url.query)
        if not url.path.startswith("/api/"):
            assert url.hostname == "testserver"
            response = client.get(url.path)
            return route.fulfill(status=response.status_code, body=response.content,
                                 content_type=response.headers["content-type"])
        endpoint = url.path.split("/")[-1]
        symbol = params.get("symbol", [""])[0]
        calls.append((endpoint, symbol, params.get("refresh")))
        if endpoint in failures:
            return route.fulfill(status=503, json={"error": {"code": "symbol_not_found"}})
        if endpoint == "symbols":
            matches = [] if params["q"][0] == "empty" else [
                {"symbol":"MSFT", "name":"Microsoft Corporation", "exchange":"Nasdaq"}]
            return route.fulfill(json={"items":matches})
        if symbol == "SLOW":
            pending.append(route)
            return
        if endpoint == "chart":
            return route.fulfill(json=charts[symbol])
        if endpoint == "price-forecast":
            return route.fulfill(json={"symbol": symbol, "forecast": forecasts[symbol]})
        assert endpoint == "news"
        return route.fulfill(json={"symbol":symbol, "status":"ok", "overall_tone":"neutral",
            "items":[{"title":f"{symbol} report {day}", "sentiment_label":"neutral",
                      "publisher":"Test publisher", "published_at": f"2026-10-{day:02d} 17:15 UTC"}
                     for day in [3,4,6,1,2,5]]})

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width":375,"height":812})
        page.set_default_timeout(5000)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route("**/*", intercept)
        page.goto("http://testserver/")
        find = page.locator
        ticker = find("#symbol-input")
        chart = find("#chart-viewport svg")
        price = find("#price-forecast")
        news = find(".news-item:visible")
        expect(chart).to_be_visible()
        expect(news).to_have_count(5)
        expect(news.first).to_contain_text("AAPL report 6")
        find("#view-news").click()
        expect(news).to_have_count(6)
        expect(news.last).to_contain_text("AAPL report 1")
        find("#view-news").click()
        expect(news).to_have_count(5)

        ticker.fill("empty")
        expect(find("#search-note")).to_contain_text("No matches")
        failures.add("symbols")
        ticker.fill("unavailable")
        expect(find("#search-note")).to_contain_text("Search unavailable")
        failures.clear()
        ticker.fill("micr")
        expect(find("#matches [role=option]")).to_contain_text("Microsoft")
        ticker.press("ArrowDown")
        expect(ticker).to_have_attribute("aria-activedescendant", "equity-0")
        ticker.press("Escape")
        expect(find("#matches")).to_be_hidden()
        ticker.fill("micro")
        expect(find("#matches")).to_be_visible()
        ticker.press("ArrowDown")
        ticker.press("Enter")
        expect(find("#overview")).to_contain_text("MSFT")

        for endpoint, key in [("chart","chart"), ("price-forecast","forecast"), ("news","news")]:
            failures.add(endpoint)
            ticker.fill("AAPL")
            ticker.press("Enter")
            retry = find("[data-retry="+key+"]")
            expect(retry).to_be_visible()
            if key != "chart":
                expect(chart).to_be_visible()
            if key != "forecast":
                expect(price).to_contain_text("AAPL")
            if key != "news":
                expect(news).to_have_count(5)
            assert "symbol_not_found" not in find("body").inner_text()
            failures.clear()
            before = len(calls)
            retry.click()
            expect(retry).to_have_count(0)
            expect(chart).to_be_visible()
            expect(news).to_have_count(5)
            expect(price).to_contain_text("AAPL")
            assert calls[before:] == [(endpoint, "AAPL", ["true"])]

        ticker.fill("SLOW")
        ticker.press("Enter")
        for _ in range(50):
            page.wait_for_timeout(20)
            if len(pending)==3:
                break
        assert len(pending)==3
        ticker.fill("MSFT")
        ticker.press("Enter")
        expect(find("#overview")).to_contain_text("MSFT")
        for route in pending:
            route.fulfill(status=503,json={})
        page.wait_for_timeout(100)
        expect(find("#overview")).to_contain_text("MSFT")
        expect(price).to_contain_text("MSFT")
        expect(news.first).to_contain_text("MSFT")
        assert not errors, errors
        browser.close()
        print("PASS: suggestions, keyboard, news order, expansion, independent retries and late responses")


if __name__ == "__main__":
    main()
