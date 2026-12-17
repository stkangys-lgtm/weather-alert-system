"""Google Sheets 기록 구성(연도 탭·폭염기록·오래된 탭 삭제) 시험."""

import unittest
from datetime import datetime

from src import sheet_records as R


def item(name, t, reh, wsd="1.0"):
    return {"site": {"site_name": name}, "current": {"T1H": t, "REH": reh, "WSD": wsd}}


class FakeWs:
    def __init__(self, title, rows=None):
        self.title, self.rows, self.updates = title, [list(r) for r in (rows or [])], []

    def get(self, rng):
        return [r[:4] for r in self.rows]

    def update(self, range_name, values, value_input_option=None):
        self.updates.append((range_name, values))


class FakeSpreadsheet:
    def __init__(self, titles):
        self.tabs = {t: FakeWs(t) for t in titles}
        self.deleted = []

    def worksheets(self):
        return list(self.tabs.values())

    def worksheet(self, title):
        return self.tabs[title]

    def del_worksheet(self, ws):
        self.deleted.append(ws.title)
        del self.tabs[ws.title]


def get_or_create(ss, title, header):
    if title not in ss.tabs:
        ss.tabs[title] = FakeWs(title, [header])
    return ss.tabs[title]


def append_rows(ws, rows):
    ws.rows.extend(rows)


class ExpiredTabTests(unittest.TestCase):
    def test_keeps_this_and_last_year(self):
        titles = ["기상기록_2026", "기상기록_2027", "폭염기록_2025", "예보기록_2026(중단)", "주간공종"]
        self.assertEqual(["폭염기록_2025"], R.expired_tabs(titles, 2027))
        self.assertEqual(["기상기록_2026", "예보기록_2026(중단)"], R.expired_tabs(titles[:2] + titles[3:], 2028))

    def test_untagged_tabs_never_deleted(self):
        self.assertEqual([], R.expired_tabs(["주간공종", "실시간기록"], 2030))


class HeatPlanTests(unittest.TestCase):
    def test_new_site_appends_blank_onsite_columns(self):
        updates, rows = R.plan_heat_updates([R.HEAT_HEADER], "2027-07-01", [("A현장", 32.5, "13:41")])
        self.assertEqual([], updates)
        self.assertEqual([["2027-07-01", "A현장", 32.5, "13:41", "", "", "", ""]], rows)

    def test_higher_value_updates_only_max_and_time(self):
        existing = [R.HEAT_HEADER[:4], ["2027-07-01", "A현장", "31.2", "11:41"]]
        updates, rows = R.plan_heat_updates(existing, "2027-07-01", [("A현장", 33.0, "14:41")])
        self.assertEqual([("C2:D2", [[33.0, "14:41"]])], updates)
        self.assertEqual([], rows)

    def test_lower_value_changes_nothing(self):
        existing = [R.HEAT_HEADER[:4], ["2027-07-01", "A현장", "33", "14:41"]]
        self.assertEqual(([], []), R.plan_heat_updates(existing, "2027-07-01", [("A현장", 31.5, "16:41")]))

    def test_other_day_is_new_row(self):
        existing = [R.HEAT_HEADER[:4], ["2027-06-30", "A현장", "33", "14:41"]]
        updates, rows = R.plan_heat_updates(existing, "2027-07-01", [("A현장", 31.5, "10:41")])
        self.assertEqual(1, len(rows))


class WriteRecordsTests(unittest.TestCase):
    def test_writes_year_tabs_heat_rows_and_removes_old(self):
        ss = FakeSpreadsheet(["기상기록_2025", "주간공종"])
        collected = [item("더운현장", "34", "70"), item("시원한현장", "20", "50"), {"site": {"site_name": "실패"}, "current": None}]
        removed = R.write_records(ss, get_or_create, append_rows, collected, datetime(2027, 7, 1, 14, 41),
                                  ["기록시각", "현장명"], [["2027-07-01 14:41", "더운현장"]])
        self.assertEqual(["기상기록_2025"], removed)
        self.assertEqual(2, len(ss.tabs["기상기록_2027"].rows))
        heat = ss.tabs["폭염기록_2027"].rows
        self.assertEqual(2, len(heat))            # 머리글 + 더운현장
        self.assertEqual("더운현장", heat[1][1])
        self.assertGreaterEqual(heat[1][2], 31)

    def test_no_heat_tab_when_cool(self):
        ss = FakeSpreadsheet([])
        R.write_records(ss, get_or_create, append_rows, [item("A", "5", "50")], datetime(2026, 12, 17, 16, 41),
                        ["기록시각"], [["x"]])
        self.assertNotIn("폭염기록_2026", ss.tabs)


if __name__ == "__main__":
    unittest.main()
