import json
import re
from datetime import datetime, timezone, timedelta
from playwright.sync_api import sync_playwright

def scrape_hanatour():
    products = []
    
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="ko-KR",
            viewport={"width": 1920, "height": 1080}
        )
        page = context.new_page()
        try:
            # 1. 하나투어 메인 접속
            page.goto("https://www.hanatour.com/", wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(3000)

            # 2. 검색창 찾아서 '프랑스' 입력 후 엔터
            search_input = page.locator("input[title*='검색'], input[placeholder*='검색'], input[id*='search'], input[type='text']").first
            search_input.click()
            search_input.fill("프랑스")
            search_input.press("Enter")
            
            # 3. 검색 결과 로딩 대기
            page.wait_for_timeout(6000)
            print("이동된 URL:", page.url)

            # 4. 상품 카드 탐색 (가격 '원'이 포함된 블록)
            cards = page.locator("li, div[class*='prod'], div[class*='item'], div[class*='card']").all()
            seen_titles = set()

            for card in cards:
                try:
                    text = card.inner_text().strip()
                    price_match = re.search(r'([0-9]{1,3}(?:,[0-9]{3})+원~?)', text)
                    if not price_match or len(text) > 500 or len(text) < 20:
                        continue

                    lines = [line.strip() for line in text.split('\n') if len(line.strip()) > 8]
                    title = ""
                    for line in lines:
                        if any(k in line for k in ["프랑스", "파리", "유럽", "프로방스", "몽생미셸", "일주", "서유럽"]):
                            title = line
                            break
                    if not title and lines:
                        title = max(lines, key=len)

                    if not title or title in seen_titles:
                        continue
                    seen_titles.add(title)

                    link_el = card.locator("a").first
                    href = link_el.get_attribute("href") if link_el.count() > 0 else ""
                    if href and not href.startswith("http") and not href.startswith("javascript"):
                        full_link = f"https://www.hanatour.com{href}"
                    elif href and href.startswith("http"):
                        full_link = href
                    else:
                        full_link = page.url

                    products.append({
                        "agency": "하나투어",
                        "title": title,
                        "price": price_match.group(1),
                        "url": full_link
                    })

                    if len(products) >= 15:
                        break
                except Exception:
                    continue

            if len(products) == 0:
                body_preview = page.locator("body").inner_text()[:300].replace("\n", " ")
                print("수집 실패 - 화면 텍스트 미리보기:", body_preview)

        except Exception as e:
            print(f"수집 중 오류 발생: {e}")
        finally:
            browser.close()

    return products

if __name__ == "__main__":
    kst = timezone(timedelta(hours=9))
    now_str = datetime.now(kst).strftime("%Y-%m-%d %H:%M:%S (KST)")
    
    items = scrape_hanatour()
    result = {
        "updated_at": now_str,
        "count": len(items),
        "products": items
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"수집 완료: {len(items)}건")
