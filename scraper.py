import json
from datetime import datetime, timezone, timedelta
from playwright.sync_api import sync_playwright

def scrape_hanatour():
    products = []
    # 하나투어 프랑스 패키지 검색 페이지
    url = "https://www.hanatour.com/trp/pkg/CHPC0PKG0100M200?pkgCd=&rprsProdCtgCd=P&cityCd=PAR"
    
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
        page = browser.new_page()
        try:
            page.goto(url, wait_until="networkidle", timeout=30000)
            page.wait_for_timeout(4000)  # 상품 로딩 대기

            # 상품 카드 탐색 (하나투어 리스트 구조 대응)
            items = page.locator("li:has(.item_title), div.prod_list_box li, .inr.right").all()
            
            for item in items[:15]:  # 최대 15개 수집
                try:
                    title_el = item.locator(".item_title, strong.tit, a.tit").first
                    price_el = item.locator(".price strong, .price, .num").first
                    link_el = item.locator("a").first

                    title = title_el.inner_text().strip() if title_el.count() > 0 else ""
                    price = price_el.inner_text().strip() if price_el.count() > 0 else "가격 문의"
                    href = link_el.get_attribute("href") if link_el.count() > 0 else ""

                    if title and len(title) > 5:
                        full_link = href if href.startswith("http") else f"https://www.hanatour.com{href}"
                        products.append({
                            "agency": "하나투어",
                            "title": title,
                            "price": price,
                            "url": full_link
                        })
                except Exception:
                    continue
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
