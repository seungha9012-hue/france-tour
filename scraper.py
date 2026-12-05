import json
import os
import re
import urllib.request
from datetime import datetime, timezone, timedelta
from playwright.sync_api import sync_playwright

EXCLUDE_KEYWORDS = [
    "입장권", "뮤지엄패스", "티켓", "데이투어", "현지투어", "워킹투어",
    "픽업", "샌딩", "유심", "이심", "eSIM", "와이파이", "스냅", "패스권",
    "교통패스", "셔틀", "출발일자 기준", "최저 금액", "최고 금액", "검색결과"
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
    "칸느", "모나코", "에즈", "옹플뢰르", "지베르니", "베르사유", "스트라스부르", "콜마르",
    "샤모니", "안시", "보르도", "생말로", "아를", "루아르", "생폴드방스", "망통", "레보드프로방스",
    "취리히", "인터라켄", "루체른", "체르마트", "제네바", "로마", "베네치아", "피렌체",
    "밀라노", "런던", "바르셀로나", "마드리드", "브뤼셀", "암스테르담", "프랑크푸르트"
]

AGENCIES = [
    {
        "name": "하나투어",
        "url": "https://www.hanatour.com/all-search?page=1&tab=package&keyword=%ED%94%84%EB%9E%91%EC%8A%A4&pageSize=20",
        "mode": "direct"
    },
    {
        "name": "모두투어",
        "url": "https://www.modetour.com/main-page/search-result?ty=o&dm=p&an=%ED%94%84%EB%9E%91%EC%8A%A4&akn=321&tn=0&sf=2026-12-11&st=2027-11-11&f.sp=SEL&f.tn=%ED%8C%A8%ED%82%A4%EC%A7%80",
        "mode": "direct"
    },
    {
        "name": "롯데관광",
        "url": "https://lottetour.com/search?calenderKwd=&selectKey=KEY&category=globalpackage&subcategory=&searchDate=&pageNum=1&pageSize=20&minprice=&maxprice=&topmenutype=Y&kwd=%ED%94%84%EB%9E%91%EC%8A%A4&startPrice=&endPrice=&subkwd=&subdatekwd=",
        "mode": "direct"
    },
    {
        "name": "한진관광",
        "url": "https://www.hanjintravel.com/dp/search/searchList?keyword=%ED%94%84%EB%9E%91%EC%8A%A4&type",
        "mode": "direct"
    },
    {
        "name": "참좋은여행",
        "url": "https://www.verygoodtour.com/Search/SearchList?OrderBy=4&BaseOrderBy=4&MenuCode=&SearchTitle=&depdate=&Keyword=%ED%94%84%EB%9E%91%EC%8A%A4#orderby=4&CfmYN=&depdate=&weekday=&day=&price=&airlineType=&pageIndex=1&branchCodes=&type=",
        "mode": "direct"
    },
    {
        "name": "교원투어",
        "url": "https://www.kyowontour.com/display/search?text=%ED%94%84%EB%9E%91%EC%8A%A4",
        "mode": "direct"
    },
    {
        "name": "내일투어",
        "url": "https://www.naeiltour.co.kr/tour/search/search_list.asp",
        "mode": "search",
        "query": "프랑스"
    },
    {
        "name": "노랑풍선",
        "url": "https://pkg.ybtour.co.kr/search/searchPdt.yb?query=%ED%94%84%EB%9E%91%EC%8A%A4",
        "mode": "direct"
    },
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
    cleaned = combined.replace("바티칸", "")
    found_cities = [c for c in CITIES if c in cleaned]
    if re.search(r'(?:^|[\s,/·#])칸(?:[\s,/·#]|$)', cleaned) and "칸느" not in found_cities:
        found_cities.append("칸")
    if not found_cities:
        found_cities = ["파리/프랑스 주요도시"]
    return trip_type, airline, found_cities[:6]

def is_valid_title(line):
    if len(line) < 10:
        return False
    if len(re.findall(r'[가-힣]', line)) < 3:
        return False
    if re.fullmatch(r'[\d,\s원~]+', line):
        return False
    if any(ex in line for ex in EXCLUDE_KEYWORDS):
        return False
    return True

def norm(s):
    return re.sub(r'[^가-힣a-zA-Z0-9]', '', s or '').lower()

def find_code_in_json(obj, norm_keys, agency_name):
    if isinstance(obj, dict):
        matched = False
        for v in obj.values():
            if isinstance(v, str) and len(v) >= 8:
                nv = norm(v)
                if any(nk in nv for nk in norm_keys):
                    matched = True
                    break
        if matched:
            if agency_name == "하나투어":
                code = obj.get("saleProdCd") or obj.get("rprsProdCd") or obj.get("pkgCd")
                if code:
                    return f"https://www.hanatour.com/trp/pkg/CHPC0PKG0200M200?pkgCd={code}"

            for k, v in obj.items():
                if isinstance(v, str) and v.startswith("http") and any(w in k.lower() for w in ("url", "link", "href")):
                    return v

            for k, v in obj.items():
                if not isinstance(v, (str, int)):
                    continue
                kl = k.lower().replace("_", "")
                vs = str(v).strip()
                if not vs or len(vs) < 4:
                    continue
                if agency_name == "모두투어" and kl in ("pnum", "productno", "goodsno", "prodno", "id", "code", "pkgno", "mastercode"):
                    return f"https://www.modetour.com/package/{vs}"
                if agency_name == "참좋은여행" and kl in ("pkgcode", "goodscode", "goodscd", "mastercode", "mstcode", "code", "prodcd", "procode", "pcode", "pkgno", "id"):
                    return f"https://www.verygoodtour.com/Product/PackageMaster?MasterCode={vs}"

        for v in obj.values():
            res = find_code_in_json(v, norm_keys, agency_name)
            if res:
                return res
    elif isinstance(obj, list):
        for item in obj:
            res = find_code_in_json(item, norm_keys, agency_name)
            if res:
                return res
    return None

def extract_detail_url(card, title, agency_name, base_domain, fallback_url, api_jsons):
    try:
        anc = card.locator("xpath=ancestor-or-self::a[@href]").first
        if anc.count() > 0:
            href = (anc.get_attribute("href") or "").strip()
            if href and not href.startswith("#") and not href.lower().startswith("javascript"):
                return href if href.startswith("http") else base_domain + href
    except Exception:
        pass

    try:
        links = card.locator("a[href]").all()
        for a in links:
            href = (a.get_attribute("href") or "").strip()
            if not href or href.startswith("#") or href.lower().startswith("javascript"):
                continue
            return href if href.startswith("http") else base_domain + href
    except Exception:
        pass

    nt = norm(title)
    norm_keys = [k for k in [nt[:10], nt[3:13], nt[-10:]] if len(k) >= 6]
    if norm_keys:
        for data in api_jsons:
            found = find_code_in_json(data, norm_keys, agency_name)
            if found:
                return found

    try:
        html = card.inner_html()
        if agency_name == "참좋은여행":
            m = re.search(r'(?:MasterCode|proCode|pkgCode|goDetail|fnDetail|fnView)[^A-Z0-9]*([A-Z]{2,4}[0-9]{3,7}[A-Z0-9]*)', html, re.I)
            if m:
                return f"https://www.verygoodtour.com/Product/PackageMaster?MasterCode={m.group(1)}"
    except Exception:
        pass

    return fallback_url

def extract_lottetour(page, base_domain):
    """롯데관광 실제 DOM: #globalpackage_list > ul.result_list > li"""
    try:
        more_btn = page.locator("#globalpackage_list a.more").first
        if more_btn.count() > 0 and more_btn.is_visible():
            more_btn.click()
            page.wait_for_timeout(3500)
    except Exception:
        pass

    products = []
    seen = set()
    items = page.locator("#globalpackage_list ul.result_list > li").all()
    for li in items:
        try:
            a = li.locator("a[href]").first
            href = (a.get_attribute("href") or "").strip() if a.count() > 0 else ""
            title = li.locator("dl.txt dt").first.inner_text().strip() if li.locator("dl.txt dt").count() > 0 else ""
            price_txt = li.locator("dl.txt dd.price").first.inner_text().strip() if li.locator("dl.txt dd.price").count() > 0 else li.inner_text()
            full_text = li.inner_text().strip()

            price_match = re.search(r'([1-9][0-9]?,[0-9]{3},[0-9]{3})', price_txt)
            if not price_match:
                continue
            price_num = int(price_match.group(1).replace(",", ""))
            if price_num < 1000000 or price_num > 30000000:
                continue
            if not title or any(ex in title for ex in EXCLUDE_KEYWORDS) or title in seen:
                continue
            seen.add(title)

            full_link = (href if href.startswith("http") else base_domain + href) if href else page.url
            trip_type, airline, cities = parse_metadata(title, full_text)
            products.append({
                "agency": "롯데관광",
                "title": title,
                "price": f"{price_num:,}원~",
                "price_num": price_num,
                "type": trip_type,
                "airline": airline,
                "cities": cities,
                "url": full_link
            })
        except Exception:
            continue
    return products

def extract_kyowontour(page):
    """교원투어 실제 DOM: div.list-item[data-master-id]"""
    products = []
    seen = set()
    items = page.locator("div.list-item[data-master-id]").all()
    for card in items:
        try:
            master_id = (card.get_attribute("data-master-id") or "").strip()
            title = card.locator(".tit").first.inner_text().strip() if card.locator(".tit").count() > 0 else ""
            price_txt = card.locator(".price").first.inner_text().strip() if card.locator(".price").count() > 0 else card.inner_text()
            full_text = card.inner_text().strip()

            price_match = re.search(r'([1-9][0-9]?,[0-9]{3},[0-9]{3})', price_txt)
            if not price_match:
                continue
            price_num = int(price_match.group(1).replace(",", ""))
            if price_num < 1000000 or price_num > 30000000:
                continue
            if not title or any(ex in title for ex in EXCLUDE_KEYWORDS) or title in seen:
                continue
            seen.add(title)

            full_link = f"https://www.kyowontour.com/product/detail/{master_id}" if master_id else page.url
            trip_type, airline, cities = parse_metadata(title, full_text)
            products.append({
                "agency": "교원투어",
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
    return products

def extract_hanjintravel(page):
    """한진관광 실제 DOM: div.product-item"""
    products = []
    seen = set()
    items = page.locator("div.product-list > div.product-item").all()
    for card in items:
        try:
            title = card.locator(".product-box__title").first.inner_text().strip() if card.locator(".product-box__title").count() > 0 else ""
            price_txt = card.locator(".product-box__price").first.inner_text().strip() if card.locator(".product-box__price").count() > 0 else card.inner_text()
            code_txt = card.locator(".product-code").first.inner_text().strip() if card.locator(".product-code").count() > 0 else ""
            full_text = card.inner_text().strip()

            price_match = re.search(r'([1-9][0-9]?,[0-9]{3},[0-9]{3})', price_txt)
            if not price_match:
                continue
            price_num = int(price_match.group(1).replace(",", ""))
            if price_num < 1000000 or price_num > 30000000:
                continue
            if not title or any(ex in title for ex in EXCLUDE_KEYWORDS) or title in seen:
                continue
            seen.add(title)

            code_match = re.search(r'([A-Z0-9]{6,14})', code_txt)
            if code_match:
                full_link = f"https://www.hanjintravel.com/gd/goods/goodsDetail?goodsCd={code_match.group(1)}"
            else:
                full_link = page.url

            trip_type, airline, cities = parse_metadata(title, full_text)
            products.append({
                "agency": "한진관광",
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
    return products

def scrape_agency(context, agency):
    name = agency["name"]
    target_url = agency["url"]
    base_domain = "/".join(target_url.split("/")[:3])
    products = []
    api_jsons = []
    page = context.new_page()

    def handle_response(res):
        try:
            ct = res.headers.get("content-type", "")
            if "json" in ct and res.status == 200:
                api_jsons.append(res.json())
        except Exception:
            pass

    page.on("response", handle_response)

    try:
        page.goto(target_url, wait_until="domcontentloaded", timeout=35000)
        page.wait_for_timeout(5500)
        page.keyboard.press("Escape")

        if agency.get("mode") == "search":
            search_selectors = [
                "input[name*='keyword' i]", "input[id*='keyword' i]", "input[name*='search' i]",
                "input[placeholder*='검색']", "input[title*='검색']", "input[type='text']"
            ]
            for sel in search_selectors:
                loc = page.locator(sel).first
                if loc.count() > 0 and loc.is_visible():
                    loc.fill(agency["query"], force=True)
                    loc.press("Enter")
                    break
            page.wait_for_timeout(6000)
        else:
            page.wait_for_timeout(3000)

        page.mouse.wheel(0, 1200)
        page.wait_for_timeout(2500)

        if name == "롯데관광":
            products = extract_lottetour(page, base_domain)
        elif name == "교원투어":
            products = extract_kyowontour(page)
        elif name == "한진관광":
            products = extract_hanjintravel(page)
        else:
            selector = "li, div[class*='prod'], div[class*='item'], div[class*='card'], div[class*='goods'], div[class*='pdt'], article, tr"
            cards = page.locator(selector).all()
            seen_titles = set()

            for card in cards:
                try:
                    text = card.inner_text().strip()
                    if len(text) < 30 or len(text) > 2000:
                        continue

                    price_match = re.search(r'([1-9][0-9]?,[0-9]{3},[0-9]{3})\s*원?~?', text)
                    if not price_match:
                        continue

                    price_num = int(price_match.group(1).replace(",", ""))
                    if price_num < 1000000 or price_num > 30000000:
                        continue

                    lines = [l.strip() for l in text.split('\n') if is_valid_title(l.strip())]
                    if not lines:
                        continue

                    title = ""
                    for line in lines:
                        if any(k in line for k in ["프랑스", "파리", "서유럽", "프로방스", "몽생미셸", "일주", "유럽", "남프랑스"]):
                            title = line
                            break
                    if not title:
                        title = max(lines, key=len)

                    if title in seen_titles:
                        continue
                    seen_titles.add(title)

                    full_link = extract_detail_url(card, title, name, base_domain, page.url, api_jsons)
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

        linked_cnt = sum(1 for p in products if p["url"] != page.url)
        print(f"[{name}] 수집 완료: {len(products)}건 (개별링크 성공: {linked_cnt}건 / JSON: {len(api_jsons)}개)")
    except Exception as e:
        print(f"[{name}] 오류 발생: {e}")
    finally:
        page.close()

    return products

if __name__ == "__main__":
    kst = timezone(timedelta(hours=9))
    now_str = datetime.now(kst).strftime("%Y-%m-%d %H:%M:%S (KST)")

    old_by_agency = {}
    old_keys = set()
    if os.path.exists("data.json"):
        try:
            with open("data.json", "r", encoding="utf-8") as f:
                old_data = json.load(f)
                for p in old_data.get("products", []):
                    ag = p.get("agency")
                    old_by_agency.setdefault(ag, []).append(p)
                    old_keys.add(f"{ag}|{p.get('title')}")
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
            name = agency["name"]
            items = scrape_agency(context, agency)
            if len(items) > 0:
                for item in items:
                    key = f"{name}|{item['title']}"
                    item["is_new"] = (len(old_keys) > 0 and key not in old_keys)
                    all_products.append(item)
            elif name in old_by_agency:
                print(f"[{name}] 0건 수집되어 기존 데이터 {len(old_by_agency[name])}건 유지")
                for old_item in old_by_agency[name]:
                    old_item["is_new"] = False
                    all_products.append(old_item)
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
