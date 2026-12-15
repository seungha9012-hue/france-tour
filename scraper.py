import asyncio
import json
import os
import re
import urllib.request
from urllib.parse import urlparse, parse_qs, unquote
from datetime import datetime, timezone, timedelta
from playwright.async_api import async_playwright

MAX_CONCURRENT_AGENCIES = 4
MAX_DETAIL_FETCH_PER_RUN = 120
FLIGHT_PARSE_VERSION = 1

BLOCKED_RESOURCE_TYPES = {"image", "media", "font"}
BLOCKED_URL_PATTERNS = (
    "googletagmanager", "google-analytics", "doubleclick", "facebook.net",
    "naver.net/wcs", "kakao.com/tr", "criteo", "hotjar", "clarity.ms", "taboola"
)

EXCLUDE_KEYWORDS = [
    "입장권", "뮤지엄패스", "티켓", "데이투어", "현지투어", "워킹투어",
    "픽업", "샌딩", "유심", "이심", "eSIM", "와이파이", "스냅", "패스권",
    "교통패스", "셔틀", "출발일자 기준", "최저 금액", "최고 금액", "검색결과",
    "회원만", "적립", "마일리지", "쿠폰할인",
    "오사카", "도쿄", "교토", "후쿠오카", "삿포로", "오키나와", "일본",
    "다낭", "나트랑", "푸꾸옥", "방콕", "치앙마이", "대만", "타이베이",
    "싱가포르", "홍콩", "마카오", "하와이", "괌", "사이판", "발리", "세부"
]

FRANCE_KEYWORDS = [
    "프랑스", "파리", "남프랑스", "프로방스", "몽생미셸", "알자스", "스트라스부르",
    "콜마르", "리옹", "마르세유", "아비뇽", "엑상프로방스", "보르도", "샤모니",
    "안시", "옹플뢰르", "지베르니", "베르사유", "생말로", "아를", "루아르",
    "에즈", "모나코", "생폴드방스", "망통", "서유럽", "프랑스길"
]

OTHER_COUNTRIES = [
    "스위스", "이탈리아", "이태리", "영국", "스페인", "독일", "벨기에",
    "네덜란드", "오스트리아", "체코", "포르투갈", "서유럽", "2개국", "3개국", "4개국", "5개국",
    "프라하", "로마", "베네치아", "피렌체", "밀라노", "런던", "바르셀로나", "마드리드",
    "취리히", "인터라켄", "루체른", "체르마트", "제네바", "브뤼셀", "암스테르담", "프랑크푸르트",
    "부다페스트", "비엔나", "빈", "리스본", "산티아고"
]

AIRLINES = [
    "대한항공", "아시아나", "에어프랑스", "티웨이", "트리니티항공", "루프트한자", "터키항공",
    "에미레이트", "카타르항공", "핀에어", "에티하드", "KLM", "네덜란드항공",
    "스위스항공", "폴란드항공", "국적기", "직항"
]

DOMESTIC_AIRLINES = {"대한항공", "아시아나", "티웨이", "국적기"}

CITIES = [
    "파리", "니스", "몽생미셸", "프로방스", "아비뇽", "리옹", "마르세유", "엑상프로방스",
    "칸느", "모나코", "에즈", "옹플뢰르", "지베르니", "베르사유", "스트라스부르", "콜마르",
    "샤모니", "안시", "보르도", "생말로", "아를", "루아르", "생폴드방스", "망통", "레보드프로방스",
    "취리히", "인터라켄", "루체른", "체르마트", "제네바", "로마", "베네치아", "피렌체",
    "밀라노", "런던", "바르셀로나", "마드리드", "브뤼셀", "암스테르담", "프랑크푸르트", "프라하", "산티아고"
]

REGION_RULES = {
    "파리·일드프랑스": ["파리", "베르사유", "지베르니"],
    "남프랑스·프로방스": ["남프랑스", "프로방스", "니스", "아비뇽", "마르세유", "엑상프로방스", "칸느", "칸", "모나코", "에즈", "아를", "생폴드방스", "망통", "레보드프로방스", "코트다쥐르"],
    "노르망디·북부": ["몽생미셸", "옹플뢰르", "생말로", "루아르", "노르망디", "브르타뉴", "프랑스북부", "루앙"],
    "알자스·동부": ["스트라스부르", "콜마르", "알자스"],
    "알프스·리옹·기타": ["리옹", "샤모니", "안시", "보르도", "프랑스길", "산티아고", "피레네"]
}

FREE_STYLE_KEYWORDS = [
    "세미팩", "세미패키지", "자유일정", "자유시간", "자유여행", "에어텔", "1일 자유", "하루 자유", "반일 자유", "자유포함"
]

CONDITION_TAGS = ["노쇼핑", "노옵션", "노팁", "비즈니스석", "직항"]

def modetour_search_url():
    """검색 기간을 실행일 기준으로 자동 계산(고정 날짜가 지나면 결과가 비는 문제 방지)."""
    today = datetime.now(timezone(timedelta(hours=9))).date()
    sf = today.strftime("%Y-%m-%d")
    st = (today + timedelta(days=365)).strftime("%Y-%m-%d")
    return (
        "https://www.modetour.com/main-page/search-result?ty=o&dm=p"
        "&an=%ED%94%84%EB%9E%91%EC%8A%A4&akn=321&tn=0"
        f"&sf={sf}&st={st}&f.sp=SEL&f.tn=%ED%8C%A8%ED%82%A4%EC%A7%80"
    )

MODETOUR_MAX_MONTHS = 12          # 상품 그룹당 몇 개월치 달력을 넘겨볼지
MODETOUR_EXTRA_DATES_PER_MONTH = 0  # 월별 첫 출발일 외에 추가로 클릭할 출발일 수(늘리면 수집량↑, 시간↑)
YBTOUR_MAX_PAGES = 5
YBTOUR_MAX_EVENTS_PER_PRODUCT = 30

AGENCIES = [
    {
        "name": "하나투어",
        "url": "https://www.hanatour.com/all-search?page={page}&tab=package&keyword=%ED%94%84%EB%9E%91%EC%8A%A4&pageSize=20",
        "mode": "paged",
        "max_pages": 10
    },
    {
        "name": "모두투어",
        "url": modetour_search_url(),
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

async def block_heavy_resources(route):
    req = route.request
    if req.resource_type in BLOCKED_RESOURCE_TYPES or any(p in req.url for p in BLOCKED_URL_PATTERNS):
        await route.abort()
    else:
        await route.continue_()

def is_france_product(title, full_text=""):
    if any(ex in (title or "") for ex in EXCLUDE_KEYWORDS):
        return False
    cleaned = f"{title} {full_text}"
    for trap in ("에어프랑스", "비즈니스", "베니스", "테니스", "바티칸", "프리미엄"):
        cleaned = cleaned.replace(trap, "")
    if any(k in cleaned for k in FRANCE_KEYWORDS):
        return True
    if re.search(r'(?:^|[\s,/·#\[])니스(?:[\s,/·#\]]|$)', cleaned):
        return True
    return False

def classify_regions(title, full_text="", cities=None):
    cleaned = f"{title} {full_text} {' '.join(cities or [])}"
    for trap in ("바티칸", "비즈니스", "베니스", "테니스"):
        cleaned = cleaned.replace(trap, "")
    matched = []
    for region_name, keywords in REGION_RULES.items():
        if any(kw in cleaned for kw in keywords):
            matched.append(region_name)
    if not matched:
        matched.append("파리·일드프랑스")
    return matched

def parse_travel_style(title, full_text=""):
    combined = f"{title} {full_text}"
    if any(k in combined for k in FREE_STYLE_KEYWORDS):
        return "자유 포함(세미팩)"
    return "풀패키지"

def parse_duration(title, full_text=""):
    combined = f"{title} {full_text}"
    m = re.search(r'(\d{1,2})\s*박\s*(\d{1,2})\s*일', combined)
    if m:
        nights, days = int(m.group(1)), int(m.group(2))
        if 2 <= days <= 40:
            return nights, days, f"{nights}박 {days}일"
    m2 = re.search(r'(?<!\d)(\d{1,2})\s*일(?:\s|$|[,\])·/])', title or "")
    if m2:
        days = int(m2.group(1))
        if 4 <= days <= 40:
            return days - 1, days, f"{days}일"
    return 0, 0, ""

def parse_conditions(title, full_text=""):
    combined = f"{title} {full_text}".upper()
    tags = []
    if re.search(r'노\s*쇼핑|NO\s*쇼핑|쇼핑\s*없', combined):
        tags.append("노쇼핑")
    if re.search(r'노\s*옵션|NO\s*옵션|옵션\s*없', combined):
        tags.append("노옵션")
    if re.search(r'노\s*팁|NO\s*팁|팁\s*없|가이드\s*경비\s*포함|기사[/·]가이드\s*경비\s*포함', combined):
        tags.append("노팁")
    if re.search(r'비즈니스|비지니스|BUSINESS', combined):
        tags.append("비즈니스석")
    if "직항" in combined:
        tags.append("직항")
    return tags

def fetch_live_eur_krw():
    """장중(실시간) EUR/KRW. 1순위 Yahoo Finance(분 단위), 2순위 open.er-api(일 1회 갱신)."""
    kst = timezone(timedelta(hours=9))
    sources = [
        ("Yahoo Finance", "https://query1.finance.yahoo.com/v8/finance/chart/EURKRW=X?interval=5m&range=1d"),
        ("ExchangeRate-API", "https://open.er-api.com/v6/latest/EUR"),
    ]
    for name, url in sources:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
            with urllib.request.urlopen(req, timeout=15) as res:
                data = json.loads(res.read().decode("utf-8"))
            if name == "Yahoo Finance":
                meta = data["chart"]["result"][0]["meta"]
                rate, ts = float(meta["regularMarketPrice"]), int(meta["regularMarketTime"])
            else:
                rate, ts = float(data["rates"]["KRW"]), int(data["time_last_update_unix"])
            if 800 < rate < 3000:
                return {
                    "rate": round(rate, 2),
                    "as_of": datetime.fromtimestamp(ts, kst).strftime("%Y-%m-%d %H:%M"),
                    "source": name,
                }
        except Exception as e:
            print(f"실시간 환율({name}) 오류: {e}")
    return None

def fetch_eur_exchange_rate():
    try:
        end_date = datetime.now(timezone(timedelta(hours=9))).date()
        start_date = "2022-01-01"
        url = f"https://api.frankfurter.app/{start_date}..{end_date}?from=EUR&to=KRW"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as res:
            data = json.loads(res.read().decode("utf-8"))

        rates = data.get("rates", {})
        history = [{"date": d, "rate": round(v["KRW"], 2)} for d, v in sorted(rates.items()) if "KRW" in v]
        if not history:
            return None

        recent = history[-22:] if len(history) >= 22 else history
        values = [h["rate"] for h in recent]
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

        result = {
            "current": current, "high": high, "low": low, "avg": avg,
            "diff": diff, "diff_pct": diff_pct, "summary": summary, "history": history
        }
        live = fetch_live_eur_krw()
        if live:
            result["live"] = live
            print(f"실시간 환율: 1 EUR = {live['rate']}원 ({live['as_of']} KST, {live['source']})")
        return result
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
    norm_combined = normalize_airline_text(combined)
    for a in CANONICAL_AIRLINES + [x for x in AIRLINES if x != "직항"]:
        if a in norm_combined:
            airline = canonical_airline(a)
            break
    cleaned = combined
    for trap in ("바티칸", "비즈니스", "베니스", "테니스"):
        cleaned = cleaned.replace(trap, "")
    found_cities = [c for c in CITIES if c in cleaned]
    if re.search(r'(?:^|[\s,/·#])칸(?:[\s,/·#]|$)', cleaned) and "칸느" not in found_cities:
        found_cities.append("칸")
    hotel_grade = parse_hotel_grade(combined)
    regions = classify_regions(title, full_text, found_cities)
    travel_style = parse_travel_style(title, full_text)
    nights, days, duration_label = parse_duration(title, full_text)
    conditions = parse_conditions(title, full_text)
    return trip_type, airline, found_cities[:6], hotel_grade, regions, travel_style, nights, days, duration_label, conditions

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

# ==================== 항공사 · IN/OUT 도시 추출 ====================
IATA_AIRLINES = {
    "KE": "대한항공", "OZ": "아시아나", "AF": "에어프랑스", "TW": "트리니티항공", "TK": "터키항공",
    "EK": "에미레이트", "QR": "카타르항공", "EY": "에티하드", "AY": "핀에어", "LH": "루프트한자",
    "LX": "스위스항공", "KL": "KLM", "LO": "폴란드항공", "T5": "투르크메니스탄항공", "BA": "영국항공",
    "IB": "이베리아항공", "TP": "TAP포르투갈항공", "CA": "중국국제항공", "MU": "중국동방항공",
    "CZ": "중국남방항공", "VN": "베트남항공", "SQ": "싱가포르항공", "CX": "캐세이퍼시픽",
    "HY": "우즈베키스탄항공", "KC": "에어아스타나", "AZ": "ITA항공", "OS": "오스트리아항공",
}
AIRLINE_ALIASES = [
    ("에어 프랑스", "에어프랑스"), ("트리니티 항공", "트리니티항공"), ("티웨이항공", "티웨이"),
    ("아시아나항공", "아시아나"), ("에미레이트 항공", "에미레이트"), ("에미레이트항공", "에미레이트"),
    ("카타르 항공", "카타르항공"), ("터키 항공", "터키항공"), ("튀르키예항공", "터키항공"), ("튀르키예 항공", "터키항공"),
    ("에티하드항공", "에티하드"), ("에티하드 항공", "에티하드"), ("루프트한자 독일항공", "루프트한자"),
    ("투르크메니스탄 항공", "투르크메니스탄항공"), ("핀에어항공", "핀에어"), ("폴란드 항공", "폴란드항공"),
    ("LOT 폴란드항공", "폴란드항공"), ("KLM 네덜란드항공", "KLM"), ("네덜란드항공", "KLM"),
    ("우즈베키스탄 항공", "우즈베키스탄항공"), ("영국 항공", "영국항공"), ("스위스 국제항공", "스위스항공"),
]
CANONICAL_AIRLINES = sorted(set(IATA_AIRLINES.values()) | {"티웨이"}, key=len, reverse=True)
TRANSIT_HUBS = {"두바이", "도하", "아부다비", "이스탄불", "헬싱키", "아시가바트", "타슈켄트", "알마티",
                "아스타나", "바르샤바", "베이징", "상하이", "광저우", "싱가포르", "홍콩", "하노이", "호치민"}
AIRPORT_TO_CITY = {
    "샤를드골": "파리", "오를리": "파리", "말펜사": "밀라노", "리나테": "밀라노", "피우미치노": "로마",
    "히드로": "런던", "개트윅": "런던", "바라하스": "마드리드", "엘프라트": "바르셀로나", "스키폴": "암스테르담",
    "CDG": "파리", "ORY": "파리", "NCE": "니스", "MRS": "마르세유", "LYS": "리옹", "MXP": "밀라노",
    "FCO": "로마", "LHR": "런던", "MAD": "마드리드", "BCN": "바르셀로나", "ZRH": "취리히", "FRA": "프랑크푸르트",
    "MUC": "뮌헨", "AMS": "암스테르담", "LIS": "리스본", "VCE": "베네치아", "GVA": "제네바",
}
CITY_STOP = {"인천", "김포", "부산", "김해", "기내박", "기내", "공항", "국제공항", "호텔", "현지", "출발", "도착", "경유"}

def normalize_airline_text(text):
    t = text or ""
    for a, b in AIRLINE_ALIASES:
        t = t.replace(a, b)
    return t

def canonical_airline(name):
    n = normalize_airline_text((name or "").strip())
    for c in CANONICAL_AIRLINES:
        if c in n:
            return c
    return n if n else ""

def clean_city(raw):
    c = (raw or "").strip()
    c = re.sub(r'\(\d+\)$', '', c)
    c = re.sub(r'(국제)?공항$', '', c).strip()
    if c.upper() in AIRPORT_TO_CITY:
        return AIRPORT_TO_CITY[c.upper()]
    if "-" in c:
        head, tail = c.split("-", 1)
        c = AIRPORT_TO_CITY.get(tail, head) if tail in AIRPORT_TO_CITY else head
    c = AIRPORT_TO_CITY.get(c, c)
    if not re.fullmatch(r'[가-힣]{2,8}', c) or c in CITY_STOP:
        return ""
    return c

FLIGHT_NO_RE = re.compile(r'(?<![A-Z0-9])(' + "|".join(IATA_AIRLINES.keys()) + r')\s?(\d{2,4})(?:편)?(?![0-9])')

def extract_airline_from_detail(text):
    t = normalize_airline_text(text)
    # 1) 항공 정보 영역(항공여정/항공사/가는 날) 근처의 항공사명
    for anchor in ("항공여정", "항공사", "가는 날", "이용항공", "출발 :"):
        for m in re.finditer(re.escape(anchor), t):
            window = t[max(0, m.start() - 120): m.start() + 250]
            for c in CANONICAL_AIRLINES:
                if c in window:
                    return c
    # 2) 편명(KE909, TW401, TK091 …)
    m = FLIGHT_NO_RE.search(t)
    if m:
        return IATA_AIRLINES[m.group(1)]
    # 3) 항공권이 빠진 지상비(랜드) 상품
    if re.search(r'항공\s*불포함|항공권\s*불포함|지상비\s*상품', t):
        return "항공 불포함"
    return ""

def extract_in_out(text):
    """상세/목록 텍스트에서 유럽 첫 도착 도시(IN)와 마지막 출발 도시(OUT)를 추정."""
    t = normalize_airline_text(text or "")
    in_c, out_c = "", ""

    # 1) 모두투어형: '가는 날 : 인천 … → 파리-샤를드골 …' / '오는 날 : 바르셀로나 … → 인천'
    m = re.search(r'가는\s*날\s*:?\s*인천[^→\n]*→\s*([가-힣A-Z]+(?:-[가-힣A-Z]+)?)', t)
    if m:
        in_c = clean_city(m.group(1))
    m = re.search(r'오는\s*날\s*:?\s*([가-힣A-Z]+(?:-[가-힣A-Z]+)?)[^→\n]*→\s*인천', t)
    if m:
        out_c = clean_city(m.group(1))

    # 2) 시각 + 도시 + 출발/도착 나열형 (참좋은여행·혜초 등)
    if not (in_c and out_c):
        evs = []
        for mm in re.finditer(r'\d{1,2}:\d{2}\]?\s*(?:[A-Z0-9]{2}\s?\d{2,4}편?\s*)?([가-힣A-Z]+(?:-[가-힣]+)?)\s*(?:국제)?(?:공항\s*)?(?:\d\s*터미널\s*)?(출발|도착)', t):
            city = mm.group(1)
            evs.append(("인천" if city.startswith("인천") else clean_city(city), mm.group(2)))
        try:
            i = next(k for k, e in enumerate(evs) if e == ("인천", "출발"))
            j = next(k for k in range(i + 1, len(evs)) if evs[k] == ("인천", "도착"))
            if not in_c:
                in_c = next((c for c, kind in evs[i + 1:j] if kind == "도착" and c and c not in TRANSIT_HUBS), "")
            if not out_c:
                out_c = next((c for c, kind in reversed(evs[i + 1:j]) if kind == "출발" and c and c not in TRANSIT_HUBS), "")
        except StopIteration:
            pass

    # 3) 하나투어형: '여행도시 밀라노-알레산드리아(1)-…-밀라노 예약현황'
    if not (in_c and out_c):
        m = re.search(r'여행도시\s+([가-힣A-Z ()\d-]+?)(?:\s+예약|\n|$)', t)
        if m:
            parts = [clean_city(p.replace(" ", "")) for p in m.group(1).split("-")]
            parts = [p for p in parts if p and p not in TRANSIT_HUBS]
            if len(parts) >= 2:
                in_c = in_c or parts[0]
                out_c = out_c or parts[-1]

    # 4) 여정 경로형: '인천-런던(1)-파리(2)-…-로마-기내박(1)-인천' / '인천,밀라노,…,밀라노,인천'
    if not (in_c and out_c):
        for rm in re.finditer(r'인천\s*[-,]\s*((?:[가-힣A-Z ]+(?:\(\d\))?\s*[-,]\s*){1,40})인천', t):
            parts = [clean_city(p) for p in re.split(r'\s*[-,]\s*', rm.group(1)) if p.strip()]
            parts = [p for p in parts if p and p not in TRANSIT_HUBS]
            if len(parts) >= 2:
                in_c = in_c or parts[0]
                out_c = out_c or parts[-1]
                break
    return in_c, out_c

def apply_flight_info(item, text, overwrite_airline=False):
    if not text:
        return
    airline = extract_airline_from_detail(text)
    if airline and (overwrite_airline or item.get("airline") in ("", "항공사 미표기", "국적기", "직항", None)):
        item["airline"] = airline
        item["airlines"] = [airline]
    i, o = extract_in_out(text)
    if i and not item.get("in_city"):
        item["in_city"] = i
    if o and not item.get("out_city"):
        item["out_city"] = o

def build_product(agency, title, price_num, depart_date, url, full_text=""):
    trip_type, airline, cities, hotel_grade, regions, travel_style, nights, days, duration_label, conditions = parse_metadata(title, full_text)
    price_per_day = round(price_num / days) if days > 0 and price_num > 0 else 0
    clean_summary = re.sub(r'\s+', ' ', (full_text or "").strip())[:350]
    product = {
        "agency": agency,
        "title": title,
        "price": f"{price_num:,}원~",
        "price_num": price_num,
        "prev_price": 0,
        "price_diff": 0,
        "depart_date": depart_date,
        "type": trip_type,
        "airline": airline,
        "hotel_grade": hotel_grade,
        "regions": regions,
        "travel_style": travel_style,
        "nights": nights,
        "days": days,
        "duration_label": duration_label,
        "price_per_day": price_per_day,
        "conditions": conditions,
        "cities": cities,
        "summary_text": clean_summary,
        "url": url,
        "airlines": [airline] if airline != "항공사 미표기" else [],
        "in_city": "",
        "out_city": ""
    }
    in_c, out_c = extract_in_out(full_text)
    product["in_city"], product["out_city"] = in_c, out_c
    return product

def extract_section(text, start_keywords, stop_keywords, max_len=600):
    if not text:
        return ""
    pattern_start = "|".join(re.escape(k) for k in start_keywords)
    m = re.search(rf'(?:{pattern_start})', text)
    if not m:
        return ""
    sub = text[m.start():m.start() + max_len + 200]
    if stop_keywords:
        pattern_stop = "|".join(re.escape(k) for k in stop_keywords)
        m2 = re.search(rf'(?:{pattern_stop})', sub[len(m.group(0)) + 15:])
        if m2:
            sub = sub[:len(m.group(0)) + 15 + m2.start()]
    lines = [l.strip() for l in sub.splitlines() if len(l.strip()) >= 2]
    return "\n".join(lines)[:max_len].strip()

def extract_itinerary_lines(text, max_len=900):
    if not text:
        return ""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    picked = []
    for idx, line in enumerate(lines):
        if re.match(r'^(?:DAY\s*\d+|\d+\s*일차|\d+\s*일째|제\s*\d+\s*일)', line, re.IGNORECASE):
            chunk = line
            if idx + 1 < len(lines) and not re.match(r'^(?:DAY\s*\d+|\d+\s*일차)', lines[idx + 1], re.IGNORECASE):
                chunk += " · " + lines[idx + 1][:100]
            picked.append(chunk)
        if len("\n".join(picked)) >= max_len:
            break
    return "\n".join(picked)[:max_len].strip()

def is_detail_url(url):
    return bool(url) and url.startswith("http") and not any(
        x in url for x in ("all-search", "search-result", "searchList", "searchPdt", "search_list", "evtList"))

async def fetch_detail_snapshot(browser, semaphore, item, today_str):
    url = item.get("url", "")
    if not is_detail_url(url):
        return {
            "fetched_at": today_str,
            "highlights": item.get("summary_text", ""),
            "included": "",
            "excluded": "",
            "itinerary": ""
        }

    async with semaphore:
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="ko-KR",
            viewport={"width": 1280, "height": 900}
        )
        await context.route("**/*", block_heavy_resources)
        page = await context.new_page()
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_timeout(2500)
            body_text = await page.evaluate("() => document.body ? document.body.innerText : ''")
            highlights = extract_section(
                body_text,
                ["상품 핵심 포인트", "상품특전", "여행 핵심", "상품 포인트", "추천 포인트", "특전"],
                ["포함사항", "불포함사항", "일정표", "상세일정", "취소수수료", "유의사항"],
                550
            )
            included = extract_section(
                body_text,
                ["포함사항", "포함 내역", "포함내역"],
                ["불포함사항", "불포함 내역", "불포함내역", "선택관광", "일정표", "유의사항"],
                450
            )
            excluded = extract_section(
                body_text,
                ["불포함사항", "불포함 내역", "불포함내역"],
                ["선택관광", "쇼핑정보", "일정표", "상세일정", "유의사항", "취소수수료"],
                450
            )
            itinerary = extract_itinerary_lines(body_text, 900)
            in_c, out_c = extract_in_out(body_text)

            return {
                "fetched_at": today_str,
                "highlights": highlights or item.get("summary_text", ""),
                "included": included,
                "excluded": excluded,
                "itinerary": itinerary,
                "flight_v": FLIGHT_PARSE_VERSION,
                "airline": extract_airline_from_detail(body_text),
                "in_city": in_c,
                "out_city": out_c
            }
        except Exception:
            return {
                "fetched_at": today_str,
                "highlights": item.get("summary_text", ""),
                "included": "",
                "excluded": "",
                "itinerary": ""
            }
        finally:
            await context.close()

MODETOUR_NAME_FIXES = (
    ("에어 프랑스", "에어프랑스"), ("트리니티 항공", "트리니티항공"), ("카타르 항공", "카타르항공"),
    ("에미레이트 항공", "에미레이트"), ("터키 항공", "터키항공"), ("에티하드 항공", "에티하드"),
)

def normalize_modetour_text(text):
    t = text or ""
    for a, b in MODETOUR_NAME_FIXES:
        t = t.replace(a, b)
    return t

JS_MODETOUR_LINKS = """() => [...document.querySelectorAll('a[href*="/package/"]')]
    .map(a => ({href: a.getAttribute('href') || '', text: a.innerText || ''}))"""

JS_MODETOUR_MONTH = """() => {
    const el = [...document.querySelectorAll('div,span,p,strong')]
        .find(e => e.children.length === 0 && /^\\d{4}\\. \\d{2}$/.test((e.textContent || '').trim()));
    return el ? el.textContent.trim() : '';
}"""

JS_MODETOUR_NEXT_MONTH = """() => {
    const el = [...document.querySelectorAll('div,span,p,strong')]
        .find(e => e.children.length === 0 && /^\\d{4}\\. \\d{2}$/.test((e.textContent || '').trim()));
    if (!el) return false;
    let btn = el.nextElementSibling;
    while (btn && btn.tagName !== 'BUTTON') btn = btn.nextElementSibling;
    if (!btn || btn.disabled) return false;
    btn.click();
    return true;
}"""

JS_MODETOUR_CLICK_PRICED_DATE = """(k) => {
    const priced = [...document.querySelectorAll('p')]
        .filter(p => /^[\\d,.]+만$/.test((p.textContent || '').trim()))
        .map(p => p.parentElement && p.parentElement.querySelector('button'))
        .filter(Boolean);
    if (k >= priced.length) return -1;
    priced[k].click();
    return priced.length;
}"""

def parse_modetour_event(text, href, month_label):
    raw = normalize_modetour_text(text)
    lines = [l.strip() for l in raw.split("\n") if l.strip()]
    title = next((l for l in lines if is_valid_title(l) and not l.startswith("예약인원")), "")
    if not title:
        return None
    amounts = [int(a.replace(",", "")) for a in re.findall(r'([1-9]\d{0,2}(?:,\d{3}){2,})\s*원', raw)]
    amounts = [a for a in amounts if 1000000 <= a <= 30000000]
    if not amounts:
        return None
    price_num = amounts[-1]  # 즉시할인 적용가가 마지막에 표기됨
    depart_date = ""
    m = re.search(r'출발\s*(\d{1,2})-(\d{1,2})', raw)
    ml = re.match(r'(\d{4})\.\s*(\d{2})', month_label or "")
    if m:
        mm, dd = int(m.group(1)), int(m.group(2))
        if ml:
            yr, lm = int(ml.group(1)), int(ml.group(2))
            if mm < lm - 6:
                yr += 1
            depart_date = f"{yr}-{mm:02d}-{dd:02d}"
        else:
            depart_date = normalize_date(f"{mm}-{dd}")
    pm = re.search(r'/package/(\d+)', href or "")
    if not pm:
        return None
    return {
        "pnum": pm.group(1),
        "title": title,
        "price_num": price_num,
        "depart_date": depart_date,
        "url": f"https://www.modetour.com/package/{pm.group(1)}",
        "text": raw,
    }

async def extract_modetour(page, api_jsons, seen):
    """모두투어: 상품 그룹 카드마다 '상품 상세 보기'를 열고 월별 달력을 넘기며 개별 출발상품(/package/번호)을 수집.
    (기존 코드는 항상 첫 번째 카드만 반복해서 열어 1개 그룹만 수집되던 문제가 있었음)"""
    products = []
    toggles = page.locator("button:has-text('상품 상세')")
    n_groups = await toggles.count()
    print(f"[모두투어] 상품 그룹 {n_groups}개 발견")

    for gi in range(n_groups):
        group_title, group_text = "", ""
        try:
            btn = toggles.nth(gi)
            card = btn.locator("xpath=ancestor::*[.//h3][1]")
            if await card.count() > 0:
                group_text = normalize_modetour_text(await card.first.inner_text())
                h3 = card.first.locator("h3").first
                group_title = (await h3.inner_text()).strip() if await h3.count() > 0 else ""

            await btn.scroll_into_view_if_needed()
            await btn.click()
            await page.wait_for_timeout(2200)

            group_events = {}

            async def harvest(month_label):
                for ln in await page.evaluate(JS_MODETOUR_LINKS):
                    ev = parse_modetour_event(ln["text"], ln["href"], month_label)
                    if ev and ev["pnum"] not in group_events:
                        group_events[ev["pnum"]] = ev

            prev_label = None
            for _ in range(MODETOUR_MAX_MONTHS):
                label = await page.evaluate(JS_MODETOUR_MONTH)
                if label and label == prev_label:
                    break
                prev_label = label
                await harvest(label)
                for k in range(1, MODETOUR_EXTRA_DATES_PER_MONTH + 1):
                    res = await page.evaluate(JS_MODETOUR_CLICK_PRICED_DATE, k)
                    if res == -1:
                        break
                    await page.wait_for_timeout(1300)
                    await harvest(label)
                if not await page.evaluate(JS_MODETOUR_NEXT_MONTH):
                    break
                await page.wait_for_timeout(1500)

            added = 0
            for ev in group_events.values():
                if ev["pnum"] in seen or not is_france_product(ev["title"], ev["text"]):
                    continue
                seen.add(ev["pnum"])
                products.append(build_product("모두투어", ev["title"], ev["price_num"], ev["depart_date"], ev["url"], ev["text"]))
                added += 1

            # 달력 탐색이 실패해도 그룹 자체(대표가)는 남기도록 대체 수집
            if added == 0 and group_title and is_france_product(group_title, group_text):
                pm = re.search(r'([1-9]\d{0,2}(?:,\d{3}){2,})\s*원', group_text)
                price_num = int(pm.group(1).replace(",", "")) if pm else 0
                key = f"group|{group_title}"
                if price_num and key not in seen:
                    seen.add(key)
                    products.append(build_product("모두투어", group_title, price_num, "", page.url, group_text))
                    added = 1
            print(f"[모두투어] ({gi + 1}/{n_groups}) {group_title[:30]} → {added}건")

            await toggles.nth(gi).click()  # 상세 닫기
            await page.wait_for_timeout(400)
        except Exception as e:
            print(f"[모두투어] 그룹 {gi + 1} 처리 오류: {e}")
            continue

    if not products:
        ev_items = []
        for data in api_jsons:
            collect_modetour_events_from_json(data, ev_items)
        for ev in ev_items:
            if ev["pnum"] in seen or not is_france_product(ev["title"]):
                continue
            seen.add(ev["pnum"])
            products.append(build_product(
                "모두투어", ev["title"], ev["price_num"],
                normalize_date(ev["depart_date"], ev["url"]),
                ev["url"], f"{ev['title']} {ev['airline_raw']}"
            ))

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

async def extract_kyowontour(page, api_jsons, seen):
    products = []
    toggle_btns = await page.locator("button:has-text('출발일 선택'), a:has-text('출발일 선택')").all()

    for idx in range(min(len(toggle_btns), 25)):
        try:
            btn = page.locator("button:has-text('출발일 선택'), a:has-text('출발일 선택')").nth(idx)
            if not await btn.is_visible():
                continue
            prev_json_len = len(api_jsons)
            await btn.scroll_into_view_if_needed()
            await btn.click(force=True)
            await page.wait_for_timeout(1400)

            new_ev = []
            for data in api_jsons[prev_json_len:]:
                collect_kyowon_from_json(data, new_ev)
            for ev in new_ev:
                if ev["tcode"] in seen or not is_france_product(ev["title"]):
                    continue
                seen.add(ev["tcode"])
                products.append(build_product(
                    "교원투어", ev["title"], ev["price_num"],
                    normalize_date(ev["depart_date"], ev["url"]),
                    ev["url"], ev["title"]
                ))

            detail_els = await page.locator("button.btn-view-schedule-detail:visible, [data-tour-code]:visible").all()
            for el in detail_els:
                try:
                    tcode = (await el.get_attribute("data-tour-code") or "").strip()
                    if not tcode or tcode in seen:
                        continue
                    row_box = el.locator("xpath=ancestor::*[self::li or contains(@class,'dtl-list') or contains(@class,'item')][1]")
                    rtxt = (await row_box.inner_text()).strip() if await row_box.count() > 0 else (await el.inner_text()).strip()
                    pm = re.search(r'([1-9][0-9]?,[0-9]{3},[0-9]{3})', rtxt)
                    if not pm:
                        continue
                    pnum = int(pm.group(1).replace(",", ""))
                    if pnum < 1000000 or pnum > 30000000:
                        continue
                    lines = [l.strip() for l in rtxt.split('\n') if is_valid_title(l.strip())]
                    title = lines[0] if lines else ""
                    if not title or not is_france_product(title, rtxt):
                        continue
                    full_link = f"https://www.kyowontour.com/goods/goodsEventDetail?tourCode={tcode}&menuCode=&brandId=0"
                    dep_date = normalize_date("", full_link, rtxt)
                    seen.add(tcode)
                    products.append(build_product("교원투어", title, pnum, dep_date, full_link, rtxt))
                except Exception:
                    continue

            try:
                await btn.click(force=True)
                await page.wait_for_timeout(250)
            except Exception:
                pass
        except Exception:
            continue

    if not products:
        ev_items = []
        for data in api_jsons:
            collect_kyowon_from_json(data, ev_items)
        for ev in ev_items:
            if ev["tcode"] in seen or not is_france_product(ev["title"]):
                continue
            seen.add(ev["tcode"])
            products.append(build_product(
                "교원투어", ev["title"], ev["price_num"],
                normalize_date(ev["depart_date"], ev["url"]),
                ev["url"], ev["title"]
            ))

    return products

async def extract_hanjintravel(context, page, seen):
    products = []
    items = await page.locator("div.product-list > div.product-item").all()
    detail_page = await context.new_page()

    try:
        await detail_page.goto(page.url, wait_until="domcontentloaded", timeout=30000)
        await detail_page.wait_for_timeout(2500)
        for _ in range(5):
            await detail_page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await detail_page.wait_for_timeout(800)

        for c_idx, card in enumerate(items):
            try:
                title_loc = card.locator(".product-box__title").first
                master_title = (await title_loc.inner_text()).strip() if await title_loc.count() > 0 else ""
                toggle_btn = card.locator("button.btn-more, button:has-text('상품 상세 보기')").first
                is_already_open = "is-active" in (await card.get_attribute("class") or "")
                if not is_already_open and await toggle_btn.count() > 0:
                    await toggle_btn.scroll_into_view_if_needed()
                    await toggle_btn.click(force=True)
                    await page.wait_for_timeout(1200)

                ev_items = await card.locator(".product-event__item").all()
                for e_idx, ev in enumerate(ev_items):
                    try:
                        ev_txt = (await ev.inner_text()).strip()
                        ev_tloc = ev.locator(".product-event__title").first
                        title = (await ev_tloc.inner_text()).strip() if await ev_tloc.count() > 0 else master_title
                        ev_ploc = ev.locator(".product-event__price-current").first
                        price_txt = (await ev_ploc.inner_text()).strip() if await ev_ploc.count() > 0 else ev_txt
                        pm = re.search(r'([1-9][0-9]?,[0-9]{3},[0-9]{3})', price_txt)
                        if not pm or not title or not is_france_product(title, ev_txt):
                            continue
                        pnum = int(pm.group(1).replace(",", ""))
                        if pnum < 1000000 or pnum > 30000000:
                            continue

                        full_link = page.url
                        try:
                            if "searchList" not in detail_page.url:
                                await detail_page.goto(page.url, wait_until="domcontentloaded", timeout=25000)
                                await detail_page.wait_for_timeout(2000)
                                for _ in range(3):
                                    await detail_page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                                    await detail_page.wait_for_timeout(600)

                            c_loc = detail_page.locator("div.product-list > div.product-item").nth(c_idx)
                            if await c_loc.count() > 0:
                                await c_loc.scroll_into_view_if_needed()
                                t_loc = c_loc.locator("button.btn-more, button:has-text('상품 상세 보기')").first
                                if await t_loc.count() > 0 and "is-active" not in (await c_loc.get_attribute("class") or ""):
                                    await t_loc.scroll_into_view_if_needed()
                                    await t_loc.click(force=True)
                                    await detail_page.wait_for_timeout(1200)

                                b_loc = c_loc.locator(".product-event__item").nth(e_idx).locator("button[data-button-link-label='일정 자세히보기'], button:has-text('일정 자세히보기')").first
                                if await b_loc.count() > 0:
                                    await b_loc.scroll_into_view_if_needed()
                                    before_pages = len(context.pages)
                                    before_url = detail_page.url
                                    await b_loc.click(force=True)
                                    for _ in range(15):
                                        await detail_page.wait_for_timeout(350)
                                        if len(context.pages) > before_pages:
                                            new_tab = context.pages[-1]
                                            await new_tab.wait_for_load_state("domcontentloaded", timeout=6000)
                                            full_link = new_tab.url
                                            await new_tab.close()
                                            break
                                        if detail_page.url != before_url:
                                            full_link = detail_page.url
                                            await detail_page.go_back(wait_until="domcontentloaded", timeout=15000)
                                            await detail_page.wait_for_timeout(1200)
                                            break
                        except Exception:
                            pass

                        dep_date = normalize_date("", full_link, ev_txt)
                        key = f"{title}|{dep_date}|{pnum}|{full_link}"
                        if key in seen:
                            continue
                        seen.add(key)
                        products.append(build_product("한진관광", title, pnum, dep_date, full_link, ev_txt))
                    except Exception:
                        continue

                if not is_already_open and await toggle_btn.count() > 0:
                    try:
                        await toggle_btn.click(force=True)
                        await page.wait_for_timeout(250)
                    except Exception:
                        pass
            except Exception:
                continue
    finally:
        await detail_page.close()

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

JS_YBTOUR_LIST = """() => {
    const out = [];
    const items = [...document.querySelectorAll('li')].filter(li =>
        li.querySelector('h5') && /출발기간/.test(li.innerText || '') &&
        [...li.querySelectorAll('button')].some(b => (b.textContent || '').includes('출발일 보기')));
    items.forEach((li, i) => {
        li.setAttribute('data-ft-idx', String(i));
        const txt = li.innerText || '';
        const code = (txt.match(/\\b([A-Z]{3}\\d{4})\\b/) || [])[1] || '';
        out.push({idx: i, code, title: (li.querySelector('h5').innerText || '').trim(), text: txt});
    });
    return out;
}"""

JS_YBTOUR_OPEN = """(i) => {
    const tb = document.querySelector('tbody#prtdEventList');
    if (tb) tb.innerHTML = '';
    const li = document.querySelector('[data-ft-idx="' + i + '"]');
    if (!li) return false;
    const b = [...li.querySelectorAll('button')].find(x => (x.textContent || '').includes('출발일 보기'));
    if (!b) return false;
    b.click();   // 카드 위를 덮는 투명 링크 때문에 좌표 클릭은 버튼에 닿지 않음 → DOM click 사용
    return true;
}"""

JS_YBTOUR_CLOSE = """() => {
    document.querySelectorAll('[class*="close" i]').forEach(e => {
        if (e.offsetParent !== null && /BUTTON|A/.test(e.tagName)) { try { e.click(); } catch (_) {} }
    });
}"""

JS_YBTOUR_NEXT_PAGE = """(target) => {
    const a = [...document.querySelectorAll('a,button')].find(e =>
        (e.textContent || '').trim() === String(target) && e.offsetParent !== null &&
        e.closest('[class*="pag" i], [class*="paging" i], [class*="page" i]'));
    if (!a) return false;
    a.click();
    return true;
}"""

async def read_ybtour_event_rows(page):
    rows_out = []
    rows = await page.locator("tbody#prtdEventList tr").all()
    for row in rows[:YBTOUR_MAX_EVENTS_PER_PRODUCT]:
        try:
            a_loc = row.locator("td.pdt_name a[href]").first
            if await a_loc.count() == 0:
                continue
            full_link = decode_ybtour_href((await a_loc.get_attribute("href") or "").strip())
            if not full_link or is_bad_href(full_link):
                continue
            title = (await a_loc.inner_text()).strip()
            rtxt = (await row.inner_text()).strip()
            ploc = row.locator("td.price").first
            price_txt = (await ploc.inner_text()).strip() if await ploc.count() > 0 else rtxt
            pm = re.search(r'([1-9][0-9]?,[0-9]{3},[0-9]{3})', price_txt)
            if not title or not pm:
                continue
            rows_out.append((title, int(pm.group(1).replace(",", "")), full_link, rtxt))
        except Exception:
            continue
    return rows_out

JS_YBTOUR_AIRLINES = """() => [...document.querySelectorAll('#airCd li[clicktab^="airLine_PRD_"]')]
    .map(li => ({tab: li.getAttribute('clicktab'), name: li.getAttribute('data-braze-data') || (li.innerText || '').trim()}))"""

JS_YBTOUR_FILTER_STATE = """(name) => {
    const chip = [...document.querySelectorAll('button')].some(b =>
        (b.textContent || '').trim() === '삭제' && b.parentElement &&
        (b.parentElement.textContent || '').replace('삭제', '').trim() === name);
    const codes = [...document.querySelectorAll('li[title="상품번호"]')].map(e => e.textContent.trim());
    return {chip, sig: codes.join(',')};
}"""

JS_YBTOUR_CLICK_AIRLINE = """(tab) => {
    const li = document.querySelector('#airCd li[clicktab="' + tab + '"]');
    if (!li) return false;
    (li.querySelector('a') || li).click();
    return true;
}"""

async def ybtour_codes_on_page(page):
    codes = set()
    for page_no in range(1, YBTOUR_MAX_PAGES + 1):
        cards = await page.evaluate(JS_YBTOUR_LIST)
        new = {c["code"] for c in cards if c["code"]} - codes
        if not new:
            break
        codes |= new
        if not await page.evaluate(JS_YBTOUR_NEXT_PAGE, page_no + 1):
            break
        await page.wait_for_timeout(2500)
    return codes

async def ybtour_airline_map(page, base_url, all_codes):
    """검색결과 왼쪽 '이용항공' 필터를 항공사별로 하나씩 적용해 상품코드 → 항공사(복수 가능) 매핑."""
    mapping = {}
    try:
        await goto_with_retry(page, base_url, "노랑풍선")
        await page.wait_for_timeout(3500)
        airlines = await page.evaluate(JS_YBTOUR_AIRLINES)
    except Exception as e:
        print(f"[노랑풍선] 이용항공 필터 확인 실패: {e}")
        return mapping
    for al in airlines:
        try:
            await goto_with_retry(page, base_url, "노랑풍선")
            await page.wait_for_timeout(3000)
            if not await page.evaluate(JS_YBTOUR_CLICK_AIRLINE, al["tab"]):
                continue
            # 선택 필터 칩(항공사명 + 삭제 버튼)이 나타나고 목록이 안정될 때까지 대기
            applied, prev_sig = False, None
            for _ in range(16):
                await page.wait_for_timeout(700)
                state = await page.evaluate(JS_YBTOUR_FILTER_STATE, al["name"])
                if state["chip"] and state["sig"] and state["sig"] == prev_sig:
                    applied = True
                    break
                prev_sig = state["sig"]
            if not applied:
                print(f"[노랑풍선] 이용항공 '{al['name']}' 필터 적용 확인 실패 → 건너뜀")
                continue
            codes = await ybtour_codes_on_page(page)
            # 필터가 적용되지 않아 전체 목록이 그대로 나온 경우는 버림
            if not codes or (all_codes and len(codes) >= len(all_codes)):
                print(f"[노랑풍선] 이용항공 '{al['name']}' 필터 결과 무시 ({len(codes)}건)")
                continue
            name = canonical_airline(al["name"])
            for c in codes:
                mapping.setdefault(c, set()).add(name)
            print(f"[노랑풍선] 이용항공 '{name}' → {len(codes)}개 상품")
        except Exception as e:
            print(f"[노랑풍선] 이용항공 '{al.get('name')}' 처리 오류: {e}")
    return mapping

async def extract_ybtour(page, seen):
    """노랑풍선: 검색결과 카드(상품코드·제목·최저가·출발기간)를 먼저 확보하고,
    '출발일 보기' 팝업에서 개별 출발상품을 읽을 수 있으면 그것으로 대체.
    (기존 코드는 카드 위 투명 링크 때문에 버튼 클릭이 막혀 첫 상품 일부만 수집되던 문제가 있었음)"""
    products = []
    seen_codes = set()

    for page_no in range(1, YBTOUR_MAX_PAGES + 1):
        cards = await page.evaluate(JS_YBTOUR_LIST)
        new_cards = [c for c in cards if c["code"] and c["code"] not in seen_codes]
        if not new_cards:
            break

        for c in new_cards:
            seen_codes.add(c["code"])
            title, ctext = c["title"], c["text"]
            if not is_france_product(title, ctext):
                continue

            events = []
            try:
                if await page.evaluate(JS_YBTOUR_OPEN, c["idx"]):
                    await page.wait_for_timeout(1500)
                    events = await read_ybtour_event_rows(page)
            except Exception:
                events = []
            finally:
                try:
                    await page.evaluate(JS_YBTOUR_CLOSE)
                    await page.keyboard.press("Escape")
                    await page.wait_for_timeout(250)
                except Exception:
                    pass

            added = 0
            for ev_title, pnum, link, rtxt in events:
                if pnum < 1000000 or pnum > 30000000 or not is_france_product(ev_title, rtxt):
                    continue
                dep_date = normalize_date("", link, rtxt)
                key = f"{link}|{dep_date}|{pnum}"
                if key in seen:
                    continue
                seen.add(key)
                prod = build_product("노랑풍선", ev_title, pnum, dep_date, link, f"{ctext} {rtxt}")
                prod["product_code"] = c["code"]
                products.append(prod)
                added += 1

            if added == 0:
                pm = re.search(r'([1-9]\d{0,2}(?:,\d{3}){2,})\s*원', ctext)
                price_num = int(pm.group(1).replace(",", "")) if pm else 0
                period = re.search(r'출발기간\s*(\d{4}\.\d{2}\.\d{2})', ctext)
                dep_date = normalize_date(period.group(1)) if period else ""
                key = f"code|{c['code']}"
                if 1000000 <= price_num <= 30000000 and key not in seen:
                    seen.add(key)
                    url = f"https://pkg.ybtour.co.kr/search/searchPdt.yb?query={c['code']}"
                    prod = build_product("노랑풍선", title, price_num, dep_date, url, ctext)
                    prod["product_code"] = c["code"]
                    products.append(prod)
                    added = 1
            print(f"[노랑풍선] {c['code']} {title[:30]} → {added}건 (팝업 {len(events)}건)")

        try:
            if not await page.evaluate(JS_YBTOUR_NEXT_PAGE, page_no + 1):
                break
            await page.wait_for_timeout(2500)
        except Exception:
            break

    # 항공사 보완: 이용항공 필터로 상품코드별 항공사 확인 (출발일마다 다르면 복수 표기)
    if products:
        base_url = page.url if "searchPdt" in page.url else "https://pkg.ybtour.co.kr/search/searchPdt.yb?query=%ED%94%84%EB%9E%91%EC%8A%A4"
        amap = await ybtour_airline_map(page, base_url, seen_codes)
        filled = 0
        for prod in products:
            names = sorted(amap.get(prod.get("product_code", ""), []))
            if not names:
                continue
            if prod.get("airline") in ("항공사 미표기", "국적기", "직항", "", None) or len(names) > 1:
                prod["airline"] = " · ".join(names)
                prod["airlines"] = names
                filled += 1
        print(f"[노랑풍선] 이용항공 필터로 항공사 보완: {filled}/{len(products)}건")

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

async def extract_hyecho(page, api_jsons, seen):
    products = []
    try:
        await page.wait_for_selector("a[onclick*='calendarPop']", timeout=10000)
    except Exception:
        pass

    cards = await page.locator("a[onclick*='calendarPop']").all()

    for idx in range(len(cards)):
        try:
            card = page.locator("a[onclick*='calendarPop']").nth(idx)
            onclick_attr = (await card.get_attribute("onclick") or "").strip()
            om = re.search(r"calendarPop\('(\d+)'\s*,\s*'(\d{8})'\)", onclick_attr)
            good_seq = om.group(1) if om else ""
            raw_ymd = om.group(2) if om else ""
            fallback_date = f"{raw_ymd[:4]}-{raw_ymd[4:6]}-{raw_ymd[6:8]}" if len(raw_ymd) == 8 else ""

            master_title = ""
            img_loc = card.locator("img[alt]").first
            if await img_loc.count() > 0:
                master_title = (await img_loc.get_attribute("alt") or "").strip()
            card_txt = (await card.inner_text()).strip()
            if not master_title:
                lines = [l.strip() for l in card_txt.split('\n') if is_valid_title(l.strip())]
                master_title = lines[0] if lines else ""

            master_pm = re.search(r'([1-9][0-9]?,[0-9]{3},[0-9]{3})', card_txt)
            master_price = int(master_pm.group(1).replace(",", "")) if master_pm else 0

            await card.scroll_into_view_if_needed()
            await card.click(force=True)
            try:
                await page.wait_for_selector("#other_day_popup a[href*='goods_view']", timeout=5000)
            except Exception:
                await page.wait_for_timeout(1200)

            ev_lis = await page.locator("#other_day_popup ul.date_block_box_list > li").all()
            sub_added = 0
            for li in ev_lis:
                try:
                    a_loc = li.locator("a[href*='goods_view']").first
                    if await a_loc.count() == 0:
                        continue
                    href = (await a_loc.get_attribute("href") or "").strip()
                    if is_bad_href(href):
                        continue
                    full_link = href if href.startswith("http") else "https://www.hyecho.com" + href

                    dt_loc = li.locator("p.date_block_title").first
                    date_txt = (await dt_loc.inner_text()).strip() if await dt_loc.count() > 0 else ""
                    ltxt = (await li.inner_text()).strip()
                    dep_date = normalize_date(date_txt, full_link, ltxt) or fallback_date

                    nm_loc = li.locator("p.date_name_para").first
                    title = (await nm_loc.inner_text()).strip() if await nm_loc.count() > 0 else master_title
                    if not title or not is_france_product(title, f"{card_txt} {ltxt}"):
                        continue

                    pm = re.search(r'([1-9][0-9]?,[0-9]{3},[0-9]{3})', ltxt)
                    pnum = int(pm.group(1).replace(",", "")) if pm else master_price
                    if pnum < 500000 or pnum > 30000000:
                        continue

                    key = f"{full_link}|{dep_date}|{pnum}"
                    if key in seen:
                        continue
                    seen.add(key)

                    products.append(build_product("혜초여행", title, pnum, dep_date, full_link, f"{card_txt} {ltxt}"))
                    sub_added += 1
                except Exception:
                    continue

            if sub_added == 0 and master_title and master_price >= 500000 and good_seq:
                fallback_url = f"https://www.hyecho.com/goods/goods_view?goodSeq={good_seq}"
                key = f"{fallback_url}|{fallback_date}|{master_price}"
                if key not in seen and is_france_product(master_title, card_txt):
                    seen.add(key)
                    products.append(build_product("혜초여행", master_title, master_price, fallback_date, fallback_url, card_txt))

            close_btn = page.locator("#other_day_popup a.btn_popup_close").first
            if await close_btn.count() > 0 and await close_btn.is_visible():
                await close_btn.click(force=True)
            else:
                await page.keyboard.press("Escape")
            await page.wait_for_timeout(300)
        except Exception:
            await page.keyboard.press("Escape")
            continue

    if not products:
        ev_items = []
        for data in api_jsons:
            collect_hyecho_from_json(data, ev_items)
        for ev in ev_items:
            key = f"{ev['url']}|{ev['depart_date']}|{ev['price_num']}"
            if key in seen or not is_france_product(ev["title"]):
                continue
            seen.add(key)
            products.append(build_product(
                "혜초여행", ev["title"], ev["price_num"],
                normalize_date(ev["depart_date"], ev["url"]),
                ev["url"], ev["title"]
            ))

    return products

async def extract_lottetour(context, page, base_domain, seen):
    products = []
    masters = []
    items = await page.locator("li:has(a[href*='evtList'])").all()

    for li in items:
        try:
            a = li.locator("a[href*='evtList']").first
            href = (await a.get_attribute("href") or "").strip()
            if not href:
                continue
            full_link = href if href.startswith("http") else base_domain + href
            full_text = (await li.inner_text()).strip()
            price_match = re.search(r'([1-9][0-9]?,[0-9]{3},[0-9]{3})', full_text)
            if not price_match:
                continue
            price_num = int(price_match.group(1).replace(",", ""))
            if price_num < 1000000 or price_num > 30000000:
                continue
            dt_loc = li.locator("dt").first
            title = (await dt_loc.inner_text()).strip() if await dt_loc.count() > 0 else ""
            if not title:
                lines = [l.strip() for l in full_text.split('\n') if is_valid_title(l.strip())]
                title = max(lines, key=len) if lines else ""
            if not title or not is_france_product(title, full_text):
                continue
            masters.append((full_link, title, price_num, full_text))
        except Exception:
            continue

    detail_page = await context.new_page()
    try:
        for m_url, m_title, m_price, m_text in masters:
            sub_found = 0
            try:
                await detail_page.goto(m_url, wait_until="domcontentloaded", timeout=25000)
                await detail_page.wait_for_timeout(1800)
                rows = await detail_page.locator("table tbody tr").all()
                for row in rows:
                    try:
                        rtxt = (await row.inner_text()).strip()
                        pm = re.search(r'([1-9][0-9]?,[0-9]{3},[0-9]{3})\s*원', rtxt)
                        dm = re.search(r'([0-9]{2}/[0-9]{2})\s*\([월화수목금토일]\)', rtxt)
                        if not pm or not dm:
                            continue
                        pnum = int(pm.group(1).replace(",", ""))
                        if pnum < 1000000 or pnum > 30000000:
                            continue
                        lines = [l.strip() for l in rtxt.split('\n') if is_valid_title(l.strip())]
                        sub_title = max(lines, key=len) if lines else m_title
                        if not is_france_product(sub_title, rtxt):
                            continue

                        sub_link = m_url
                        a_loc = row.locator("a[href]").first
                        if await a_loc.count() > 0:
                            shref = (await a_loc.get_attribute("href") or "").strip()
                            if not is_bad_href(shref):
                                sub_link = shref if shref.startswith("http") else base_domain + shref

                        dep_date = normalize_date(dm.group(1), sub_link, rtxt)
                        key = f"{sub_title}|{dep_date}|{pnum}"
                        if key in seen:
                            continue
                        seen.add(key)
                        products.append(build_product("롯데관광", sub_title, pnum, dep_date, sub_link, rtxt))
                        sub_found += 1
                    except Exception:
                        continue
            except Exception:
                pass

            if sub_found == 0 and m_title not in seen:
                seen.add(m_title)
                products.append(build_product(
                    "롯데관광", m_title, m_price,
                    normalize_date("", m_url, m_text), m_url, m_text
                ))
    finally:
        await detail_page.close()

    return products

async def extract_detail_url(card, title, agency_name, base_domain, fallback_url, api_jsons):
    nt = norm(title)
    norm_keys = [k for k in [nt[:10], nt[3:13], nt[-10:]] if len(k) >= 6]
    if norm_keys and agency_name in ("하나투어", "참좋은여행"):
        for data in api_jsons:
            found = find_code_in_json(data, norm_keys, agency_name)
            if found:
                return found

    try:
        anc = card.locator("xpath=ancestor-or-self::a[@href]").first
        if await anc.count() > 0:
            href = (await anc.get_attribute("href") or "").strip()
            if not is_bad_href(href):
                return href if href.startswith("http") else base_domain + href
    except Exception:
        pass

    try:
        links = await card.locator("a[href]").all()
        for a in links:
            href = (await a.get_attribute("href") or "").strip()
            if is_bad_href(href):
                continue
            return href if href.startswith("http") else base_domain + href
    except Exception:
        pass

    try:
        html = await card.inner_html()
        if agency_name == "참좋은여행":
            m = re.search(r'([A-Z]{2,4}[0-9]{3,5}-[0-9]{6}[A-Z0-9]{2,4})', html)
            if m:
                return f"https://www.verygoodtour.com/Product/PackageDetail?ProCode={m.group(1)}&PriceSeq=0"
    except Exception:
        pass

    return fallback_url

async def extract_generic(page, name, base_domain, api_jsons, seen):
    products = []
    selector = "li, div[class*='prod'], div[class*='item'], div[class*='card'], div[class*='goods'], div[class*='pdt'], article, tr"
    cards = await page.locator(selector).all()

    for card in cards:
        try:
            text = (await card.inner_text()).strip()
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
                if await t_loc.count() > 0:
                    cand = (await t_loc.inner_text()).strip()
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

            if title in seen or not is_france_product(title, text):
                continue
            seen.add(title)

            full_link = await extract_detail_url(card, title, name, base_domain, page.url, api_jsons)
            dep_date = normalize_date("", full_link, text)
            products.append(build_product(name, title, price_num, dep_date, full_link, text))
        except Exception:
            continue
    return products

async def goto_with_retry(page, url, name, attempts=3):
    """사이트 응답이 느릴 때(노랑풍선 등) 한 번의 시간 초과로 전체 수집이 0건이 되지 않도록 재시도."""
    last_err = None
    for i in range(attempts):
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=60000)
            return
        except Exception as e:
            last_err = e
            # 시간 초과여도 본문이 이미 그려졌다면 그대로 진행
            try:
                if len(await page.content()) > 20000 and await page.locator("body *").count() > 50:
                    print(f"[{name}] 페이지 로딩 지연, 이미 표시된 내용으로 진행")
                    return
            except Exception:
                pass
            print(f"[{name}] 페이지 열기 재시도 {i + 1}/{attempts}: {e}")
            await page.wait_for_timeout(5000)
    raise last_err

async def scrape_agency(browser, semaphore, agency):
    name = agency["name"]
    mode = agency.get("mode", "direct")
    base_domain = "/".join(agency["url"].split("/")[:3])
    products = []
    seen = set()
    api_jsons = []

    async with semaphore:
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="ko-KR",
            viewport={"width": 1920, "height": 1080}
        )
        await context.route("**/*", block_heavy_resources)
        page = await context.new_page()

        async def handle_response(res):
            try:
                ct = res.headers.get("content-type", "")
                if "json" in ct and res.status == 200:
                    api_jsons.append(await res.json())
            except Exception:
                pass

        page.on("response", handle_response)

        try:
            if mode == "paged":
                max_pages = agency.get("max_pages", 10)
                for p_num in range(1, max_pages + 1):
                    target_url = agency["url"].format(page=p_num)
                    await page.goto(target_url, wait_until="domcontentloaded", timeout=35000)
                    await page.wait_for_timeout(3500)
                    if p_num == 1:
                        await page.keyboard.press("Escape")
                    await page.mouse.wheel(0, 1500)
                    await page.wait_for_timeout(1500)

                    if name == "롯데관광":
                        page_items = await extract_lottetour(context, page, base_domain, seen)
                    else:
                        page_items = await extract_generic(page, name, base_domain, api_jsons, seen)

                    if not page_items:
                        break
                    products.extend(page_items)
            else:
                await goto_with_retry(page, agency["url"], name)
                await page.wait_for_timeout(4000)
                await page.keyboard.press("Escape")

                if mode == "search":
                    search_selectors = [
                        "input[name*='keyword' i]", "input[id*='keyword' i]", "input[name*='search' i]",
                        "input[placeholder*='검색']", "input[title*='검색']", "input[type='text']"
                    ]
                    for sel in search_selectors:
                        loc = page.locator(sel).first
                        if await loc.count() > 0 and await loc.is_visible():
                            await loc.fill(agency["query"], force=True)
                            await loc.press("Enter")
                            break
                    await page.wait_for_timeout(4500)

                max_scrolls = agency.get("max_scrolls", 10)
                prev_height = 0
                for _ in range(max_scrolls):
                    curr_height = await page.evaluate("document.body.scrollHeight")
                    await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                    await page.wait_for_timeout(1500)
                    if name == "교원투어":
                        has_more = page.locator("#has-more").first
                        if await has_more.count() > 0 and (await has_more.get_attribute("value") or "").lower() == "false":
                            break
                    new_height = await page.evaluate("document.body.scrollHeight")
                    if new_height == curr_height and new_height == prev_height:
                        break
                    prev_height = new_height

                if name == "모두투어":
                    products = await extract_modetour(page, api_jsons, seen)
                elif name == "교원투어":
                    products = await extract_kyowontour(page, api_jsons, seen)
                elif name == "한진관광":
                    products = await extract_hanjintravel(context, page, seen)
                elif name == "노랑풍선":
                    products = await extract_ybtour(page, seen)
                elif name == "혜초여행":
                    products = await extract_hyecho(page, api_jsons, seen)
                else:
                    products = await extract_generic(page, name, base_domain, api_jsons, seen)

            sample_url = products[0]["url"] if products else "없음"
            print(f"[{name}] 수집 완료: {len(products)}건 (JSON: {len(api_jsons)}개) | 샘플URL: {sample_url}")
        except Exception as e:
            print(f"[{name}] 오류 발생: {e}")
        finally:
            await context.close()

    return name, products

def is_within_7_days(first_seen_iso, now_dt):
    try:
        dt = datetime.fromisoformat(first_seen_iso)
        return (now_dt - dt) < timedelta(days=7)
    except Exception:
        return False

def build_tier_profile(items):
    cnt = len(items)
    if cnt == 0:
        return {
            "count": 0, "avg_price": 0,
            "single_pct": 0, "free_pct": 0, "domestic_air_pct": 0, "hotel_45_pct": 0,
            "region_counts": {r: 0 for r in REGION_RULES.keys()}
        }
    prices = [p["price_num"] for p in items if p.get("price_num", 0) > 0]
    avg_p = round(sum(prices) / len(prices)) if prices else 0
    single_cnt = sum(1 for p in items if p.get("type") == "프랑스 단독")
    free_cnt = sum(1 for p in items if (p.get("travel_style") or parse_travel_style(p.get("title", ""))) == "자유 포함(세미팩)")
    dom_cnt = sum(1 for p in items if p.get("airline") in DOMESTIC_AIRLINES)
    h45_cnt = sum(1 for p in items if p.get("hotel_grade") in ("5성급/특급", "4성급"))
    reg_counts = {r: 0 for r in REGION_RULES.keys()}
    for p in items:
        for r in (p.get("regions") or classify_regions(p.get("title", ""), "", p.get("cities"))):
            if r in reg_counts:
                reg_counts[r] += 1
    return {
        "count": cnt,
        "avg_price": avg_p,
        "single_pct": round((single_cnt / cnt) * 100, 1),
        "free_pct": round((free_cnt / cnt) * 100, 1),
        "domestic_air_pct": round((dom_cnt / cnt) * 100, 1),
        "hotel_45_pct": round((h45_cnt / cnt) * 100, 1),
        "region_counts": reg_counts
    }

def update_daily_history(all_products, exchange_rate, today_str):
    history_list = []
    if os.path.exists("history.json"):
        try:
            with open("history.json", "r", encoding="utf-8") as f:
                loaded = json.load(f)
                if isinstance(loaded, list):
                    history_list = loaded
        except Exception:
            history_list = []

    prices = [p["price_num"] for p in all_products if p.get("price_num", 0) > 0]
    avg_price = round(sum(prices) / len(prices)) if prices else 0
    min_price = min(prices) if prices else 0

    region_counts = {r: 0 for r in REGION_RULES.keys()}
    new_region_counts = {r: 0 for r in REGION_RULES.keys()}
    region_price_sum = {r: [] for r in REGION_RULES.keys()}
    type_counts = {"프랑스 단독": 0, "프랑스 멀티": 0}
    hotel_counts = {"5성급/특급": 0, "4성급": 0, "3성급": 0, "산장/알베르게": 0, "등급 미표기": 0}
    airline_groups = {"국적기": 0, "외항사": 0, "미표기": 0}
    style_counts = {"자유 포함(세미팩)": 0, "풀패키지": 0}
    condition_counts = {c: 0 for c in CONDITION_TAGS}
    today_new_count = 0
    price_drop_count = 0

    budget_items, mid_items, luxury_items = [], [], []

    for p in all_products:
        is_today = (p.get("first_seen") or "")[:10] == today_str
        if is_today:
            today_new_count += 1
        if p.get("price_diff", 0) < 0:
            price_drop_count += 1

        pnum = p.get("price_num", 0)
        if 0 < pnum < 4000000:
            budget_items.append(p)
        elif 4000000 <= pnum < 7000000:
            mid_items.append(p)
        elif pnum >= 7000000:
            luxury_items.append(p)

        regs = p.get("regions") or classify_regions(p.get("title", ""), "", p.get("cities"))
        for r in regs:
            if r in region_counts:
                region_counts[r] += 1
                if pnum > 0:
                    region_price_sum[r].append(pnum)
                if is_today:
                    new_region_counts[r] += 1

        t = p.get("type", "프랑스 단독")
        type_counts[t] = type_counts.get(t, 0) + 1

        h = p.get("hotel_grade", "등급 미표기")
        hotel_counts[h] = hotel_counts.get(h, 0) + 1

        a = p.get("airline", "항공사 미표기")
        if a in DOMESTIC_AIRLINES:
            airline_groups["국적기"] += 1
        elif a == "항공사 미표기":
            airline_groups["미표기"] += 1
        else:
            airline_groups["외항사"] += 1

        st = p.get("travel_style") or parse_travel_style(p.get("title", ""))
        style_counts[st] = style_counts.get(st, 0) + 1

        for cond in (p.get("conditions") or parse_conditions(p.get("title", ""))):
            if cond in condition_counts:
                condition_counts[cond] += 1

    avg_price_by_region = {
        r: (round(sum(vals) / len(vals)) if vals else 0)
        for r, vals in region_price_sum.items()
    }

    snapshot = {
        "date": today_str,
        "total_count": len(all_products),
        "new_count": today_new_count,
        "price_drop_count": price_drop_count,
        "eur_rate": exchange_rate.get("current") if exchange_rate else None,
        "avg_price": avg_price,
        "min_price": min_price,
        "region_counts": region_counts,
        "new_region_counts": new_region_counts,
        "avg_price_by_region": avg_price_by_region,
        "type_counts": type_counts,
        "hotel_counts": hotel_counts,
        "airline_groups": airline_groups,
        "style_counts": style_counts,
        "condition_counts": condition_counts,
        "tier_counts": {
            "실속형": len(budget_items),
            "스탠다드": len(mid_items),
            "럭셔리": len(luxury_items)
        },
        "tier_profiles": {
            "실속형": build_tier_profile(budget_items),
            "럭셔리": build_tier_profile(luxury_items)
        }
    }

    history_list = [h for h in history_list if h.get("date") != today_str]
    history_list.append(snapshot)
    history_list.sort(key=lambda x: x.get("date", ""))

    with open("history.json", "w", encoding="utf-8") as f:
        json.dump(history_list, f, ensure_ascii=False, indent=2)
    print(f"[히스토리 저장] {today_str} 스냅샷 영구 반영 (총 {len(history_list)}일 누적)")

def append_price_history(prev_hist, today_str, price_num):
    hist = list(prev_hist) if isinstance(prev_hist, list) else []
    if not price_num:
        return hist
    if hist and hist[-1].get("date") == today_str:
        hist[-1]["price"] = price_num
    elif not hist or hist[-1].get("price") != price_num:
        hist.append({"date": today_str, "price": price_num})
    return hist[-30:]

async def main():
    kst = timezone(timedelta(hours=9))
    now_dt = datetime.now(kst)
    today_str = now_dt.strftime("%Y-%m-%d")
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

    archive_map = {}
    if os.path.exists("archive.json"):
        try:
            with open("archive.json", "r", encoding="utf-8") as f:
                arch_data = json.load(f)
                arch_list = arch_data.get("products", []) if isinstance(arch_data, dict) else (arch_data if isinstance(arch_data, list) else [])
                for p in arch_list:
                    key = f"{p.get('agency')}|{p.get('title')}|{p.get('depart_date', '')}"
                    archive_map[key] = p
        except Exception:
            pass

    exchange_rate = fetch_eur_exchange_rate()
    all_products = []
    active_keys = set()
    scraped_agencies = set()

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        semaphore = asyncio.Semaphore(MAX_CONCURRENT_AGENCIES)
        tasks = [scrape_agency(browser, semaphore, agency) for agency in AGENCIES]
        results = await asyncio.gather(*tasks)

        for name, items in results:
            if len(items) > 0:
                scraped_agencies.add(name)
                for item in items:
                    key = f"{name}|{item['title']}|{item.get('depart_date', '')}"
                    active_keys.add(key)

                    prev = old_items_map.get(key) or archive_map.pop(key, None)
                    if prev:
                        fs = prev.get("first_seen") or (now_iso if prev.get("is_new") else expired_iso)
                        prev_price = prev.get("price_num", 0)
                        if prev_price > 0 and item["price_num"] != prev_price:
                            item["prev_price"] = prev_price
                            item["price_diff"] = item["price_num"] - prev_price
                        else:
                            item["prev_price"] = prev.get("prev_price", 0)
                            item["price_diff"] = prev.get("price_diff", 0)
                        item["price_history"] = append_price_history(prev.get("price_history"), today_str, item["price_num"])
                        if prev.get("detail_snapshot"):
                            item["detail_snapshot"] = prev["detail_snapshot"]
                    else:
                        fs = now_iso if len(old_items_map) > 0 else expired_iso
                        item["price_history"] = [{"date": today_str, "price": item["price_num"]}]

                    item["first_seen"] = fs
                    item["last_seen"] = today_str
                    item["is_new"] = is_within_7_days(fs, now_dt)
                    all_products.append(item)
            elif name in old_by_agency:
                print(f"[{name}] 0건 수집되어 기존 데이터 유지 (프랑스 검증 적용)")
                for old_item in old_by_agency[name]:
                    if not is_france_product(old_item.get("title", "")):
                        continue
                    key = f"{name}|{old_item.get('title')}|{old_item.get('depart_date', '')}"
                    active_keys.add(key)
                    fs = old_item.get("first_seen") or expired_iso
                    old_item["first_seen"] = fs
                    old_item["last_seen"] = old_item.get("last_seen") or today_str
                    old_item["is_new"] = is_within_7_days(fs, now_dt)
                    if not old_item.get("hotel_grade"):
                        old_item["hotel_grade"] = parse_hotel_grade(old_item.get("title", ""))
                    if not old_item.get("regions"):
                        old_item["regions"] = classify_regions(old_item.get("title", ""), "", old_item.get("cities"))
                    if not old_item.get("travel_style"):
                        old_item["travel_style"] = parse_travel_style(old_item.get("title", ""))
                    if not old_item.get("days"):
                        nights, days, dlabel = parse_duration(old_item.get("title", ""))
                        old_item["nights"] = nights
                        old_item["days"] = days
                        old_item["duration_label"] = dlabel
                        old_item["price_per_day"] = round(old_item.get("price_num", 0) / days) if days > 0 else 0
                    if "conditions" not in old_item:
                        old_item["conditions"] = parse_conditions(old_item.get("title", ""))
                    if not old_item.get("price_history"):
                        old_item["price_history"] = [{"date": today_str, "price": old_item.get("price_num", 0)}]
                    all_products.append(old_item)

        # 사라진 상품은 archive_map으로 이동 (현재 상품과 절대 중복되지 않음)
        newly_archived = 0
        for key, old_item in old_items_map.items():
            if old_item.get("agency") in scraped_agencies and key not in active_keys:
                old_item["is_new"] = False
                old_item["archived_at"] = today_str
                old_item["last_seen"] = old_item.get("last_seen") or today_str
                archive_map[key] = old_item
                newly_archived += 1

        # 상세 스냅샷이 없는 신규 상품에 한해 최초 1회만 상세 페이지 수집 (회당 최대 40건)
        def needs_detail(it):
            snap = it.get("detail_snapshot")
            if not snap:
                return True
            # 항공사·IN/OUT 정보가 없는 기존 스냅샷은 실제 상세 페이지가 있는 상품에 한해 재수집
            return snap.get("flight_v") != FLIGHT_PARSE_VERSION and is_detail_url(it.get("url", ""))
        # 항공사 미표기 → IN/OUT 미확보 순으로 우선 처리
        need_detail = sorted(
            [item for item in all_products if needs_detail(item)],
            key=lambda it: (it.get("airline") != "항공사 미표기", bool(it.get("in_city")))
        )[:MAX_DETAIL_FETCH_PER_RUN]
        if need_detail:
            print(f"[상세 스냅샷] 신규 {len(need_detail)}건 표준 폼 수집 시작...")
            detail_sem = asyncio.Semaphore(MAX_CONCURRENT_AGENCIES)
            detail_tasks = [fetch_detail_snapshot(browser, detail_sem, item, today_str) for item in need_detail]
            snapshots = await asyncio.gather(*detail_tasks)
            for item, snap in zip(need_detail, snapshots):
                item["detail_snapshot"] = snap
            print(f"[상세 스냅샷] {len(need_detail)}건 수집 완료")

        # 상세 페이지에서 읽은 항공사·IN/OUT을 상품에 반영
        for item in all_products:
            snap = item.get("detail_snapshot") or {}
            if snap.get("airline") and item.get("airline") in ("항공사 미표기", "국적기", "직항", "", None):
                item["airline"] = snap["airline"]
                item["airlines"] = [snap["airline"]]
            if snap.get("in_city"):
                item["in_city"] = snap["in_city"]
            if snap.get("out_city"):
                item["out_city"] = snap["out_city"]
            if item.get("airline") and item["airline"] != "항공사 미표기" and not item.get("airlines"):
                item["airlines"] = [a for a in re.split(r'\s*·\s*', item["airline"]) if a]
        miss_air = sum(1 for it in all_products if it.get("airline") == "항공사 미표기")
        has_io = sum(1 for it in all_products if it.get("in_city") or it.get("out_city"))
        print(f"[항공·IN/OUT] 항공사 미표기 {miss_air}/{len(all_products)}건 · IN/OUT 확보 {has_io}/{len(all_products)}건")

        await browser.close()

    result = {
        "updated_at": now_str,
        "count": len(all_products),
        "exchange_rate": exchange_rate,
        "products": all_products
    }
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    archived_list = sorted(
        archive_map.values(),
        key=lambda x: (x.get("archived_at") or "", x.get("depart_date") or ""),
        reverse=True
    )
    archive_result = {
        "updated_at": now_str,
        "count": len(archived_list),
        "products": archived_list
    }
    with open("archive.json", "w", encoding="utf-8") as f:
        json.dump(archive_result, f, ensure_ascii=False, indent=2)

    update_daily_history(all_products, exchange_rate, today_str)
    print(f"전체 수집 완료: 현재 {len(all_products)}건 | 보관함(과거) {len(archived_list)}건 (신규 보관 {newly_archived}건)")

if __name__ == "__main__":
    asyncio.run(main())
