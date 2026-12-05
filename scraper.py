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
    """모두투어 '상품 상세 보기' API JSON에서 세부 상품(숫자 pNum) 단위 데이터 추출"""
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
    """모두투어 전용: 각 대표 상품의 '상품 상세 보기'를 눌러 하위 세부 일정 전체 수집"""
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
                trip_type, airline, cities = parse_metadata(ev["title"], f"{ev['title']} {ev['airline_raw']}")
                products.append({
                    "agency": "모두투어",
                    "title": ev["title"],
                    "price": f"{ev['price_num']:,}원~",
                    "price_num": ev["price_num"],
                    "depart_date": ev["depart_date"],
                    "type": trip_type,
                    "airline": airline,
                    "cities": cities,
                    "url": ev["url"]
                })

            if not ev_items:
                sub_cards = page.locator("div:has-text('출발 '):has-text('도착 '), a[href*='/package/']").all()
                for sc in sub_cards:
                    try:
                        stxt = sc.inner_text().strip()
                        if len(stxt) < 30 or len(stxt) > 1200:
                            continue
                        pm = re.search(r'([1-9][0-9]?,[0-9]{3},[0-9]{3})\s*원', stxt)
                        if not pm:
                            continue
                        pnum_price = int(pm.group(1).replace(",", ""))
                        if pnum_price < 1000000 or pnum_price > 30000000:
                            continue
                        lines = [l.strip() for l in stxt.split('\n') if is_valid_title(l.strip())]
                        if not lines:
                            continue
                        title = max(lines, key=len)
                        dm = re.search(r'출발\s*([0-9]{2}-[0-9]{2})', stxt)
                        dep_date = dm.group(1) if dm else ""
                        href = ""
                        a_loc = sc.locator("a[href*='/package/']").first
                        if a_loc.count() > 0:
                            href = (a_loc.get_attribute("href") or "").strip()
                        elif (sc.get_attribute("href") or "").strip():
                            href = (sc.get_attribute("href") or "").strip()
                        full_link = (href if href.startswith("http") else "https://www.modetour.com" + href) if href else page.url
                        key = f"{title}|{dep_date}|{pnum_price}"
                        if key in seen:
                            continue
                        seen.add(key)
                        trip_type, airline, cities = parse_metadata(title, stxt)
                        products.append({
                            "agency": "모두투어",
                            "title": title,
                            "price": f"{pnum_price:,}원~",
                            "price_num": pnum_price,
                            "depart_date": dep_date,
                            "type": trip_type,
                            "airline": airline,
                            "cities": cities,
                            "url": full_link
                        })
                    except Exception:
                        continue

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
            trip_type, airline, cities = parse_metadata(ev["title"], f"{ev['title']} {ev['airline_raw']}")
            products.append({
                "agency": "모두투어",
                "title": ev["title"],
                "price": f"{ev['price_num']:,}원~",
                "price_num": ev["price_num"],
                "depart_date": ev["depart_date"],
                "type": trip_type,
                "airline": airline,
                "cities": cities,
                "url": ev["url"]
            })

    return products

def collect_kyowontour_events_from_json(obj, out_list):
    """교원투어 세부 일정 API JSON에서 tourCode 단위 데이터 추출"""
    if isinstance(obj, dict):
        tour_code = ""
        for k in ("tourCode", "TOUR_CODE", "eventCode", "evCd", "goodsCode"):
            v = obj.get(k)
            if isinstance(v, str) and re.match(r'^[A-Z]{2,4}[0-9]{6,}', v.strip()):
                tour_code = v.strip()
                break
        if tour_code:
            title = (
                obj.get("tourName") or obj.get("goodsName") or obj.get("eventName")
                or obj.get("title") or obj.get("name") or ""
            )
            price_raw = (
                obj.get("adultPrice") or obj.get("salePrice") or obj.get("price")
                or obj.get("minPrice") or obj.get("totPrice") or 0
            )
            try:
                price_num = int(re.sub(r'[^0-9]', '', str(price_raw)))
            except Exception:
                price_num = 0
            dep_raw = str(
                obj.get("depDate") or obj.get("startDate") or obj.get("departureDate")
                or obj.get("startDt") or obj.get("depDt") or ""
            )
            dep_digits = re.sub(r'[^0-9]', '', dep_raw)
            depart_date = f"{dep_digits[:4]}-{dep_digits[4:6]}-{dep_digits[6:8]}" if len(dep_digits) >= 8 else ""
            airline_raw = str(
                obj.get("airlineName") or obj.get("airName") or obj.get("carrierName") or ""
            )
            if title and 1000000 <= price_num <= 30000000:
                out_list.append({
                    "tour_code": tour_code,
                    "title": str(title).strip(),
                    "price_num": price_num,
                    "depart_date": depart_date,
                    "airline_raw": airline_raw,
                    "url": f"https://www.kyowontour.com/goods/goodsEventDetail?tourCode={tour_code}&menuCode=&brandId=0"
                })
        for v in obj.values():
            collect_kyowontour_events_from_json(v, out_list)
    elif isinstance(obj, list):
        for item in obj:
            collect_kyowontour_events_from_json(item, out_list)

def extract_kyowontour(page, api_jsons, seen):
    """교원투어 전용: 각 대표 상품(.dtl-view)을 펼쳐 하위 세부 일정 전체 수집"""
    products = []
    cards = page.locator("div.list-item[data-master-id]").all()

    for card in cards:
        try:
            master_id = (card.get_attribute("data-master-id") or "").strip()
            toggle_btn = card.locator(".dtl-view button, .dtl-view a, .dtl-view").first
            if toggle_btn.count() == 0:
                continue

            prev_len = len(api_jsons)
            toggle_btn.scroll_into_view_if_needed()
            toggle_btn.click(force=True)
            page.wait_for_timeout(1800)

            new_jsons = api_jsons[prev_len:]
            ev_items = []
            for data in new_jsons:
                collect_kyowontour_events_from_json(data, ev_items)

            for ev in ev_items:
                key = ev["tour_code"]
                if key in seen or any(ex in ev["title"] for ex in EXCLUDE_KEYWORDS):
                    continue
                seen.add(key)
                trip_type, airline, cities = parse_metadata(ev["title"], f"{ev['title']} {ev['airline_raw']}")
                products.append({
                    "agency": "교원투어",
                    "title": ev["title"],
                    "price": f"{ev['price_num']:,}원~",
                    "price_num": ev["price_num"],
                    "depart_date": ev["depart_date"],
                    "type": trip_type,
                    "airline": airline,
                    "cities": cities,
                    "url": ev["url"]
                })

            if not ev_items:
                detail_box = card.locator(f"#detail{master_id}") if master_id else card.locator(".dtl-list")
                if detail_box.count() > 0:
                    sub_items = detail_box.locator("li:has-text('상세 일정보기'), div:has-text('상세 일정보기')").all()
                    for sub in sub_items:
                        try:
                            stxt = sub.inner_text().strip()
                            if len(stxt) < 30 or len(stxt) > 1500:
                                continue
                            pm = re.search(r'([1-9][0-9]?,[0-9]{3},[0-9]{3})\s*원', stxt)
                            if not pm:
                                continue
                            pnum = int(pm.group(1).replace(",", ""))
                            if pnum < 1000000 or pnum > 30000000:
                                continue
                            lines = [l.strip() for l in stxt.split('\n') if is_valid_title(l.strip())]
                            if not lines:
                                continue
                            title = max(lines, key=len)
                            dm = re.search(r'([0-9]{2}-[0-9]{2})\s*\([월화수목금토일]\)', stxt)
                            dep_date = dm.group(1) if dm else ""

                            full_link = page.url
                            a_loc = sub.locator("a[href*='goodsEventDetail']").first
                            if a_loc.count() > 0:
                                href = (a_loc.get_attribute("href") or "").strip()
                                if not is_bad_href(href):
                                    full_link = href if href.startswith("http") else "https://www.kyowontour.com" + href
                            if full_link == page.url:
                                m = re.search(r'([A-Z]{2,4}[0-9]{9,}[A-Z0-9]{2,4})', sub.inner_html())
                                if m:
                                    full_link = f"https://www.kyowontour.com/goods/goodsEventDetail?tourCode={m.group(1)}&menuCode=&brandId=0"

                            key = f"{title}|{dep_date}|{pnum}"
                            if key in seen:
                                continue
                            seen.add(key)
                            trip_type, airline, cities = parse_metadata(title, stxt)
                            products.append({
                                "agency": "교원투어",
                                "title": title,
                                "price": f"{pnum:,}원~",
                                "price_num": pnum,
                                "depart_date": dep_date,
                                "type": trip_type,
                                "airline": airline,
                                "cities": cities,
                                "url": full_link
                            })
                        except Exception:
                            continue

            try:
                toggle_btn.click(force=True)
                page.wait_for_timeout(300)
            except Exception:
                pass
        except Exception:
            continue

    return products

def collect_hanjin_events_from_json(obj, default_gds_no, out_list):
    """한진관광 '상품 상세 보기' API JSON에서 행사(evtNo) 단위 데이터 추출"""
    if isinstance(obj, dict):
        evt_no = obj.get("evtNo") or obj.get("eventNo") or obj.get("EVT_NO")
        if isinstance(evt_no, str) and len(evt_no.strip()) >= 8:
            evt_no = evt_no.strip()
            gds_no = str(obj.get("gdsNo") or obj.get("goodsNo") or obj.get("GDS_NO") or default_gds_no or "").strip()
            title = (
                obj.get("evtNm") or obj.get("gdsNm") or obj.get("goodsNm")
                or obj.get("title") or obj.get("name") or ""
            )
            price_raw = (
                obj.get("adtAmt") or obj.get("saleAmt") or obj.get("adtPrice")
                or obj.get("price") or obj.get("totAmt") or 0
            )
            try:
                price_num = int(re.sub(r'[^0-9]', '', str(price_raw)))
            except Exception:
                price_num = 0
            dep_raw = str(
                obj.get("depDt") or obj.get("strtDt") or obj.get("startDt")
                or obj.get("depDate") or obj.get("startDate") or ""
            )
            dep_digits = re.sub(r'[^0-9]', '', dep_raw)
            depart_date = f"{dep_digits[:4]}-{dep_digits[4:6]}-{dep_digits[6:8]}" if len(dep_digits) >= 8 else ""
            airline_raw = str(
                obj.get("airNm") or obj.get("airlineNm") or obj.get("carrierNm") or ""
            )
            if title and 1000000 <= price_num <= 30000000 and gds_no:
                out_list.append({
                    "evt_no": evt_no,
                    "title": str(title).strip(),
                    "price_num": price_num,
                    "depart_date": depart_date,
                    "airline_raw": airline_raw,
                    "url": f"https://www.hanjintravel.com/dp/display/displayDetail?dspCtgNo&gdsNo={gds_no}&evtNo={evt_no}"
                })
        for v in obj.values():
            collect_hanjin_events_from_json(v, default_gds_no, out_list)
    elif isinstance(obj, list):
        for item in obj:
            collect_hanjin_events_from_json(item, default_gds_no, out_list)

def extract_hanjintravel(page, api_jsons, seen):
    """한진관광 전용: 각 대표 상품의 '상품 상세 보기'를 펼쳐 하위 세부 일정 전체 수집"""
    products = []
    items = page.locator("div.product-list > div.product-item").all()

    for card in items:
        try:
            code_txt = card.locator(".product-code").first.inner_text().strip() if card.locator(".product-code").count() > 0 else ""
            code_match = re.search(r'([A-Z0-9]{6,14})', code_txt)
            gds_no = code_match.group(1) if code_match else ""

            toggle_btn = card.locator("button.btn-more").first
            is_already_open = "is-active" in (card.get_attribute("class") or "")
            prev_len = len(api_jsons)

            if not is_already_open and toggle_btn.count() > 0:
                toggle_btn.scroll_into_view_if_needed()
                toggle_btn.click(force=True)
                page.wait_for_timeout(1800)

            new_jsons = api_jsons[prev_len:] if not is_already_open else api_jsons
            ev_items = []
            for data in new_jsons:
                collect_hanjin_events_from_json(data, gds_no, ev_items)

            # 1. JSON에서 세부 일정이 잡힌 경우
            for ev in ev_items:
                key = ev["evt_no"]
                if key in seen or any(ex in ev["title"] for ex in EXCLUDE_KEYWORDS):
                    continue
                seen.add(key)
                trip_type, airline, cities = parse_metadata(ev["title"], f"{ev['title']} {ev['airline_raw']}")
                products.append({
                    "agency": "한진관광",
                    "title": ev["title"],
                    "price": f"{ev['price_num']:,}원~",
                    "price_num": ev["price_num"],
                    "depart_date": ev["depart_date"],
                    "type": trip_type,
                    "airline": airline,
                    "cities": cities,
                    "url": ev["url"]
                })

            # 2. JSON이 비어있으면 펼쳐진 .product-event__item DOM에서 직접 파싱
            if not ev_items:
                sub_items = card.locator(".product-event__item").all()
                for sub in sub_items:
                    try:
                        stxt = sub.inner_text().strip()
                        title = sub.locator(".product-event__title").first.inner_text().strip() if sub.locator(".product-event__title").count() > 0 else ""
                        price_txt = sub.locator(".product-event__price-current").first.inner_text().strip() if sub.locator(".product-event__price-current").count() > 0 else stxt
                        pm = re.search(r'([1-9][0-9]?,[0-9]{3},[0-9]{3})', price_txt)
                        if not pm or not title or any(ex in title for ex in EXCLUDE_KEYWORDS):
                            continue
                        pnum = int(pm.group(1).replace(",", ""))
                        if pnum < 1000000 or pnum > 30000000:
                            continue
                        dm = re.search(r'([0-9]{2}\.[0-9]{2}\.[0-9]{2})', stxt)
                        dep_date = ("20" + dm.group(1).replace(".", "-")) if dm else ""

                        full_link = f"https://www.hanjintravel.com/dp/display/displayDetail?dspCtgNo&gdsNo={gds_no}" if gds_no else page.url
                        m_ev = re.search(r'([A-Z]{2}[0-9]{10,})', sub.inner_html())
                        if m_ev and gds_no:
                            full_link = f"https://www.hanjintravel.com/dp/display/displayDetail?dspCtgNo&gdsNo={gds_no}&evtNo={m_ev.group(1)}"

                        key = f"{title}|{dep_date}|{pnum}"
                        if key in seen:
                            continue
                        seen.add(key)
                        trip_type, airline, cities = parse_metadata(title, stxt)
                        products.append({
                            "agency": "한진관광",
                            "title": title,
                            "price": f"{pnum:,}원~",
                            "price_num": pnum,
                            "depart_date": dep_date,
                            "type": trip_type,
                            "airline": airline,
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

    return products

def collect_ybtour_events_from_json(obj, out_list):
    """노랑풍선 출발일 보기 API JSON에서 행사(evCd) 단위 데이터 추출"""
    if isinstance(obj, dict):
        ev_cd = obj.get("evCd") or obj.get("EV_CD")
        if isinstance(ev_cd, str) and "-" in ev_cd and len(ev_cd) >= 10:
            title = obj.get("evNm") or obj.get("EV_NM") or obj.get("goodNm") or obj.get("pdtNm") or ""
            price_raw = obj.get("adtPrice") or obj.get("ADT_PRICE") or obj.get("salePrice") or obj.get("price") or obj.get("minPrice") or 0
            try:
                price_num = int(re.sub(r'[^0-9]', '', str(price_raw)))
            except Exception:
                price_num = 0
            dep_raw = str(obj.get("startDt") or obj.get("START_DT") or obj.get("depDt") or obj.get("startDay") or "")
            dep_digits = re.sub(r'[^0-9]', '', dep_raw)
            depart_date = f"{dep_digits[:4]}-{dep_digits[4:6]}-{dep_digits[6:8]}" if len(dep_digits) >= 8 else ""
            dsp_sid = obj.get("dspSid") or obj.get("DSP_SID") or "AAAAG02"
            airline_raw = str(obj.get("trffNm") or obj.get("airNm") or obj.get("TRFF_NM") or "")
            if title and 1000000 <= price_num <= 30000000:
                out_list.append({
                    "ev_cd": ev_cd,
                    "title": str(title).strip(),
                    "price_num": price_num,
                    "depart_date": depart_date,
                    "airline_raw": airline_raw,
                    "url": f"https://prdt.ybtour.co.kr/product/detailPackage?menu=PKG&dspSid={dsp_sid}&evCd={ev_cd}"
                })
        for v in obj.values():
            collect_ybtour_events_from_json(v, out_list)
    elif isinstance(obj, list):
        for item in obj:
            collect_ybtour_events_from_json(item, out_list)

def extract_ybtour(page, api_jsons, seen):
    """노랑풍선 전용: 각 대표 상품의 '출발일 보기'를 눌러 세부 일정 전체 수집"""
    products = []
    btns = page.locator("button:has-text('출발일 보기'), a:has-text('출발일 보기')").all()

    for idx in range(len(btns)):
        try:
            btn = page.locator("button:has-text('출발일 보기'), a:has-text('출발일 보기')").nth(idx)
            if not btn.is_visible():
                continue
            prev_len = len(api_jsons)
            btn.scroll_into_view_if_needed()
            btn.click(force=True)
            page.wait_for_timeout(1800)

            new_jsons = api_jsons[prev_len:]
            ev_items = []
            for data in new_jsons:
                collect_ybtour_events_from_json(data, ev_items)

            for ev in ev_items:
                key = ev["ev_cd"]
                if key in seen or any(ex in ev["title"] for ex in EXCLUDE_KEYWORDS):
                    continue
                seen.add(key)
                trip_type, airline, cities = parse_metadata(ev["title"], f"{ev['title']} {ev['airline_raw']}")
                products.append({
                    "agency": "노랑풍선",
                    "title": ev["title"],
                    "price": f"{ev['price_num']:,}원~",
                    "price_num": ev["price_num"],
                    "depart_date": ev["depart_date"],
                    "type": trip_type,
                    "airline": airline,
                    "cities": cities,
                    "url": ev["url"]
                })

            if not ev_items:
                rows = page.locator("a[href*='detailPackage'], tr:has-text('예약가능'), tr:has-text('예약대기')").all()
                for row in rows:
                    try:
                        rtxt = row.inner_text().strip()
                        pm = re.search(r'([1-9][0-9]?,[0-9]{3},[0-9]{3})', rtxt)
                        if not pm:
                            continue
                        pnum = int(pm.group(1).replace(",", ""))
                        if pnum < 1000000 or pnum > 30000000:
                            continue
                        dm = re.search(r'(202[6-8]\.[0-9]{2}\.[0-9]{2})', rtxt)
                        dep_date = dm.group(1).replace(".", "-") if dm else ""
                        lines = [l.strip() for l in rtxt.split('\n') if is_valid_title(l.strip())]
                        if not lines:
                            continue
                        title = max(lines, key=len)
                        href = ""
                        a_loc = row.locator("a[href*='detailPackage']").first
                        if a_loc.count() > 0:
                            href = (a_loc.get_attribute("href") or "").strip()
                        elif (row.get_attribute("href") or "").strip():
                            href = (row.get_attribute("href") or "").strip()
                        if not href:
                            m_ev = re.search(r'([A-Z]{2,4}[0-9]{3,5}-[0-9]{6}[A-Z0-9]{2,4})', row.inner_html())
                            if m_ev:
                                href = f"https://prdt.ybtour.co.kr/product/detailPackage?menu=PKG&dspSid=AAAAG02&evCd={m_ev.group(1)}"
                        full_link = (href if href.startswith("http") else "https://prdt.ybtour.co.kr" + href) if href else page.url
                        key = f"{title}|{dep_date}|{pnum}"
                        if key in seen:
                            continue
                        seen.add(key)
                        trip_type, airline, cities = parse_metadata(title, rtxt)
                        products.append({
                            "agency": "노랑풍선",
                            "title": title,
                            "price": f"{pnum:,}원~",
                            "price_num": pnum,
                            "depart_date": dep_date,
                            "type": trip_type,
                            "airline": airline,
                            "cities": cities,
                            "url": full_link
                        })
                    except Exception:
                        continue

            page.keyboard.press("Escape")
            close_btn = page.locator("button[class*='close' i], a[class*='close' i], .btn_close, .pop_close").first
            if close_btn.count() > 0 and close_btn.is_visible():
                close_btn.click(force=True)
            page.wait_for_timeout(400)
        except Exception:
            page.keyboard.press("Escape")
            continue

    return products

def extract_lottetour(context, page, base_domain, seen):
    """롯데관광 전용: 각 대표 상품(evtList) 페이지에 들어가 날짜별 세부 일정 전체 수집"""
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
                        dep_date = dm.group(1).replace("/", "-")
                        lines = [l.strip() for l in rtxt.split('\n') if is_valid_title(l.strip())]
                        sub_title = max(lines, key=len) if lines else m_title

                        sub_link = m_url
                        a_loc = row.locator("a[href]").first
                        if a_loc.count() > 0:
                            shref = (a_loc.get_attribute("href") or "").strip()
                            if not is_bad_href(shref):
                                sub_link = shref if shref.startswith("http") else base_domain + shref

                        key = f"{sub_title}|{dep_date}|{pnum}"
                        if key in seen:
                            continue
                        seen.add(key)
                        trip_type, airline, cities = parse_metadata(sub_title, rtxt)
                        products.append({
                            "agency": "롯데관광",
                            "title": sub_title,
                            "price": f"{pnum:,}원~",
                            "price_num": pnum,
                            "depart_date": dep_date,
                            "type": trip_type,
                            "airline": airline,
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
                trip_type, airline, cities = parse_metadata(m_title, m_text)
                products.append({
                    "agency": "롯데관광",
                    "title": m_title,
                    "price": f"{m_price:,}원~",
                    "price_num": m_price,
                    "depart_date": "",
                    "type": trip_type,
                    "airline": airline,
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

            if title in seen:
                continue
            seen.add(title)

            full_link = extract_detail_url(card, title, name, base_domain, page.url, api_jsons)
            trip_type, airline, cities = parse_metadata(title, text)

            products.append({
                "agency": name,
                "title": title,
                "price": f"{price_num:,}원~",
                "price_num": price_num,
                "depart_date": "",
                "type": trip_type,
                "airline": airline,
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
                products = extract_hanjintravel(page, api_jsons, seen)
            elif name == "노랑풍선":
                products = extract_ybtour(page, api_jsons, seen)
            else:
                products = extract_generic(page, name, base_domain, api_jsons, seen)

        linked_cnt = sum(1 for p in products if p["url"] != page.url and not p["url"].endswith(".jpg"))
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
                    old_keys.add(f"{ag}|{p.get('title')}|{p.get('depart_date', '')}")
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
