"""Google Sheets 기록 구성(2026-12-17 사용자 결정).

- `기상기록_연도`: 수집할 때마다 현장별 관측 1줄(기온·체감온도·법정상태 등).
- `폭염기록_연도`: 기상청 격자 체감온도가 31℃ 이상인 날 현장별 1줄(그날 최고값). 현장 실측 체감온도·
  측정시각·조치사항·확인자 칸은 비워 두고 현장이 채운다 — 안전보건규칙 제562조제2항은 "작업장소에서
  측정한 체감온도 및 조치사항"을 일자별로 기록해 그 해 12월 31일까지 보관하라고 정하므로, 공공 격자값은
  참고일 뿐 법정 기록을 대신하지 않는다(legal/ 매트릭스 2.2절).
- 예보 이력(옛 `예보기록`)은 더 쌓지 않는다: 매 실행 같은 예보를 다시 적어 파일 칸 한도(2천만 칸)를
  채웠다(2026-11-16 기록 멈춤). 예보는 공개 화면 자료(latest.json)로 본다.
- 이름 끝이 `_연도`인 탭은 그 연도가 2년 전 이하가 되면 지운다(예: 2028년 1월에 `_2026` 탭 삭제).
  모든 기록이 적어도 1년, 그리고 법정 보관기한(그 해 12월 31일)보다 오래 남는다.
"""

import re

from src.feels_like import compute_feels_like

WEATHER_PREFIX = "기상기록"
HEAT_PREFIX = "폭염기록"
HEAT_THRESHOLD = 31.0  # 별표 13의2 폭염작업 기준(작업장소 체감온도 31℃ 이상)
KEEP_YEARS = 1         # 올해 + 지난해 탭을 남긴다
HEAT_HEADER = [
    "일자", "현장명", "최고 체감온도(℃, 기상청 격자·참고)", "그 시각",
    "현장 실측 체감온도(℃)", "측정시각", "조치사항(휴식·그늘·냉방 등)", "확인자",
]
_YEAR_TAB = re.compile(r"_(\d{4})(\D.*)?$")


def year_tab(prefix, year):
    return f"{prefix}_{year}"


def expired_tabs(titles, year, keep_years=KEEP_YEARS):
    """지울 탭 이름: 끝이 `_연도`(뒤에 `(중단)` 같은 꼬리 허용)이고 그 연도가 year-keep_years보다 이전."""
    out = []
    for title in titles:
        m = _YEAR_TAB.search(title)
        if m and int(m.group(1)) < year - keep_years:
            out.append(title)
    return out


def heat_readings(collected, time_str):
    """현장별 (현장명, 체감온도, 시각) — 기상청 격자 체감온도가 31℃ 이상인 현장만."""
    out = []
    for item in collected:
        data = item.get("current")
        if not data:
            continue
        feels = compute_feels_like(data.get("T1H"), data.get("REH"), data.get("WSD"))
        if feels is not None and feels >= HEAT_THRESHOLD:
            out.append((item["site"]["site_name"], round(float(feels), 1), time_str))
    return out


def _to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def plan_heat_updates(existing, date_str, readings):
    """폭염기록 탭의 기존 값(A:D, 머리글 포함)과 이번 값으로 (고칠 칸 목록, 새 행 목록)을 만든다.

    같은 날·같은 현장 줄이 있으면 더 높을 때만 C:D(최고값·시각)를 고친다. 현장이 적는 E~H 칸은 건드리지 않는다.
    """
    index = {}
    for row_no, row in enumerate(existing[1:], start=2):
        if len(row) >= 2:
            index[(row[0], row[1])] = (row_no, _to_float(row[2]) if len(row) > 2 else None)
    updates, new_rows = [], []
    for site, feels, time_str in readings:
        hit = index.get((date_str, site))
        if hit is None:
            new_rows.append([date_str, site, feels, time_str, "", "", "", ""])
            index[(date_str, site)] = (None, feels)
        elif hit[0] is not None and (hit[1] is None or feels > hit[1]):
            updates.append((f"C{hit[0]}:D{hit[0]}", [[feels, time_str]]))
    return updates, new_rows


def write_records(spreadsheet, get_or_create, append_rows, collected, now, weather_header, weather_rows):
    """한 번 수집한 결과를 연도 탭에 기록하고, 오래된 연도 탭을 지운다. 지운 탭 이름 목록을 돌려준다."""
    year = now.year
    weather_ws = get_or_create(spreadsheet, year_tab(WEATHER_PREFIX, year), weather_header)
    append_rows(weather_ws, weather_rows)

    readings = heat_readings(collected, now.strftime("%H:%M"))
    if readings:
        heat_ws = get_or_create(spreadsheet, year_tab(HEAT_PREFIX, year), HEAT_HEADER)
        updates, new_rows = plan_heat_updates(heat_ws.get("A:D"), now.strftime("%Y-%m-%d"), readings)
        for rng, values in updates:
            heat_ws.update(range_name=rng, values=values, value_input_option="USER_ENTERED")
        append_rows(heat_ws, new_rows)

    removed = expired_tabs([ws.title for ws in spreadsheet.worksheets()], year)
    for title in removed:
        spreadsheet.del_worksheet(spreadsheet.worksheet(title))
    return removed
