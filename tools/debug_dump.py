import asyncio, json, os, re
from playwright.async_api import async_playwright

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"

async def dump(browser, name, url, extra_wait=3500, html=False):
    ctx = await browser.new_context(user_agent=UA, locale="ko-KR", viewport={"width": 1920, "height": 1080})
    page = await ctx.new_page()
    try:
        await page.goto(url, wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_timeout(extra_wait)
        for _ in range(4):
            await page.mouse.wheel(0, 3000); await page.wait_for_timeout(600)
        txt = await page.evaluate("() => document.body.innerText")
        with open(f"debug/{name}.txt", "w", encoding="utf-8") as f:
            f.write(url + "\n\n" + txt)
        if html:
            with open(f"debug/{name}.html", "w", encoding="utf-8") as f:
                f.write(await page.content())
        print("OK", name, len(txt))
    except Exception as e:
        print("ERR", name, e)
    finally:
        await ctx.close()

async def main():
    os.makedirs("debug", exist_ok=True)
    data = json.load(open("data.json", encoding="utf-8"))["products"]
    picks = {}
    for p in data:
        ag = p["agency"]
        if any(x in p["url"] for x in ("search", "Search")):
            continue
        lst = picks.setdefault(ag, [])
        # prefer airline-missing items
        if len(lst) < 2 and (p["airline"] == "항공사 미표기" or ag in ("모두투어", "교원투어", "한진관광")):
            lst.append(p["url"])
    for ag, urls in picks.items():
        if not urls:
            urls = [p["url"] for p in data if p["agency"] == ag][:1]
    async with async_playwright() as pw:
        b = await pw.chromium.launch(headless=True)
        for ag, urls in picks.items():
            for i, u in enumerate(urls):
                await dump(b, f"{ag}_{i}", u)
        await dump(b, "ybtour_search", "https://pkg.ybtour.co.kr/search/searchPdt.yb?query=%ED%94%84%EB%9E%91%EC%8A%A4", html=True)
        await b.close()

asyncio.run(main())
