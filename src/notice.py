"""카카오톡 단체방 공지 문체의 전파 문안(본사 화면용).

문체는 안전경영팀이 실제로 올린 공지에서 뽑은 규칙(2026-12-09 사용자 학습자료)을 따른다:
■ 공지드립니다 → 원인·위험 문단 → 현장 요청 문단 → 【제목】 → ① 특보현황(현장권) ② 기상현황
③ 예상 강수시간 ④ 현장 조치사항 → 맺음 → 감사합니다.
현장 이름 대신 현장권(설계 2026-10-22 notice-examples 1장)으로 묶는다. 실명·연락처는 넣지 않는다.
조치 항목은 기상청 특보 또는 관측 상황이 있을 때만 붙고, '기준 도달' 같은 등급어는 쓰지 않는다.
"""

from datetime import datetime

from src.intensity import DRIZZLE_MAX_MM, fmt_number, is_snow, rain_term, wind_term

WRAP_WIDTH = 22  # 카톡 한 줄 글자 수(어절 단위로 끊는다)

HEAT, COLD, RAIN, SNOW, WIND = "폭염", "한파", "호우", "대설", "강풍"
CATEGORY_ORDER = [RAIN, SNOW, COLD, WIND, HEAT]
_WARNING_CATEGORIES = {"폭염": [HEAT], "한파": [COLD], "호우": [RAIN], "대설": [SNOW], "강풍": [WIND],
                       "태풍": [RAIN, WIND]}

_CHECK = {HEAT: "체감온도", COLD: "기온", RAIN: "강수", SNOW: "적설", WIND: "풍속"}
_MEASURE = {HEAT: "온열질환 예방조치", COLD: "한랭질환 예방조치", RAIN: "수방 조치",
            SNOW: "대설·결빙 대비 조치", WIND: "강풍 대비 조치"}
_MANAGE = {HEAT: "온열질환 예방관리", COLD: "한랭질환 예방관리", RAIN: "현장 수방관리",
           SNOW: "동절기 안전관리", WIND: "강풍 안전관리"}

# 위험별 단골 조치(사내 공지 원문 표현). 대설·한파는 사내 샘플이 없어 고용노동부 대설 대비
# 점검항목·한파 3대 기본수칙을 바탕으로 한 문구다(샘플을 받으면 바꾼다).
ACTIONS = {
    RAIN: ["배수로, 집수정, 침사지 사전 점검",
           "양수기 등 수방장비 작동상태 확인",
           "사면·흙막이·굴착부 등 취약구간 점검",
           "침수 우려 구역 내 장비 안전지대 이동"],
    SNOW: ["TBM 시 대설·결빙 안전수칙 전파",
           "가설구조물(지붕·캐노피·가설통로)\n   적설 점검 및 보강",
           "붕괴 우려 장소 작업중지 및 출입통제",
           "결빙·미끄럼 우려 구간 제설 및 출입통제",
           "제설자재·장비 보유량 및 가동상태 점검"],
    COLD: ["TBM 시 한랭질환 예방수칙 전파",
           "방한복·따뜻한 물·난방 휴게시설 확보",
           "보온양생 시 질식·화재 예방",
           "동파 우려 배관·설비 보온",
           "취약근로자 건강상태 수시 확인"],
    WIND: ["강풍 대비 가설물·자재 결속 확인",
           "타워크레인 등 양중작업 제한 여부 확인",
           "감전·전도 사고 예방 점검"],
    HEAT: ["TBM 시 온열질환 예방수칙 전파",
           "작업 전·중 체감온도 확인",
           "물·냉방장치·휴식·보냉장구 제공상태 확인",
           "체감온도 33℃ 이상 작업장소\n  : 매 2시간 이내 20분 이상 휴식",
           "14시~17시 옥외작업 최소화 검토",
           "취약근로자 건강상태 수시 확인",
           "이상증상 발생 시 즉시 작업중지"],
}
_SHARED_TAIL = "비상연락망 유지 및 상황 공유"  # 호우·대설·강풍 공통 마지막 항목
STOP_WORK = ["※ 위험이 판단되는 경우 '작업중지권'을", "   적극 행사하여 주시기 바랍니다."]

_PROVINCES = [  # (정식명 머리, 약칭) — 북→남 순서
    ("서울", "서울"), ("인천", "인천"), ("경기", "경기"), ("강원", "강원"), ("충청북", "충북"), ("충북", "충북"),
    ("세종", "세종"), ("대전", "대전"), ("충청남", "충남"), ("충남", "충남"), ("전북", "전북"), ("전라북", "전북"),
    ("광주", "광주"), ("전라남", "전남"), ("전남", "전남"), ("경상북", "경북"), ("경북", "경북"), ("대구", "대구"),
    ("울산", "울산"), ("경상남", "경남"), ("경남", "경남"), ("부산", "부산"), ("제주", "제주"),
]
_ORDER = ["서울", "인천", "경기", "강원", "충북", "세종", "대전", "충남", "전북", "광주", "전남",
          "경북", "대구", "울산", "경남", "부산", "제주"]
_METRO = {"서울", "인천", "세종", "대전", "광주", "대구", "울산", "부산"}
_CAPITAL = {"서울", "인천", "경기"}


# ---------------------------------------------------------------- 공통 도구

def wrap(text, width=WRAP_WIDTH):
    """어절 단위로 width 글자 안팎에서 줄을 나눈다(어절 중간에서 끊지 않는다)."""
    lines, current = [], ""
    for word in text.split():
        if current and len(current) + 1 + len(word) > width:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}" if current else word
    if current:
        lines.append(current)
    return lines


def _subject(word):
    last = ord(word[-1]) - 0xAC00
    return "이" if 0 <= last < 11172 and last % 28 else "가"


def _has_data(view):
    return view["state"] != "missing" and bool(view.get("now"))


def _official(warning):
    return warning.get("kind") != "예비특보"


def _precip(now):
    pty = (now or {}).get("pty")
    if is_snow(pty):
        return "snow"
    if ((now or {}).get("rain_mm") or 0) >= DRIZZLE_MAX_MM or (pty and pty != "없음"):
        return "rain"
    return None


def _mm(rain):
    return f"{fmt_number(rain)}mm" if rain >= DRIZZLE_MAX_MM else f"{DRIZZLE_MAX_MM}mm 미만"


def categories(view):
    """이 현장에 해당하는 위험(특보 제목 + 관측 상황). 순서는 CATEGORY_ORDER."""
    found = set()
    for warning in view["warnings"]:
        if not _official(warning):
            continue  # 예비특보는 발효가 아니므로 조치 항목을 붙이지 않는다
        title = warning.get("title") or ""
        for word, cats in _WARNING_CATEGORIES.items():
            if word in title:
                found.update(cats)
    now = view.get("now") or {}
    kind = _precip(now)
    if kind == "snow":
        found.add(SNOW)
    elif kind == "rain" and (now.get("rain_mm") or 0) >= DRIZZLE_MAX_MM:
        found.add(RAIN)
    if wind_term(now.get("wind")) in ("강한 바람", "매우 강한 바람"):
        found.add(WIND)
    return [c for c in CATEGORY_ORDER if c in found]


# ---------------------------------------------------------------- 현장권

def _province(region):
    head = (region or "").split(" ")[0]
    for prefix, short in _PROVINCES:
        if head.startswith(prefix):
            return short
    return None


def _city(region):
    parts = (region or "").split(" ")
    if len(parts) < 2:
        return None
    name = parts[1]
    return name[:-1] if len(name) > 2 and name[-1] in "시군구" else name


def region_groups(sites):
    """[(현장권 이름, [현장…])] 북→남. 지역을 모르는 현장은 "○○ 현장"으로 따로 둔다."""
    buckets, unknown = {}, []
    for site in sites:
        province = _province(site.get("region"))
        if not province:
            unknown.append(site)
            continue
        key = "수도권" if province in _CAPITAL else province
        buckets.setdefault(key, []).append((province, site))
    groups = []
    for key in sorted(buckets, key=lambda k: _ORDER.index("서울" if k == "수도권" else k)):
        members = buckets[key]
        provinces = []
        for province, _ in members:
            if province not in provinces:
                provinces.append(province)
        if key == "수도권":
            metros = [p for p in ("서울", "인천") if p in provinces]
            if metros:
                label = "·".join(metros + (["경기"] if "경기" in provinces else [])) + "권"
            else:
                label = f"경기 {_cities(members)}권"
        elif key in _METRO:
            label = f"{key}권"
        else:
            label = f"{key} {_cities(members)}권"
        groups.append((label, [site for _, site in members]))
    groups += [(f"{s['short']} 현장", [s]) for s in unknown]
    return groups


def _cities(members):
    names = []
    for _, site in members:
        city = _city(site.get("region")) or site["short"]
        if city not in names:
            names.append(city)
    return "·".join(names)


# ---------------------------------------------------------------- 문단

def _hour(iso):
    return f"{datetime.fromisoformat(iso).hour:02d}시"


def _detail(group, warned_cats):
    """현장권 묶음의 대표 관측값(가장 위험한 값). 없으면 None."""
    live = [s for s in group if _has_data(s)]
    if not live:
        return None
    parts = []
    if HEAT in warned_cats:
        top = max(live, key=lambda s: s["now"].get("feels") if s["now"].get("feels") is not None else -99)
        if top["now"].get("feels") is not None:
            parts.append(f"체감온도 {fmt_number(top['now']['feels'])}℃")
    if COLD in warned_cats:
        low = min(live, key=lambda s: s["now"].get("temp") if s["now"].get("temp") is not None else 99)
        if low["now"].get("temp") is not None:
            parts.append(f"기온 {fmt_number(low['now']['temp'])}℃")
    snowy = [s for s in live if _precip(s["now"]) == "snow"]
    rainy = [s for s in live if _precip(s["now"]) == "rain"]
    if snowy:
        parts.append("눈 관측 중")
    if rainy:
        mm = max(s["now"].get("rain_mm") or 0 for s in rainy)
        parts.append(f"시간당 {_mm(mm)} 비")
    if WIND in warned_cats:
        top = max(live, key=lambda s: s["now"].get("wind") or 0)
        if top["now"].get("wind"):
            parts.append(f"바람 {fmt_number(top['now']['wind'])}m/s")
    if not parts:
        return None
    at = max(datetime.fromisoformat(s["as_of"]) for s in live)
    return f"{' / '.join(parts)}({at.hour:02d}시 관측)"


def _label(group, single):
    return f"{group[0]['short']} 현장" if single else None


def _warning_section(sites, warnings_ok, single):
    """① 당사 현장 관련 특보현황: 같은 특보를 받은 현장끼리만 현장권으로 묶는다."""
    by_titles = {}
    for site in sites:
        official = tuple(w["title"] for w in site["warnings"] if _official(w))
        preliminary = tuple(f"{w['title']}" if "예비" in (w.get("title") or "") else f"예비특보({w['title']})"
                            for w in site["warnings"] if not _official(w))
        if official or preliminary:
            by_titles.setdefault((official, preliminary), []).append(site)
    lines = []
    for (official, preliminary), members in by_titles.items():
        cats = categories({"warnings": [{"title": t} for t in official], "now": {}})
        for label, group in ([(_label(members, True), members)] if single else region_groups(members)):
            lines.append(f"ㅇ {label}")
            if official:
                lines.append(f"  : {'·'.join(official)} 발효")
            if preliminary:
                lines.append(f"  : {'·'.join(preliminary)} 발표")
            detail = _detail(group, cats)
            if detail:
                lines.append(f"  : {detail}")
    if not warnings_ok:
        lines.append("※ 기상청 특보는 이번에 확인하지 못했습니다.")
    return lines


def _weather_section(sites, single, ref_date=None):
    """② 주요 현장권 기상현황: 특보가 없는데 비·눈이 관측된 현장."""
    wet = [s for s in sites if _has_data(s) and _precip(s["now"])
           and not any(_official(w) for w in s["warnings"])]
    lines = []
    for label, group in ([(_label(wet, True), wet)] if single and wet else region_groups(wet)):
        snowy = [s for s in group if _precip(s["now"]) == "snow"]
        rainy = [s for s in group if _precip(s["now"]) == "rain"]
        lines.append(f"ㅇ {label}")
        if snowy:
            lines.append("  : 눈 관측 중")
        if rainy:
            mm = max(s["now"].get("rain_mm") or 0 for s in rainy)
            term = rain_term(mm) or "빗방울"
            lines.append(f"  : {term} 관측 중(시간당 {_mm(mm)})")
        if single and group[0].get("hourly"):
            from src.narrative import _forecast_rain_phrase
            phrase = _forecast_rain_phrase(group[0]["hourly"], ref_date)
            lines.append(f"  : 예보 {phrase}" if phrase else "  : 12시간 안에 비 예보 없음")
    return lines


def _forecast_section(sites, single, ref_date, horizon=12):
    """③ 예상 강수시간: 지금은 비·눈이 없고 12시간 안에 비 예보가 있는 현장."""
    from src.narrative import _hour_label  # 날짜 표기(내일 3시)를 요약 문장과 같게

    starts = {}
    for site in sites:
        if not _has_data(site) or _precip(site["now"]):
            continue
        wet = next((h for h in (site.get("hourly") or [])[:horizon] if (h.get("rain_mm") or 0) > 0), None)
        if wet:
            first, members = starts.get(_hour_label(wet["at"], ref_date), (wet["at"], []))
            starts[_hour_label(wet["at"], ref_date)] = (min(first, wet["at"]), members + [site])
    lines = []
    for start, (_, members) in sorted(starts.items(), key=lambda kv: kv[1][0]):
        groups = [(_label(members, True), members)] if single else region_groups(members)
        for label, _ in groups:
            lines.append(f"▶ {label} : {start}부터")
    return lines


def _action_section(cats):
    items = []
    for cat in cats:
        for item in ACTIONS[cat]:
            if item not in items:
                items.append(item)
    if any(c in cats for c in (RAIN, SNOW, WIND)):
        items.append(_SHARED_TAIL)
    return [f"ㅇ {item}" for item in items]


def _join(words):
    return " 및 ".join(words)


def _title(cats, warned_cats):
    if len(cats) > 1:
        return "금일 기상상황 및 현장 안전관리"
    cat = cats[0]
    head = f"{cat}특보" if cat in warned_cats else "기상현황"
    return f"금일 {head} 및 {_MANAGE[cat]}"


# ---------------------------------------------------------------- 문안

def build(sites, warnings_ok=True, now=None, single=False):
    """전파 문안 한 편. sites는 화면용 현장 항목 목록(single이면 한 곳)."""
    live = [s for s in sites if _has_data(s)]
    lines = ["■ 공지드립니다.", ""]
    if not live:
        target = f"{sites[0]['name']} 현장은" if single and sites else "이번 수집에서"
        lines += wrap(f"{target} 관측 자료를 받지 못했습니다. 각 현장에서 기상 상황을 직접 확인하여 주시기 바랍니다.")
        warned = [s for s in sites if any(_official(w) for w in s["warnings"])]
        if warned:
            cats = [c for c in CATEGORY_ORDER if any(c in categories(s) for s in warned)]
            lines += ["", "① 당사 현장 관련 특보현황", ""] + _warning_section(sites, warnings_ok, single)
            lines += ["", "② 현장 조치사항", ""] + _action_section(cats)
        return "\n".join(lines + ["", "감사합니다."])

    at = max(datetime.fromisoformat(s["as_of"]) for s in live)
    ref_date = now.date() if now else at.date()
    cats = [c for c in CATEGORY_ORDER if any(c in categories(s) for s in sites)]
    warned_sites = [s for s in sites if any(_official(w) for w in s["warnings"])]
    announced = [s for s in sites if s["warnings"]]
    preliminary = []
    for site in announced:
        for w in site["warnings"]:
            title = w["title"] if "예비" in (w.get("title") or "") else f"예비특보({w['title']})"
            if not _official(w) and title not in preliminary:
                preliminary.append(title)
    warned_titles = []
    for site in warned_sites:
        for w in site["warnings"]:
            if _official(w) and w["title"] not in warned_titles:
                warned_titles.append(w["title"])
    warned_cats = categories({"warnings": [{"title": t} for t in warned_titles], "now": {}})
    where = (f"{sites[0]['short']} 현장 소재 지역에" if single
             else "당사 현장 소재 지역에" if len(warned_sites) == len(sites) else "당사 현장 소재 일부 지역에")

    # 원인·위험 문단
    if warned_titles:
        lead = f"금일 기상청 기준, {where} {'·'.join(warned_titles)}{_subject(warned_titles[-1])} 발효 중입니다."
    elif cats:
        kinds = []
        if any(_precip(s["now"]) == "snow" for s in live):
            kinds.append("눈")
        if any(_precip(s["now"]) == "rain" for s in live):
            kinds.append("비")
        what = "·".join(kinds) or "강한 바람"
        place = f"{sites[0]['short']} 현장에" if single else "당사 현장 일부에"
        lead = f"금일 {at.hour:02d}시 관측 기준, {place} {what}{_subject(what)} 관측되고 있습니다."
    elif warnings_ok:
        lead = f"금일 기상청 기준, {where.replace('일부 ', '')} 발효 중인 기상특보는 없습니다."
    else:
        lead = "기상청 특보는 이번에 확인하지 못했습니다. 작업 전 기상특보 발효현황을 직접 확인하여 주시기 바랍니다."
    lines += wrap(lead)
    if not warnings_ok and not announced and (warned_titles or cats):
        lines += ["", "※ 기상청 특보는 이번에 확인하지 못했습니다."]
    if preliminary:
        lines += wrap(f"{'또한' if warned_titles else '다만'} 기상청 {'·'.join(preliminary)}{_subject(preliminary[-1])} 발표되었습니다.")

    sections = []
    warning_lines = _warning_section(sites, warnings_ok, single)
    if announced:
        sections.append(("당사 현장 관련 특보현황", warning_lines))
    weather = _weather_section(sites, single, ref_date)
    if weather:
        sections.append(("주요 현장권 기상현황" if not single else "현장 기상현황", weather))
    forecast = _forecast_section(sites, single, ref_date)
    if forecast:
        sections.append(("예상 강수시간", forecast))

    if not cats:
        # 특보·뚜렷한 비가 없으면 짧게: 관측 시각과(있으면) 비 예보만.
        lines.append(f"({at.month}/{at.day} {at.hour:02d}시 관측 기준)")
        for number, (title, body) in zip("①②③", sections):
            lines += ["", f"{number} {title}", ""] + body
        lines += _failed(sites)
        return "\n".join(lines + ["", "감사합니다."])

    checks = "·".join(_CHECK[c] for c in cats)
    if checks.endswith(("강수", "적설")):
        checks += " 상황"
    who = "현장에서는" if single else "각 현장에서는"
    measures = _join([_MEASURE[c] for c in cats])
    lines += [""] + wrap(f"{who} 작업 전 {checks} 및 기상특보 발효현황을 확인하시고, "
                         f"{measures}{'를' if not _has_final(measures) else '을'} 철저히 이행하여 주시기 바랍니다.")
    lines += ["", f"【{_title(cats, warned_cats)}】"]
    sections.append(("현장 조치사항", _action_section(cats)))
    for number, (title, body) in zip("①②③④⑤", sections):
        lines += ["", f"{number} {title}", ""] + body
    if warned_sites:
        lines += [""] + STOP_WORK
    lines += _failed(sites)
    lines += [""] + wrap(f"{who} {measures}{_subject(measures)} 형식적으로 운영되지 않도록 "
                         "현장 여건에 맞게 관리하여 주시기 바랍니다.")
    return "\n".join(lines + ["", "감사합니다."])


def _has_final(word):
    last = ord(word[-1]) - 0xAC00
    return 0 <= last < 11172 and last % 28 != 0


def _failed(sites):
    lines = []
    failed = sum(1 for s in sites if s["state"] != "ok")
    live = [s for s in sites if _has_data(s)]
    if failed and live and len(sites) > 1:
        lines.append(f"※ {failed}개 현장은 이번 수집에 실패했습니다.")
    no_forecast = sum(1 for s in live if not s.get("hourly"))
    if no_forecast:
        lines.append("※ 기상청 예보 자료 없음" if len(sites) == 1
                     else f"※ {no_forecast}개 현장은 기상청 예보 자료를 받지 못했습니다.")
    return [""] + lines if lines else []
