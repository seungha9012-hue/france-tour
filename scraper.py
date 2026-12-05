import json
import re
from datetime import datetime, timezone, timedelta
from playwright.sync_api import sync_playwright

def scrape_hanatour():
    products = []
    # 하나투어 '프랑스' 통합검색 페이지
    url = "https://www.hanatour.com/search/searchList?keyword=%ED%94%84%EB%9E%91%EC%8A%A4"
    
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="ko-KR",
            viewport={"width": 1920, "height": 1080}
        )
        page = context.new_page()
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(6000)  # 동적 상품 로딩 대기

            print("현재 URL:", page.url)
            print("페이지 제목:", page.title())

            # 페이지 내 텍스트에서 상품 카드 탐색 (가격 '원'이 포함된 li 또는 div 블록)
            cards = page.locator("li, div[class*='prod'], div[class*='item']").all()
            seen_titles = set()

            for card in cards:
                try:
                    text = card.inner_text().strip()
                    # 가격 패턴(예: 3,899,000원)이 있고 적당한 길이인 카드만 선별
                    price_match = re.search(r'([0-9]{1,3}(?:,[0-9]{3})+원~?)', text)
                    if not price_match or len(text) > 500 or len(text) < 20:
                        continue

                    lines = [line.strip() for line in text.split('\n') if len(line.strip()) > 8]
                    # 제목으로 추정되는 가장 긴 줄 또는 '프랑스'/'파리'/'유럽' 포함 줄 추출
                    title = ""
                    for line in lines:
                        if any(k in line for k in ["프랑스", "파리", "유럽", "프로방스", "몽생미셸", "일주"]):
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
                        full_link = url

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
