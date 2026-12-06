import json
import os
import re
import urllib.request
from urllib.parse import urlparse, parse_qs, unquote
from datetime import datetime, timezone, timedelta
from playwright.sync_api import sync_playwright

EXCLUDE_KEYWORDS = [
    "입장권", "뮤지엄패스", "티켓", "데이투어", "현지투어", "워킹투어",
    "픽업", "샌딩", "유심", "이심", "eSIM", "와이파이", "스냅", "패스권",
    "교통패스", "셔틀", "출발일자 기준", "최저 금액", "최고 금액", "검색결과",
    "회원만", "적립", "마일리지", "쿠폰할인"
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
    "밀라노", "런던", "바르셀로나", "마드리드", "브뤼셀", "암스테르담", "프랑크푸르트", "산티아고"
]

AGENCIES = [
    {
        "name": "하나투어",
        "url": "https://www.hanatour.com/all-search?page={page}&tab=package&keyword=%ED%94%84%EB%9E%91%EC%8A%A4&pageSize=20",
        "mode": "paged",
        "max_pages": 10
    },
    {
        "name": "모두투어",
        "url": "https://www.modetour.com/main-page/search-result?ty=o&dm=p&an=%ED%94%84%EB%9E%91%EC%8A%A4&akn=321&tn=0&sf=2026-12-11&st=2027-11-11&f.sp=SEL&f.tn=%ED%8C%A8%ED%82%A4%EC%A7%80",
        "mode": "scroll",
        "max_scrolls": 10
    },
    {
        "name": "롯데관광",
        "url": "https://lottetour.com/search?calenderKwd=&selectKey=KEY&category=globalpackage&subcategory=&searchDate=&pageNum={page}&pageSize=20&minprice=&maxprice=&topmenutype=Y&kwd=%ED%94%84%EB%9E%91%EC%8A%A4&startPrice=&endPrice=&subkwd=&subdatekwd=",
        "mode": "paged",
        "max_pages": 10
    },
    {
        "name": "한진관광",
        "url": "https://www.hanjintravel.com/dp/search/searchList?keyword=%ED%94%84%EB%9E%91%EC%8A%A4&type",
        "mode": "scroll",
        "max_scrolls": 10
    },
    {
        "name": "참좋은여행",
        "url": "https://www.verygoodtour.com/Search/SearchList?OrderBy=4&BaseOrderBy=4&MenuCode=&SearchTitle=&depdate=&Keyword=%ED%94%84%EB%9E%91%EC%8A%A4#orderby=4&CfmYN=&depdate=&weekday=&day=&price=&airlineType=&pageIndex={page}&branchCodes=&type=",
        "mode": "paged",
        "max_pages": 10
    },
    {
        "name": "교원투어",
        "url": "https://www.kyowontour.com/display/search?text=%ED%94%84%EB%9E%91%EC%8A%A4",
        "mode": "scroll",
        "max_scrolls": 10
    },
    {
        "name": "내일투어",
        "url": "https://www.naeiltour.co.kr/tour/search/search_list.asp",
        "mode": "search",
        "query": "프랑스",
        "max_scrolls": 10
    },
    {
        "name": "노랑풍선",
        "url": "https://pkg.ybtour.co.kr/search/searchPdt.yb?query=%ED%94%84%EB%9E%91%EC%8A%A4",
        "mode": "scroll",
        "max_scrolls": 10
    },
    {
        "name": "혜초여행",
        "url": "https://www.hyecho.com/search/search?searchText=%ED%94%84%EB%9E%91%EC%8A%A4",
        "mode": "scroll",
        "max_scrolls": 6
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

def parse_hotel_grade(text):
    t = text or ""
    if re.search(r'5\s*성|특급|특1급|럭셔리\s*호텔|5성급', t):
        return "5성급/특급"
    if re.search(r'4\s*성|전일정\s*4성|일급|1급|4성급', t):
        return "4성급"
    if re.search(r'3\s*성|이급|2급|3성급', t):
        return "3성급"
    if re.search(r'알베르게|산장|롯지|파라도르', t):
        return "산장/알베르게"
    return "등급 미표기"

def normalize_date(raw_date, url="", text=""):
    candidates = [raw_date or "", text or ""]
    for src in candidates:
        m = re.search(r'(202[6-9])[.\-/]([01]?\d)[.\-/]([0-3]?\d)', src)
        if m:
            return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
        m2 = re.search(r'\b(2[6-9])[.\-/]([01]?\d)[.\-/]([0-3]?\d)\b', src)
        if m2:
            return f"20{m2.group(1)}-{int(m2.group(2)):02d}-{int(m2.group(3)):02d}"

    if url:
        m3 = re.search(r'(?:pkgCd|ProCode|evtCd|evCd|tourCode)=[A-Z0-9_-]*?(2[6-9])(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])', url)
        if m3:
            return f"20{m3.group(1)}-{m3.group(2)}-{m3.group(3)}"
        m4 = re.search(r'(202[6-9])(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])', url)
        if m4:
            return f"{m4.group(1)}-{m4.group(2)}-{m4.group(3)}"

    if raw_date:
        m5 = re.search(r'([01]?\d)[.\-/]([0-3]?\d)', raw_date)
        if m5:
            mm, dd = int(m5.group(1)), int(m5.group(2))
            if 1 <= mm <= 12 and 1 <= dd <= 31:
                now = datetime.now(timezone(timedelta(hours=9)))
                yr = now.year if (mm, dd) >= (now.month, now.day) else now.year + 1
                return f"{yr}-{mm:02d}-{dd:02d}"
    return ""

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
    hotel_grade = parse_hotel_grade(combined)
    return trip_type, airline, found_cities[:6], hotel_grade

def is_valid_title(line):
    if len(line) < 10:
        return False
    if line.startswith("#"):
        return False
    if len(re.findall(r'[가-힣]', line)) < 3:
        return False
    if re.fullmatch(r'[\d,\s원~]+', line):
        return False
    if any(ex in line for ex in EXCLUDE_KEYWORDS):
        return False
    return True

def is_bad_href(href):
    if not href:
        return True
    hl = href.strip().lower()
    if hl.startswith("#") or hl.startswith("javascript"):
        return True
    if re.search(r'\.(jpg|jpeg|png|gif|webp|svg|ico)(\?|$)', hl):
        return True
    return False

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

            if agency_name == "참좋은여행":
                for k, v in obj.items():
                    kl = k.lower().replace("_", "")
                    vs = str(v).strip() if isinstance(v, str) else ""
                    if vs and kl in ("procode", "evcd", "eventcode") and "-" in vs:
                        return f"https://www.verygoodtour.com/Product/PackageDetail?ProCode={vs}&PriceSeq=0"
                for k, v in obj.items():
                    kl = k.lower().replace("_", "")
                    vs = str(v).strip() if isinstance(v, str) else ""
                    if vs and kl in ("pkgcode", "goodscode", "mastercode", "mstcode"):
                        return f"https://www.verygoodtour.com/Product/PackageMaster?MasterCode={vs}"

            for k, v in obj.items():
                if isinstance(v, str) and v.startswith("http") and not is_bad_href(v) and any(w in k.lower() for w in ("url", "link", "href")):
                    return v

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

def collect_modetour_events_from_json(obj, out_list):
    if isinstance(obj, dict):
        pnum = ""
        for k in ("pNum", "productNo", "goodsNo", "prodNo", "pkgNo", "id"):
            v = obj.get(k)
            if isinstance(v, (str, int)):
                vs = str(v).strip()
                if vs.isdigit() and len(vs) >= 6:
                    pnum = vs
                    break
        if pnum:
            title = (
                obj.get("productName") or obj.get("pName") or obj.get("goodsName")
                or obj.get("title") or obj.get("name") or ""
            )
            price_raw = (
                obj.get("sellingPrice") or obj.get("adultPrice") or obj.get("salePrice")
                or obj.get("price") or obj.get("minPrice") or 0
            )
            try:
                price_num = int(re.sub(r'[^0-9]', '', str(price_raw)))
            except Exception:
                price_num = 0
            dep_raw = str(
                obj.get("departureDate") or obj.get("depDate") or obj.get("startDate")
                or obj.get("startDt") or obj.get("depDt") or ""
            )
            dep_digits = re.sub(r'[^0-9]', '', dep_raw)
            depart_date = f"{dep_digits[:4]}-{dep_digits[4:6]}-{dep_digits[6:8]}" if len(dep_digits) >= 8 else ""
            airline_raw = str(
                obj.get("airlineName") or obj.get("airName") or obj.get("carrierName") or ""
            )
            if title and 1000000 <= price_num <= 30000000:
                out_list.append({
                    "pnum": pnum,
                    "title": str(title).strip(),
                    "price_num": price_num,
                    "depart_date": depart_date,
                    "airline_raw": airline_raw,
                    "url": f"https://www.modetour.com/package/{pnum}"
                })
        for v in obj.values():
            collect_modetour_events_from_json(v, out_list)
    elif isinstance(obj, list):
        for item in obj:
            collect_modetour_events_from_json(item, out_list)

def extract_modetour(page, api_jsons, seen):
    products = []
    btns = page.locator("button:has-text('상품 상세 보기'), a:has-text('상품 상세 보기')").all()

    for _ in range(len(btns)):
        try:
            btn = page.locator("button:has-text('상품 상세 보기'), a:has-text('상품 상세 보기')").first
            if btn.count() == 0 or not btn.is_visible():
                break
            prev_len = len(api_jsons)
            btn.scroll_into_view_if_needed()
            btn.click(force=True)
            page.wait_for_timeout(1800)

            new_jsons = api_jsons[prev_len:]
            ev_items = []
            for data in new_jsons:
                collect_modetour_events_from_json(data, ev_items)

            for ev in ev_items:
                key = ev["pnum"]
                if key in seen or any(ex in ev["title"] for ex in EXCLUDE_KEYWORDS):
                    continue
                seen.add(key)
                trip_type, airline, cities, hotel_grade = parse_metadata(ev["title"], f"{ev['title']} {ev['airline_raw']}")
                products.append({
                    "agency": "모두투어",
                    "title": ev["title"],
                    "price": f"{ev['price_num']:,}원~",
                    "price_num": ev["price_num"],
                    "depart_date": normalize_date(ev["depart_date"], ev["url"]),
                    "type": trip_type,
                    "airline": airline,
                    "hotel_grade": hotel_grade,
                    "cities": cities,
                    "url": ev["url"]
                })

            close_btn = page.locator("button:has-text('상품 상세 닫기'), a:has-text('상품 상세 닫기')").first
            if close_btn.count() > 0 and close_btn.is_visible():
                close_btn.click(force=True)
                page.wait_for_timeout(400)
        except Exception:
            continue

    if not products:
        ev_items = []
        for data in api_jsons:
            collect_modetour_events_from_json(data, ev_items)
        for ev in ev_items:
            if ev["pnum"] in seen or any(ex in ev["title"] for ex in EXCLUDE_KEYWORDS):
                continue
            seen.add(ev["pnum"])
            trip_type, airline, cities, hotel_grade = parse_metadata(ev["title"], f"{ev['title']} {ev['airline_raw']}")
            products.append({
                "agency": "모두투어",
                "title": ev["title"],
                "price": f"{ev['price_num']:,}원~",
                "price_num": ev["price_num"],
                "depart_date": normalize_date(ev["depart_date"], ev["url"]),
                "type": trip_type,
                "airline": airline,
                "hotel_grade": hotel_grade,
                "cities": cities,
                "url": ev["url"]
            })

    return products

def collect_kyowon_from_json(obj, out_list):
    if isinstance(obj, dict):
        tcode = ""
        for k, v in obj.items():
            if isinstance(v, str) and re.match(r'^[A-Z]{2,4}[0-9]{6,}[A-Z0-9]*$', v.strip()):
                if any(w in k.lower() for w in ("tour", "code", "cd", "goods", "prod")):
                    tcode = v.strip()
                    break
        if tcode:
            title = ""
            for k, v in obj.items():
                if isinstance(v, str) and len(v.strip()) >= 8 and any(w in k.lower() for w in ("name", "title", "nm")):
                    title = v.strip()
                    break
            price_num = 0
            for k, v in obj.items():
                if any(w in k.lower() for w in ("price", "amt", "prc", "cost")):
                    try:
                        cand = int(re.sub(r'[^0-9]', '', str(v)))
                        if 1000000 <= cand <= 30000000:
                            price_num = cand
                            break
                    except Exception:
                        pass
            dep_raw = ""
            for k, v in obj.items():
                if any(w in k.lower() for w in ("dep", "start", "date", "dt")) and isinstance(v, (str, int)):
                    ds = re.sub(r'[^0-9]', '', str(v))
                    if len(ds) >= 8 and ds.startswith("202"):
                        dep_raw = f"{ds[:4]}-{ds[4:6]}-{ds[6:8]}"
                        break
            if title and price_num >= 1000000:
                out_list.append({
                    "tcode": tcode,
                    "title": title,
                    "price_num": price_num,
                    "depart_date": dep_raw,
                    "url": f"https://www.kyowontour.com/goods/goodsEventDetail?tourCode={tcode}&menuCode=&brandId=0"
                })
        for v in obj.values():
            collect_kyowon_from_json(v, out_list)
    elif isinstance(obj, list):
        for item in obj:
            collect_kyowon_from_json(item, out_list)

def extract_kyowontour(page, api_jsons, seen):
    """교원투어 전용: '출발일 선택' 버튼을 직접 클릭 -> DOM(data-tour-code) 및 클릭 직후 JSON 동시 추출"""
    products = []
    toggle_btns = page.locator("button:has-text('출발일 선택'), a:has-text('출발일 선택')").all()
    print(f"[교원투어 디버그] 출발일 선택 버튼 수: {len(toggle_btns)}")

    for idx in range(min(len(toggle_btns), 25)):
        try:
            btn = page.locator("button:has-text('출발일 선택'), a:has-text('출발일 선택')").nth(idx)
            if not btn.is_visible():
                continue
            prev_json_len = len(api_jsons)
            btn.scroll_into_view_if_needed()
            btn.click(force=True)
            page.wait_for_timeout(1800)

            # 1) 클릭 직후 들어온 JSON에서 tourCode 추출
            new_ev = []
            for data in api_jsons[prev_json_len:]:
                collect_kyowon_from_json(data, new_ev)
            for ev in new_ev:
                if ev["tcode"] in seen or any(ex in ev["title"] for ex in EXCLUDE_KEYWORDS):
                    continue
                seen.add(ev["tcode"])
                trip_type, airline, cities, hotel_grade = parse_metadata(ev["title"], ev["title"])
                products.append({
                    "agency": "교원투어",
                    "title": ev["title"],
                    "price": f"{ev['price_num']:,}원~",
                    "price_num": ev["price_num"],
                    "depart_date": normalize_date(ev["depart_date"], ev["url"]),
                    "type": trip_type,
                    "airline": airline,
                    "hotel_grade": hotel_grade,
                    "cities": cities,
                    "url": ev["url"]
                })

            # 2) DOM에 열린 button.btn-view-schedule-detail / [data-tour-code] 직접 추출
            detail_els = page.locator("button.btn-view-schedule-detail:visible, [data-tour-code]:visible").all()
            for el in detail_els:
                try:
                    tcode = (el.get_attribute("data-tour-code") or "").strip()
                    if not tcode or tcode in seen:
                        continue
                    row_box = el.locator("xpath=ancestor::*[self::li or contains(@class,'dtl-list') or contains(@class,'item')][1]")
                    rtxt = row_box.inner_text().strip() if row_box.count() > 0 else el.inner_text().strip()
                    pm = re.search(r'([1-9][0-9]?,[0-9]{3},[0-9]{3})', rtxt)
                    if not pm:
                        continue
                    pnum = int(pm.group(1).replace(",", ""))
                    if pnum < 1000000 or pnum > 30000000:
                        continue
                    lines = [l.strip() for l in rtxt.split('\n') if is_valid_title(l.strip())]
                    title = lines[0] if lines else ""
                    if not title or any(ex in title for ex in EXCLUDE_KEYWORDS):
                        continue
                    full_link = f"https://www.kyowontour.com/goods/goodsEventDetail?tourCode={tcode}&menuCode=&brandId=0"
                    dep_date = normalize_date("", full_link, rtxt)
                    seen.add(tcode)
                    trip_type, airline, cities, hotel_grade = parse_metadata(title, rtxt)
                    products.append({
                        "agency": "교원투어",
                        "title": title,
                        "price": f"{pnum:,}원~",
                        "price_num": pnum,
                        "depart_date": dep_date,
                        "type": trip_type,
                        "airline": airline,
                        "hotel_grade": hotel_grade,
                        "cities": cities,
                        "url": full_link
                    })
                except Exception:
                    continue

            # 닫기
            try:
                btn.click(force=True)
                page.wait_for_timeout(300)
            except Exception:
                pass
        except Exception:
            continue

    if not products:
        ev_items = []
        for data in api_jsons:
            collect_kyowon_from_json(data, ev_items)
        for ev in ev_items:
            if ev["tcode"] in seen or any(ex in ev["title"] for ex in EXCLUDE_KEYWORDS):
                continue
            seen.add(ev["tcode"])
            trip_type, airline, cities, hotel_grade = parse_metadata(ev["title"], ev["title"])
            products.append({
                "agency": "교원투어",
                "title": ev["title"],
                "price": f"{ev['price_num']:,}원~",
                "price_num": ev["price_num"],
                "depart_date": normalize_date(ev["depart_date"], ev["url"]),
                "type": trip_type,
                "airline": airline,
                "hotel_grade": hotel_grade,
                "cities": cities,
                "url": ev["url"]
            })

    return products

def extract_hanjintravel(context, page, seen):
    products = []
    items = page.locator("div.product-list > div.product-item").all()
    detail_page = context.new_page()

    try:
        detail_page.goto(page.url, wait_until="domcontentloaded", timeout=30000)
        detail_page.wait_for_timeout(3500)
        for _ in range(5):
            detail_page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            detail_page.wait_for_timeout(1000)

        for c_idx, card in enumerate(items):
            try:
                master_title = card.locator(".product-box__title").first.inner_text().strip() if card.locator(".product-box__title").count() > 0 else ""
                toggle_btn = card.locator("button.btn-more, button:has-text('상품 상세 보기')").first
                is_already_open = "is-active" in (card.get_attribute("class") or "")
                if not is_already_open and toggle_btn.count() > 0:
                    toggle_btn.scroll_into_view_if_needed()
                    toggle_btn.click(force=True)
                    page.wait_for_timeout(1500)

                ev_items = card.locator(".product-event__item").all()
                for e_idx, ev in enumerate(ev_items):
                    try:
                        ev_txt = ev.inner_text().strip()
                        title = ev.locator(".product-event__title").first.inner_text().strip() if ev.locator(".product-event__title").count() > 0 else master_title
                        price_txt = ev.locator(".product-event__price-current").first.inner_text().strip() if ev.locator(".product-event__price-current").count() > 0 else ev_txt
                        pm = re.search(r'([1-9][0-9]?,[0-9]{3},[0-9]{3})', price_txt)
                        if not pm or not title or any(ex in title for ex in EXCLUDE_KEYWORDS):
                            continue
                        pnum = int(pm.group(1).replace(",", ""))
                        if pnum < 1000000 or pnum > 30000000:
                            continue

                        full_link = page.url
                        try:
                            if "searchList" not in detail_page.url:
                                detail_page.goto(page.url, wait_until="domcontentloaded", timeout=25000)
                                detail_page.wait_for_timeout(2500)
                                for _ in range(3):
                                    detail_page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                                    detail_page.wait_for_timeout(800)

                            c_loc = detail_page.locator("div.product-list > div.product-item").nth(c_idx)
                            if c_loc.count() > 0:
                                c_loc.scroll_into_view_if_needed()
                                t_loc = c_loc.locator("button.btn-more, button:has-text('상품 상세 보기')").first
                                if t_loc.count() > 0 and "is-active" not in (c_loc.get_attribute("class") or ""):
                                    t_loc.scroll_into_view_if_needed()
                                    t_loc.click(force=True)
                                    detail_page.wait_for_timeout(1500)

                                b_loc = c_loc.locator(".product-event__item").nth(e_idx).locator("button[data-button-link-label='일정 자세히보기'], button:has-text('일정 자세히보기')").first
                                if b_loc.count() > 0:
                                    b_loc.scroll_into_view_if_needed()
                                    before_pages = len(context.pages)
                                    before_url = detail_page.url
                                    b_loc.click(force=True)
                                    for _ in range(15):
                                        detail_page.wait_for_timeout(400)
                                        if len(context.pages) > before_pages:
                                            new_tab = context.pages[-1]
                                            new_tab.wait_for_load_state("domcontentloaded", timeout=6000)
                                            full_link = new_tab.url
                                            new_tab.close()
                                            break
                                        if detail_page.url != before_url:
                                            full_link = detail_page.url
                                            detail_page.go_back(wait_until="domcontentloaded", timeout=15000)
                                            detail_page.wait_for_timeout(1500)
                                            break
                        except Exception:
                            pass

                        dep_date = normalize_date("", full_link, ev_txt)
                        key = f"{title}|{dep_date}|{pnum}|{full_link}"
                        if key in seen:
                            continue
                        seen.add(key)
                        trip_type, airline, cities, hotel_grade = parse_metadata(title, ev_txt)
                        products.append({
                            "agency": "한진관광",
                            "title": title,
                            "price": f"{pnum:,}원~",
                            "price_num": pnum,
                            "depart_date": dep_date,
                            "type": trip_type,
                            "airline": airline,
                            "hotel_grade": hotel_grade,
                            "cities": cities,
                            "url": full_link
                        })
                    except Exception:
                        continue

                if not is_already_open and toggle_btn.count() > 0:
                    try:
                        toggle_btn.click(force=True)
                        page.wait_for_timeout(300)
                    except Exception:
                        pass
            except Exception:
                continue
    finally:
        detail_page.close()

    return products

def decode_ybtour_href(raw_href):
    if not raw_href:
        return ""
    h = raw_href.strip()
    if "returnUrl=" in h:
        try:
            parsed = urlparse(h if h.startswith("http") else "https://pkg.ybtour.co.kr" + h)
            qs = parse_qs(parsed.query)
            if "returnUrl" in qs and qs["returnUrl"]:
                decoded = unquote(qs["returnUrl"][0]).strip()
                if decoded.startswith("http"):
                    return decoded
        except Exception:
            pass
        m = re.search(r'returnUrl=([^&]+)', h)
        if m:
            decoded = unquote(m.group(1)).strip()
            if decoded.startswith("http"):
                return decoded
    if is_bad_href(h):
        return ""
    return h if h.startswith("http") else "https://pkg.ybtour.co.kr" + h

def extract_ybtour(page, seen):
    products = []
    btns = page.locator("ul#prdtList button.btn_day, button.btn_day").all()

    for idx in range(len(btns)):
        try:
            btn = page.locator("ul#prdtList button.btn_day, button.btn_day").nth(idx)
            if not btn.is_visible():
                continue
            btn.scroll_into_view_if_needed()
            btn.click(force=True)
            page.wait_for_timeout(1600)

            rows = page.locator("tbody#prtdEventList tr").all()
            for row in rows:
                try:
                    a_loc = row.locator("td.pdt_name a[href]").first
                    if a_loc.count() == 0:
                        continue
                    raw_href = (a_loc.get_attribute("href") or "").strip()
                    full_link = decode_ybtour_href(raw_href)
                    if not full_link or is_bad_href(full_link):
                        continue

                    title = a_loc.inner_text().strip()
                    if not title or any(ex in title for ex in EXCLUDE_KEYWORDS):
                        continue

                    rtxt = row.inner_text().strip()
                    price_txt = row.locator("td.price").first.inner_text().strip() if row.locator("td.price").count() > 0 else rtxt
                    pm = re.search(r'([1-9][0-9]?,[0-9]{3},[0-9]{3})', price_txt)
                    if not pm:
                        continue
                    pnum = int(pm.group(1).replace(",", ""))
                    if pnum < 1000000 or pnum > 30000000:
                        continue

                    dep_date = normalize_date("", full_link, rtxt)
                    key = f"{full_link}|{dep_date}|{pnum}"
                    if key in seen:
                        continue
                    seen.add(key)

                    trip_type, airline, cities, hotel_grade = parse_metadata(title, rtxt)
                    products.append({
                        "agency": "노랑풍선",
                        "title": title,
                        "price": f"{pnum:,}원~",
                        "price_num": pnum,
                        "depart_date": dep_date,
                        "type": trip_type,
                        "airline": airline,
                        "hotel_grade": hotel_grade,
                        "cities": cities,
                        "url": full_link
                    })
                except Exception:
                    continue

            close_btn = page.locator("div.popup_wrap:visible button[class*='close' i], div.popup_wrap:visible a[class*='close' i], .popup_top button").first
            if close_btn.count() > 0 and close_btn.is_visible():
                close_btn.click(force=True)
            else:
                page.keyboard.press("Escape")
            page.wait_for_timeout(400)
        except Exception:
            page.keyboard.press("Escape")
            continue

    return products

def collect_hyecho_from_json(obj, out_list):
    if isinstance(obj, dict):
        gseq = obj.get("goodSeq") or obj.get("goodsSeq") or obj.get("GOOD_SEQ")
        eseq = obj.get("eventSeq") or obj.get("EVENT_SEQ") or ""
        if gseq:
            title = str(
                obj.get("goodNm") or obj.get("goodsNm") or obj.get("GOOD_NM")
                or obj.get("eventNm") or obj.get("title") or obj.get("name") or ""
            ).strip()
            price_num = 0
            for k, v in obj.items():
                if any(w in k.lower() for w in ("price", "amt", "prc", "cost", "fare")):
                    try:
                        cand = int(re.sub(r'[^0-9]', '', str(v)))
                        if 500000 <= cand <= 30000000:
                            price_num = cand
                            break
                    except Exception:
                        pass
            dep_raw = ""
            for k, v in obj.items():
                if any(w in k.lower() for w in ("dep", "start", "dt", "date", "ymd")) and isinstance(v, (str, int)):
                    ds = re.sub(r'[^0-9]', '', str(v))
                    if len(ds) >= 8 and ds.startswith("202"):
                        dep_raw = f"{ds[:4]}-{ds[4:6]}-{ds[6:8]}"
                        break
            if title and price_num >= 500000:
                url = f"https://www.hyecho.com/goods/goods_view?goodSeq={gseq}"
                if eseq:
                    url += f"&eventSeq={eseq}"
                out_list.append({
                    "title": title,
                    "price_num": price_num,
                    "depart_date": dep_raw,
                    "url": url
                })
        for v in obj.values():
            collect_hyecho_from_json(v, out_list)
    elif isinstance(obj, list):
        for item in obj:
            collect_hyecho_from_json(item, out_list)

def extract_hyecho(page, api_jsons, seen):
    """혜초여행 전용: calendarPop 요소 직접 클릭 -> #other_day_popup 수집 + JSON 보조"""
    products = []
    try:
        page.wait_for_selector("a[onclick*='calendarPop']", timeout=10000)
    except Exception:
        pass

    cards = page.locator("a[onclick*='calendarPop']").all()
    print(f"[혜초여행 디버그] calendarPop 카드 수: {len(cards)}")

    for idx in range(len(cards)):
        try:
            card = page.locator("a[onclick*='calendarPop']").nth(idx)
            onclick_attr = (card.get_attribute("onclick") or "").strip()
            om = re.search(r"calendarPop\('(\d+)'\s*,\s*'(\d{8})'\)", onclick_attr)
            good_seq = om.group(1) if om else ""
            raw_ymd = om.group(2) if om else ""
            fallback_date = f"{raw_ymd[:4]}-{raw_ymd[4:6]}-{raw_ymd[6:8]}" if len(raw_ymd) == 8 else ""

            master_title = ""
            img_loc = card.locator("img[alt]").first
            if img_loc.count() > 0:
                master_title = (img_loc.get_attribute("alt") or "").strip()
            card_txt = card.inner_text().strip()
            if not master_title:
                lines = [l.strip() for l in card_txt.split('\n') if is_valid_title(l.strip())]
                master_title = lines[0] if lines else ""

            master_pm = re.search(r'([1-9][0-9]?,[0-9]{3},[0-9]{3})', card_txt)
            master_price = int(master_pm.group(1).replace(",", "")) if master_pm else 0

            card.scroll_into_view_if_needed()
            card.click(force=True)
            try:
                page.wait_for_selector("#other_day_popup a[href*='goods_view']", timeout=5000)
            except Exception:
                page.wait_for_timeout(1500)

            ev_lis = page.locator("#other_day_popup ul.date_block_box_list > li").all()
            sub_added = 0
            for li in ev_lis:
                try:
                    a_loc = li.locator("a[href*='goods_view']").first
                    if a_loc.count() == 0:
                        continue
                    href = (a_loc.get_attribute("href") or "").strip()
                    if is_bad_href(href):
                        continue
                    full_link = href if href.startswith("http") else "https://www.hyecho.com" + href

                    date_txt = li.locator("p.date_block_title").first.inner_text().strip() if li.locator("p.date_block_title").count() > 0 else ""
                    dep_date = normalize_date(date_txt, full_link, li.inner_text()) or fallback_date

                    title = li.locator("p.date_name_para").first.inner_text().strip() if li.locator("p.date_name_para").count() > 0 else master_title
                    if not title or any(ex in title for ex in EXCLUDE_KEYWORDS):
                        continue

                    ltxt = li.inner_text().strip()
                    pm = re.search(r'([1-9][0-9]?,[0-9]{3},[0-9]{3})', ltxt)
                    pnum = int(pm.group(1).replace(",", "")) if pm else master_price
                    if pnum < 500000 or pnum > 30000000:
                        continue

                    key = f"{full_link}|{dep_date}|{pnum}"
                    if key in seen:
                        continue
                    seen.add(key)

                    trip_type, airline, cities, hotel_grade = parse_metadata(title, f"{card_txt} {ltxt}")
                    products.append({
                        "agency": "혜초여행",
                        "title": title,
                        "price": f"{pnum:,}원~",
                        "price_num": pnum,
                        "depart_date": dep_date,
                        "type": trip_type,
                        "airline": airline,
                        "hotel_grade": hotel_grade,
                        "cities": cities,
                        "url": full_link
                    })
                    sub_added += 1
                except Exception:
                    continue

            if sub_added == 0 and master_title and master_price >= 500000 and good_seq:
                fallback_url = f"https://www.hyecho.com/goods/goods_view?goodSeq={good_seq}"
                key = f"{fallback_url}|{fallback_date}|{master_price}"
                if key not in seen and not any(ex in master_title for ex in EXCLUDE_KEYWORDS):
                    seen.add(key)
                    trip_type, airline, cities, hotel_grade = parse_metadata(master_title, card_txt)
                    products.append({
                        "agency": "혜초여행",
                        "title": master_title,
                        "price": f"{master_price:,}원~",
                        "price_num": master_price,
                        "depart_date": fallback_date,
                        "type": trip_type,
                        "airline": airline,
                        "hotel_grade": hotel_grade,
                        "cities": cities,
                        "url": fallback_url
                    })

            close_btn = page.locator("#other_day_popup a.btn_popup_close").first
            if close_btn.count() > 0 and close_btn.is_visible():
                close_btn.click(force=True)
            else:
                page.keyboard.press("Escape")
            page.wait_for_timeout(400)
        except Exception:
            page.keyboard.press("Escape")
            continue

    if not products:
        ev_items = []
        for data in api_jsons:
            collect_hyecho_from_json(data, ev_items)
        for ev in ev_items:
            key = f"{ev['url']}|{ev['depart_date']}|{ev['price_num']}"
            if key in seen or any(ex in ev["title"] for ex in EXCLUDE_KEYWORDS):
                continue
            seen.add(key)
            trip_type, airline, cities, hotel_grade = parse_metadata(ev["title"], ev["title"])
            products.append({
                "agency": "혜초여행",
                "title": ev["title"],
                "price": f"{ev['price_num']:,}원~",
                "price_num": ev["price_num"],
                "depart_date": normalize_date(ev["depart_date"], ev["url"]),
                "type": trip_type,
                "airline": airline,
                "hotel_grade": hotel_grade,
                "cities": cities,
                "url": ev["url"]
            })

    return products

def extract_lottetour(context, page, base_domain, seen):
    products = []
    masters = []
    items = page.locator("li:has(a[href*='evtList'])").all()

    for li in items:
        try:
            a = li.locator("a[href*='evtList']").first
            href = (a.get_attribute("href") or "").strip()
            if not href:
                continue
            full_link = href if href.startswith("http") else base_domain + href
            full_text = li.inner_text().strip()
            price_match = re.search(r'([1-9][0-9]?,[0-9]{3},[0-9]{3})', full_text)
            if not price_match:
                continue
            price_num = int(price_match.group(1).replace(",", ""))
            if price_num < 1000000 or price_num > 30000000:
                continue
            title = li.locator("dt").first.inner_text().strip() if li.locator("dt").count() > 0 else ""
            if not title:
                lines = [l.strip() for l in full_text.split('\n') if is_valid_title(l.strip())]
                title = max(lines, key=len) if lines else ""
            if not title or any(ex in title for ex in EXCLUDE_KEYWORDS):
                continue
            masters.append((full_link, title, price_num, full_text))
        except Exception:
            continue

    detail_page = context.new_page()
    try:
        for m_url, m_title, m_price, m_text in masters:
            sub_found = 0
            try:
                detail_page.goto(m_url, wait_until="domcontentloaded", timeout=25000)
                detail_page.wait_for_timeout(2500)
                rows = detail_page.locator("table tbody tr").all()
                for row in rows:
                    try:
                        rtxt = row.inner_text().strip()
                        pm = re.search(r'([1-9][0-9]?,[0-9]{3},[0-9]{3})\s*원', rtxt)
                        dm = re.search(r'([0-9]{2}/[0-9]{2})\s*\([월화수목금토일]\)', rtxt)
                        if not pm or not dm:
                            continue
                        pnum = int(pm.group(1).replace(",", ""))
                        if pnum < 1000000 or pnum > 30000000:
                            continue
                        lines = [l.strip() for l in rtxt.split('\n') if is_valid_title(l.strip())]
                        sub_title = max(lines, key=len) if lines else m_title

                        sub_link = m_url
                        a_loc = row.locator("a[href]").first
                        if a_loc.count() > 0:
                            shref = (a_loc.get_attribute("href") or "").strip()
                            if not is_bad_href(shref):
                                sub_link = shref if shref.startswith("http") else base_domain + shref

                        dep_date = normalize_date(dm.group(1), sub_link, rtxt)
                        key = f"{sub_title}|{dep_date}|{pnum}"
                        if key in seen:
                            continue
                        seen.add(key)
                        trip_type, airline, cities, hotel_grade = parse_metadata(sub_title, rtxt)
                        products.append({
                            "agency": "롯데관광",
                            "title": sub_title,
                            "price": f"{pnum:,}원~",
                            "price_num": pnum,
                            "depart_date": dep_date,
                            "type": trip_type,
                            "airline": airline,
                            "hotel_grade": hotel_grade,
                            "cities": cities,
                            "url": sub_link
                        })
                        sub_found += 1
                    except Exception:
                        continue
            except Exception:
                pass

            if sub_found == 0 and m_title not in seen:
                seen.add(m_title)
                trip_type, airline, cities, hotel_grade = parse_metadata(m_title, m_text)
                products.append({
                    "agency": "롯데관광",
                    "title": m_title,
                    "price": f"{m_price:,}원~",
                    "price_num": m_price,
                    "depart_date": normalize_date("", m_url, m_text),
                    "type": trip_type,
                    "airline": airline,
                    "hotel_grade": hotel_grade,
                    "cities": cities,
                    "url": m_url
                })
    finally:
        detail_page.close()

    return products

def extract_detail_url(card, title, agency_name, base_domain, fallback_url, api_jsons):
    nt = norm(title)
    norm_keys = [k for k in [nt[:10], nt[3:13], nt[-10:]] if len(k) >= 6]
    if norm_keys and agency_name in ("하나투어", "참좋은여행"):
        for data in api_jsons:
            found = find_code_in_json(data, norm_keys, agency_name)
            if found:
                return found

    try:
        anc = card.locator("xpath=ancestor-or-self::a[@href]").first
        if anc.count() > 0:
            href = (anc.get_attribute("href") or "").strip()
            if not is_bad_href(href):
                return href if href.startswith("http") else base_domain + href
    except Exception:
        pass

    try:
        links = card.locator("a[href]").all()
        for a in links:
            href = (a.get_attribute("href") or "").strip()
            if is_bad_href(href):
                continue
            return href if href.startswith("http") else base_domain + href
    except Exception:
        pass

    try:
        html = card.inner_html()
        if agency_name == "참좋은여행":
            m = re.search(r'([A-Z]{2,4}[0-9]{3,5}-[0-9]{6}[A-Z0-9]{2,4})', html)
            if m:
                return f"https://www.verygoodtour.com/Product/PackageDetail?ProCode={m.group(1)}&PriceSeq=0"
    except Exception:
        pass

    return fallback_url

def extract_generic(page, name, base_domain, api_jsons, seen):
    products = []
    selector = "li, div[class*='prod'], div[class*='item'], div[class*='card'], div[class*='goods'], div[class*='pdt'], article, tr"
    cards = page.locator(selector).all()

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

            title = ""
            if name == "하나투어":
                t_loc = card.locator("strong.item_title, .item_title, strong.tit").first
                if t_loc.count() > 0:
                    cand = t_loc.inner_text().strip()
                    if is_valid_title(cand):
                        title = cand

            if not title:
                lines = [l.strip() for l in text.split('\n') if is_valid_title(l.strip())]
                if not lines:
                    continue
                for line in lines:
                    if any(k in line for k in ["프랑스", "파리", "서유럽", "프로방스", "몽생미셸", "일주", "유럽", "남프랑스"]):
                        title = line
                        break
                if not title:
                    title = max(lines, key=len)

            if title in seen:
                continue
            seen.add(title)

            full_link = extract_detail_url(card, title, name, base_domain, page.url, api_jsons)
            dep_date = normalize_date("", full_link, text)
            trip_type, airline, cities, hotel_grade = parse_metadata(title, text)

            products.append({
                "agency": name,
                "title": title,
                "price": f"{price_num:,}원~",
                "price_num": price_num,
                "depart_date": dep_date,
                "type": trip_type,
                "airline": airline,
                "hotel_grade": hotel_grade,
                "cities": cities,
                "url": full_link
            })
        except Exception:
            continue
    return products

def scrape_agency(context, agency):
    name = agency["name"]
    mode = agency.get("mode", "direct")
    base_domain = "/".join(agency["url"].split("/")[:3])
    products = []
    seen = set()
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
        if mode == "paged":
            max_pages = agency.get("max_pages", 10)
            for p_num in range(1, max_pages + 1):
                target_url = agency["url"].format(page=p_num)
                page.goto(target_url, wait_until="domcontentloaded", timeout=35000)
                page.wait_for_timeout(4500)
                if p_num == 1:
                    page.keyboard.press("Escape")
                page.mouse.wheel(0, 1500)
                page.wait_for_timeout(2000)

                if name == "롯데관광":
                    page_items = extract_lottetour(context, page, base_domain, seen)
                else:
                    page_items = extract_generic(page, name, base_domain, api_jsons, seen)

                if not page_items:
                    break
                products.extend(page_items)
        else:
            page.goto(agency["url"], wait_until="domcontentloaded", timeout=35000)
            page.wait_for_timeout(5000)
            page.keyboard.press("Escape")

            if mode == "search":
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
                page.wait_for_timeout(5500)

            max_scrolls = agency.get("max_scrolls", 10)
            prev_height = 0
            for _ in range(max_scrolls):
                curr_height = page.evaluate("document.body.scrollHeight")
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                page.wait_for_timeout(2000)
                if name == "교원투어":
                    has_more = page.locator("#has-more").first
                    if has_more.count() > 0 and (has_more.get_attribute("value") or "").lower() == "false":
                        break
                new_height = page.evaluate("document.body.scrollHeight")
                if new_height == curr_height and new_height == prev_height:
                    break
                prev_height = new_height

            if name == "모두투어":
                products = extract_modetour(page, api_jsons, seen)
            elif name == "교원투어":
                products = extract_kyowontour(page, api_jsons, seen)
            elif name == "한진관광":
                products = extract_hanjintravel(context, page, seen)
            elif name == "노랑풍선":
                products = extract_ybtour(page, seen)
            elif name == "혜초여행":
                products = extract_hyecho(page, api_jsons, seen)
            else:
                products = extract_generic(page, name, base_domain, api_jsons, seen)

        sample_url = products[0]["url"] if products else "없음"
        print(f"[{name}] 수집 완료: {len(products)}건 (JSON: {len(api_jsons)}개) | 샘플URL: {sample_url}")
    except Exception as e:
        print(f"[{name}] 오류 발생: {e}")
    finally:
        page.close()

    return products

def is_within_7_days(first_seen_iso, now_dt):
    try:
        dt = datetime.fromisoformat(first_seen_iso)
        return (now_dt - dt) < timedelta(days=7)
    except Exception:
        return False

if __name__ == "__main__":
    kst = timezone(timedelta(hours=9))
    now_dt = datetime.now(kst)
    now_str = now_dt.strftime("%Y-%m-%d %H:%M:%S (KST)")
    now_iso = now_dt.isoformat()
    expired_iso = (now_dt - timedelta(days=8)).isoformat()

    old_by_agency = {}
    old_items_map = {}
    if os.path.exists("data.json"):
        try:
            with open("data.json", "r", encoding="utf-8") as f:
                old_data = json.load(f)
                for p in old_data.get("products", []):
                    ag = p.get("agency")
                    old_by_agency.setdefault(ag, []).append(p)
                    key = f"{ag}|{p.get('title')}|{p.get('depart_date', '')}"
                    old_items_map[key] = p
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
                    key = f"{name}|{item['title']}|{item.get('depart_date', '')}"
                    if key in old_items_map:
                        prev = old_items_map[key]
                        fs = prev.get("first_seen") or (now_iso if prev.get("is_new") else expired_iso)
                    else:
                        fs = now_iso if len(old_items_map) > 0 else expired_iso
                    item["first_seen"] = fs
                    item["is_new"] = is_within_7_days(fs, now_dt)
                    all_products.append(item)
            elif name in old_by_agency:
                print(f"[{name}] 0건 수집되어 기존 데이터 {len(old_by_agency[name])}건 유지")
                for old_item in old_by_agency[name]:
                    fs = old_item.get("first_seen") or expired_iso
                    old_item["first_seen"] = fs
                    old_item["is_new"] = is_within_7_days(fs, now_dt)
                    if not old_item.get("hotel_grade"):
                        old_item["hotel_grade"] = parse_hotel_grade(old_item.get("title", ""))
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
