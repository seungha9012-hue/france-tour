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
    """매일 1건씩 트렌드 분석용 요약 스냅샷을 history.json에 영구 누적"""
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
    today_new_count = 0

    budget_items, mid_items, luxury_items = [], [], []

    for p in all_products:
        is_today = (p.get("first_seen") or "")[:10] == today_str
        if is_today:
            today_new_count += 1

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

    avg_price_by_region = {
        r: (round(sum(vals) / len(vals)) if vals else 0)
        for r, vals in region_price_sum.items()
    }

    snapshot = {
        "date": today_str,
        "total_count": len(all_products),
        "new_count": today_new_count,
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
