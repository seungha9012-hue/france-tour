import json
import os
import re
import urllib.request
from datetime import datetime, timezone, timedelta
from playwright.sync_api import sync_playwright

EXCLUDE_KEYWORDS = [
    "입장권", "뮤지엄패스", "티켓", "데이투어", "현지투어", "워킹투어",
    "픽업", "샌딩", "유심", "이심", "eSIM", "와이파이", "스냅", "패스권", "교통패스", "셔틀"
]

OTHER_COUNTRIES = [
    "스위스", "이탈리아", "이태리", "영국", "스페인", "독일", "벨기에",
    "네덜란드", "오스트리아", "체코", "포르투갈", "서유럽", "2개국", "3개국", "4개국", "5개국"
]

AIRLINES = [
    "대한항공", "아시아나", "에어프랑스", "티웨이", "트리니티항공", "루프트한자", "터키항공",
    "에미레이트", "카타르항공", "핀에어", "에티하드", "KLM", "네덜란드항공",
    "스위스항공", "폴란드항공", "국적기", "직항"
]

CITIES = [
    "파리", "니스", "몽생미셸", "프로방스", "아비뇽", "리옹", "마르세유", "엑상프로방스",
    "칸", "모나코", "에즈", "옹플뢰르", "지베르니", "베르사유", "스트라스부르", "콜마르",
    "샤모니", "안시", "보르도", "생말로", "아를", "루아르", "생폴드방스", "망통", "레보드프로방스",
    "취리히", "인터라켄", "루체른", "체르마트", "제네바", "로마", "베네치아", "피렌체",
    "밀라노", "런던", "바르셀로나", "마드리드", "브뤼셀", "암스테르담", "프랑크푸르트"
]

AGENCIES = [
    {"name": "하나투어", "url": "https://www.hanatour.com/", "mode": "search", "query": "프랑스 패키지"},
    {"name": "교원투어", "url": "https://www.kyowontour.com/", "mode": "search", "query": "프랑스"},
    {"name": "모두투어", "url": "https://www.modetour.com/search?keyword=%ED%94%84%EB%9E%91%EC%8A%A4", "mode": "direct"},
    {"name": "롯데관광", "url": "https://www.lottetour.com/search/search?keyword=%ED%94%84%EB%9E%91%EC%8A%A4", "mode": "direct"},
    {"name": "한진관광", "url": "https://www.hanjintravel.com/search/searchList.do?searchKeyword=%ED%94%84%EB%9E%91%EC%8A%A4", "mode": "direct"},
    {"name": "참좋은여행", "url": "https://www.verygoodtour.com/Search/SearchList?Keyword=%ED%94%84%EB%9E%91%EC%8A%A4", "mode": "direct"},
    {"name": "내일투어", "url": "https://www.naeiltour.co.kr/search/search_list.asp?keyword=%ED%94%84%EB%9E%91%EC%8A%A4", "mode": "direct"},
]

def fetch_eur_exchange_rate():
    try:
        end_date = datetime.now(timezone(timedelta(hours=9))).date()
        start_date = end_date - timedelta(days=30)
        url = f"https://api.frankfurter.app/{start_date}..{end_date}?from=EUR&to=KRW"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as res:
            data = json.loads(res.read().decode("utf-8"))

        rates = data.get("rates", {})
        history = [{"date": d, "rate": round(v["KRW"], 2)} for d, v in sorted(rates.items()) if "KRW" in v]
        if not history:
            return None

        values = [h["rate"] for h in history]
        current, first = values[-1], values[0]
        high, low = max(values), min(values)
        avg = round(sum(values) / len(values), 2)
        diff = round(current - first, 2)
        diff_pct = round((diff / first) * 100, 2)

        if diff > 10:
            trend = f"한 달 전보다 {abs(diff):,.1f}원({abs(diff_pct)}%) 상승한 강세 흐름입니다."
        elif diff < -10:
            trend = f"한 달 전보다 {abs(diff):,.1f}원({abs(diff_pct)}%) 하락한 약세 흐름입니다."
        else:
            trend = f"한 달간 큰 변동 없이 보합세({diff:+.1f}원)를 유지 중입니다."

        position = "평균보다 높은 구간" if current > avg else "평균보다 낮은(유리한) 구간"
        summary = f"현재 1유로는 {current:,.1f}원이며, {trend} 최근 30일 평균({avg:,.1f}원) 대비 {position}에 있습니다."

        return {
            "current": current, "high": high, "low": low, "avg": avg,
            "diff": diff, "diff_pct": diff_pct, "summary": summary, "history": history
        }
    except Exception as e:
        print(f"환율 수집 오류: {e}")
        return None

def parse_metadata(title, full_text):
    combined = f"{title} {full_text}"
    trip_type = "프랑스 멀티" if any(c in combined for c in OTHER_COUNTRIES) else "프랑스 단독"
    airline = "항공사 미표기"
    for a in AIRLINES:
        if a in combined:
            airline = a
            break
    found_cities = [c for c in CITIES if c in combined]
    if not found_cities:
        found_cities = ["파리/프랑스 주요도시"]
    return trip_type, airline, found_cities[:6]

def extract_detail_url(card, agency_name, base_domain, fallback_url):
    """카드 내부에서 실제 상품 상세 URL을 최대한 정밀하게 추출"""
    # 1. 카드 내 모든 a 태그 중 유효한 상세 링크 탐색
    try:
        links = card.locator("a[href]").all()
        for a in links:
            href = (a.get_attribute("href") or "").strip()
            if not href or href.startswith("#") or href.lower().startswith("javascript"):
                continue
            if href.startswith("http"):
                return href
            if href.startswith("/"):
                return base_domain + href
    except Exception:
        pass

    # 2. HTML 속성/코드에서 상품코드 추출 후 상세 URL 조립
    try:
        html = card.inner_html()
        # 하나투어 상품코드 패턴 (예: pkgCd=EWP200... 또는 EW[A-Z0-9]{6,})
        if agency_name == "하나투어":
            m = re.search(r'(?:pkgCd|goodsCd|prodCd)["\'\s:=]+([A-Z0-9]{6,20})', html)
            if m:
                return f"https://www.hanatour.com/trp/pkg/CHPC0PKG0200M200?pkgCd={m.group(1)}"
            m2 = re.search(r'\b(EW[A-Z][0-9]{3}[A-Z0-9]{0,10})\b', html)
            if m2:
                return f"https://www.hanatour.com/trp/pkg/CHPC0PKG0200M200?pkgCd={m2.group(1)}"
        # 교원투어 상품코드 패턴
        elif agency_name == "교원투어":
            m = re.search(r'(?:goodsCd|pkgCd|code)["\'\s:=]+([A-Z0-9_-]{6,20})', html)
            if m:
                return f"https://www.kyowontour.com/product/detail/{m.group(1)}"
        # 일반 상세 URL 패턴
        m_url = re.search(r'(https?://[^\s"\'<>]+(?:detail|pkg|product|goods)[^\s"\'<>]*)', html)
        if m_url:
            return m_url.group(1)
    except Exception:
        pass

    return fallback_url

def scrape_agency(context, agency):
    name = agency["name"]
    target_url = agency["url"]
    base_domain = "/".join(target_url.split("/")[:3])
    products = []
    page = context.new_page()
    try:
        page.goto(target_url, wait_until="domcontentloaded", timeout=25000)
        page.wait_for_timeout(3000)
        page.keyboard.press("Escape")

        if agency["mode"] == "search":
            search_selectors = [
                "input[title*='검색']", "input[placeholder*='검색']", "input[placeholder*='어디로']",
                "input[id*='search']", "input[name*='search']", "input[name*='keyword']", "input[type='search']"
            ]
            searched = False
            for sel in search_selectors:
                loc = page.locator(sel).first
                if loc.count() > 0 and loc.is_visible():
                    loc.click(timeout=3000)
                    loc.fill(agency["query"])
                    loc.press("Enter")
                    searched = True
                    break
            if not searched:
                print(f"[{name}] 검색창을 찾지 못했습니다.")
                return []
            page.wait_for_timeout(5500)
        else:
            page.wait_for_timeout(5000)
            page.mouse.wheel(0, 800)
            page.wait_for_timeout(2000)

        try:
            pkg_tab = page.locator("a:has-text('패키지'), button:has-text('패키지'), li:has-text('해외패키지')").first
            if pkg_tab.count() > 0 and pkg_tab.is_visible():
                pkg_tab.click(timeout=2000)
                page.wait_for_timeout(3000)
        except Exception:
            pass

        cards = page.locator("li, div[class*='prod'], div[class*='item'], div[class*='card'], article, tr").all()
        seen_titles = set()

        for card in cards:
            try:
                text = card.inner_text().strip()
                if len(text) < 25 or len(text) > 700:
                    continue

                price_match = re.search(r'([1-9][0-9]?,[0-9]{3},[0-9]{3})원?~?', text)
                if not price_match:
                    continue

                price_num = int(price_match.group(1).replace(",", ""))
                if price_num < 1000000 or price_num > 30000000:
                    continue

                lines = [l.strip() for l in text.split('\n') if len(l.strip()) >= 8]
                title = ""
                for line in lines:
                    if any(k in line for k in ["프랑스", "파리", "서유럽", "프로방스", "몽생미셸", "일주", "유럽"]):
                        title = line
                        break
                if not title and lines:
                    title = max(lines, key=len)

                if not title or any(ex in title for ex in EXCLUDE_KEYWORDS):
                    continue
                if title in seen_titles:
                    continue
                seen_titles.add(title)

                full_link = extract_detail_url(card, name, base_domain, page.url)
                trip_type, airline, cities = parse_metadata(title, text)

                products.append({
                    "agency": name,
                    "title": title,
                    "price": f"{price_num:,}원~",
                    "price_num": price_num,
                    "type": trip_type,
                    "airline": airline,
                    "cities": cities,
                    "url": full_link
                })

                if len(products) >= 12:
                    break
            except Exception:
                continue

        print(f"[{name}] 수집 완료: {len(products)}건")
    except Exception as e:
        print(f"[{name}] 오류 발생: {e}")
    finally:
        page.close()

    return products

if __name__ == "__main__":
    kst = timezone(timedelta(hours=9))
    now_str = datetime.now(kst).strftime("%Y-%m-%d %H:%M:%S (KST)")

    old_keys = set()
    if os.path.exists("data.json"):
        try:
            with open("data.json", "r", encoding="utf-8") as f:
                old_data = json.load(f)
                for p in old_data.get("products", []):
                    old_keys.add(f"{p.get('agency')}|{p.get('title')}")
        except Exception:
            pass

    exchange_rate = fetch_eur_exchange_rate()
    all_products = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="ko-KR",
            viewport={"width": 1920, "height": 1080}
        )
        for agency in AGENCIES:
            items = scrape_agency(context, agency)
            for item in items:
                key = f"{item['agency']}|{item['title']}"
                item["is_new"] = (len(old_keys) > 0 and key not in old_keys)
                all_products.append(item)
        browser.close()

    result = {
        "updated_at": now_str,
        "count": len(all_products),
        "exchange_rate": exchange_rate,
        "products": all_products
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"전체 수집 완료: 총 {len(all_products)}건")
