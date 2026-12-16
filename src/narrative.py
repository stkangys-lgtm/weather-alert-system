"""현장·전국 요약 문장과 전파 문안을 만든다.

등급어("선제", "기준 도달" 등)를 쓰지 않고 관측값과 예보값을 판단어 없이 나란히 적는다.
세기 표현은 src.intensity의 기상청 예보용어만 쓴다.
"""

from datetime import datetime, timedelta

from src import notice
from src.intensity import DRIZZLE_MAX_MM, fmt_number, is_snow, rain_term, wind_term

FORBIDDEN_WORDS = ("선제", "기준 도달", "주의 단계", "경계 단계")
FORECAST_HORIZON_HOURS = 12
NO_DATA = "관측 자료를 받지 못했습니다."
NO_FORECAST = "예보 자료가 없습니다."  # 예보를 받지 못한 현장을 "비 예보 없음"으로 적지 않는다


def contains_forbidden(text):
    return [word for word in FORBIDDEN_WORDS if word in (text or "")]


def _hour_label(iso, ref_date):
    at = datetime.fromisoformat(iso)
    if at.date() == ref_date:
        prefix = ""
    elif at.date() == ref_date + timedelta(days=1):
        prefix = "내일 "
    else:
        prefix = f"{at.month}/{at.day} "
    return f"{prefix}{at.hour}시"


def _rain_mm(hour):
    return hour.get("rain_mm") or 0


def _first_rain(hourly):
    return next((h for h in hourly if _rain_mm(h) > 0), None)


def _mm_text(label):
    """rain_label → 단위를 붙인 문구. "<1"→"1mm 미만", "50 이상"→"50mm 이상", "30~50"→"30~50mm"."""
    if label == "<1":
        return "1mm 미만"
    if label.endswith(" 이상"):
        return f"{label[:-3]}mm 이상"
    return f"{label}mm"


def _forecast_rain_phrase(hourly, ref_date):
    wet = [h for h in hourly[:FORECAST_HORIZON_HOURS] if _rain_mm(h) > 0]
    if not wet:
        return None
    start, end = _hour_label(wet[0]["at"], ref_date), _hour_label(wet[-1]["at"], ref_date)
    span = start if start == end else f"{start}~{end}"
    if {h["rain_label"] for h in wet} == {"<1"}:
        amount = "1mm 미만"
    else:
        amount = f"최대 {_mm_text(max(wet, key=_rain_mm)['rain_label'])}"
    return f"{span} {amount}"


def _ref_date(view, now):
    """예보 시각("내일 3시")을 셀 기준일. 생성 시각이 주어지면 그날, 아니면 관측일."""
    return now.date() if now else datetime.fromisoformat(view["as_of"]).date()


def _lead(view, ref_date):
    if view["state"] == "ok":
        return "지금"
    at = datetime.fromisoformat(view["as_of"])
    day = "" if at.date() == ref_date else f"{at.month}/{at.day} "
    return f"{day}{at.hour}시 관측 기준"


PRELIMINARY = "예비특보"


def is_official_warning(warning):
    return warning.get("kind") != PRELIMINARY


def _preliminary_label(warning):
    title = warning.get("title") or ""
    return title if PRELIMINARY in title else f"{PRELIMINARY}({title})"


def _warning_titles(view):
    """(발효 중인 기상특보 제목들, 발표된 예비특보 표기들). 예비특보는 발효가 아니라 발표로 구분한다."""
    official = "·".join(w["title"] for w in view["warnings"] if is_official_warning(w))
    preliminary = "·".join(_preliminary_label(w) for w in view["warnings"] if not is_official_warning(w))
    return official, preliminary


def _warning_sentences(view):
    official, preliminary = _warning_titles(view)
    parts = []
    if official:
        parts.append(f"기상청 {official} 발효 중.")
    if preliminary:
        parts.append(f"기상청 {preliminary} 발표.")
    return parts


def _has_data(view):
    return view["state"] != "missing" and bool(view.get("now"))


def _subject(word):
    """받침에 맞는 주격 조사: 비가, 빗방울이, 눈이."""
    last = ord(word[-1]) - 0xAC00
    return "이" if 0 <= last < 11172 and last % 28 else "가"


def precipitation(observed):
    """관측 강수 → None / "rain" / "snow". 강수량이 0이어도 강수형태가 있으면 내리기 시작한 것으로 본다."""
    pty = (observed or {}).get("pty")
    if is_snow(pty):
        return "snow"
    if ((observed or {}).get("rain_mm") or 0) >= DRIZZLE_MAX_MM or (pty and pty != "없음"):
        return "rain"
    return None


def _amount(rain):
    return f"{fmt_number(rain)}mm" if rain >= DRIZZLE_MAX_MM else f"{DRIZZLE_MAX_MM}mm 미만"


def _observed_phrase(observed):
    """"시간당 31mm(관측)의 매우 강한 비" / "눈(관측), 1시간 강수량 2mm". 강수가 없으면 None."""
    kind = precipitation(observed)
    rain = observed.get("rain_mm") or 0
    if kind == "snow":
        return f"{observed['pty']}(관측), 1시간 강수량 {_amount(rain)}"
    if kind == "rain":
        return f"시간당 {_amount(rain)}(관측)의 {rain_term(rain) or '빗방울'}"
    return None


def _forecast_while_wet(hourly, ref):
    if not hourly:
        return NO_FORECAST
    phrase = _forecast_rain_phrase(hourly, ref)
    return f"예보는 {phrase}." if phrase else "예보상 12시간 안에 비 예보가 없습니다."


def _forecast_while_dry(hourly, ref):
    if not hourly:
        return NO_FORECAST
    wet = _first_rain(hourly)
    return f"예보상 {_hour_label(wet['at'], ref)}부터 비(강수확률 {wet['pop']}%)." if wet else "24시간 안에 비 예보가 없습니다."


def site_summary(view, now=None):
    """now(생성 시각)는 수집 실패로 이어받은 전날 관측일 때 날짜를 바르게 적는 데 쓴다."""
    if not _has_data(view):
        return " ".join(_warning_sentences(view) + [NO_DATA])
    ref = _ref_date(view, now)
    observed = view["now"]
    parts = _warning_sentences(view)
    observed_phrase = _observed_phrase(observed)
    if observed_phrase:
        parts.append(f"{_lead(view, ref)} {observed_phrase}.")
        parts.append(_forecast_while_wet(view["hourly"], ref))
    else:
        parts.append("지금은 비가 없습니다." if view["state"] == "ok" else f"{_lead(view, ref)} 비가 없습니다.")
        parts.append(_forecast_while_dry(view["hourly"], ref))
    wind = observed.get("wind")
    term = wind_term(wind)
    if term:
        parts.append(f"바람 {fmt_number(wind)}m/s({term}).")
    return " ".join(parts)


def _next_hours_phrase(hourly):
    upcoming = hourly[:3]
    if not upcoming:
        return ""
    peak = max(upcoming, key=_rain_mm)
    if _rain_mm(peak) == 0:
        return ", 예보는 비 없음"
    return f", 예보는 {_mm_text(peak['rain_label'])}"


def national_summary(sites, warnings_ok, now=None):
    live = [s for s in sites if _has_data(s)]
    wet = sorted((s for s in live if precipitation(s["now"])), key=lambda s: -(s["now"].get("rain_mm") or 0))
    parts = []
    if not live:
        parts.append(NO_DATA)
    elif wet:
        top, others = wet[0], wet[1:]
        when = _lead(top, _ref_date(top, now))
        parts.append(f"{top['short']}에 {when} {_observed_phrase(top['now'])}{_next_hours_phrase(top['hourly'])}.")
        counts = [f"{n}곳에 {word}" for word, n in
                  (("비", sum(1 for s in others if precipitation(s["now"]) == "rain")),
                   ("눈", sum(1 for s in others if precipitation(s["now"]) == "snow"))) if n]
        if counts:
            parts.append(f"그 밖에 {', '.join(counts)}.")
    else:
        parts.append("비 오는 현장은 없습니다.")
    warned = sum(1 for s in sites if any(is_official_warning(w) for w in s["warnings"]))
    announced = sum(1 for s in sites if any(not is_official_warning(w) for w in s["warnings"]))
    if not warnings_ok:
        parts.append("기상청 특보는 확인하지 못했습니다.")
    else:
        if warned:
            parts.append(f"기상청 특보가 {warned}개 현장에 발효 중입니다.")
        elif live:
            parts.append("기상청 특보는 없습니다.")
        if announced:
            parts.append(f"예비특보는 {announced}개 현장에 발표되어 있습니다.")
    failed = sum(1 for s in sites if s["state"] != "ok")
    if failed and live:
        parts.append(f"{failed}개 현장은 이번 수집에 실패했습니다.")
    return " ".join(parts)


def site_notice(view, now=None):
    """현장 1곳 전파 문안(카톡 공지 문체, src.notice)."""
    return notice.build([view], True, now, single=True)


def national_notice(sites, warnings_ok, now=None):
    """전 현장 전파 문안(카톡 공지 문체, 현장권으로 묶음, src.notice)."""
    return notice.build(sites, warnings_ok, now)
