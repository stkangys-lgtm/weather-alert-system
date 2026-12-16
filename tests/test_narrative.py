import unittest
from datetime import datetime, timedelta, timezone

from src.narrative import contains_forbidden, national_notice, national_summary, site_notice, site_summary


def hour(at, mm=0.0, label="0", pop=30):
    return {"at": at, "temp": 20, "rain_mm": mm, "rain_label": label, "wind": 1.0, "pop": pop,
            "sky": "흐림", "pty": "없음", "humidity": 85}


HUPO_HOURLY = ([hour("2026-09-25T18:00:00+09:00"), hour("2026-09-25T19:00:00+09:00")]
               + [hour(f"2026-09-25T{h}:00:00+09:00", 0.5, "<1", 60) for h in (20, 21, 22, 23)]
               + [hour(f"2026-09-26T0{h}:00:00+09:00", 0.5, "<1", 60) for h in (0, 1)]
               + [hour("2026-09-26T02:00:00+09:00")])
LATER_RAIN = [hour("2026-09-25T18:00:00+09:00"), hour("2026-09-25T19:00:00+09:00"),
              hour("2026-09-25T20:00:00+09:00"), hour("2026-09-25T21:00:00+09:00", 2.0, "2", 60)]


def flat(text):
    """줄 나눔을 지운 문안(어절 단위 줄바꿈 위치와 무관하게 문장을 확인)."""
    return text.replace("\n", " ")


def make_view(rain=0.0, wind=1.0, state="ok", as_of="2026-09-25T17:00:00+09:00", hourly=None,
              warnings=None, name="후포 공공하수처리", short="후포", pty=None, region=None):
    now = None if state == "missing" else {"temp": 18.6, "feels": 18.6, "rain_mm": rain, "wind": wind, "humidity": 95,
                                           "pty": pty}
    return {"id": "5355accc", "name": name, "short": short, "state": state, "region": region,
            "as_of": None if state == "missing" else as_of, "now": now,
            "hourly": hourly or [], "daily": [], "warnings": warnings or [], "legal": [], "legal_profile": False}


class SiteSummaryTests(unittest.TestCase):
    def test_observed_rain_with_forecast_side_by_side(self):
        self.assertEqual("지금 시간당 31mm(관측)의 매우 강한 비. 예보는 20시~내일 1시 1mm 미만.",
                         site_summary(make_view(rain=31, hourly=HUPO_HOURLY)))

    def test_no_rain_but_rain_later(self):
        self.assertEqual("지금은 비가 없습니다. 예보상 21시부터 비(강수확률 60%).",
                         site_summary(make_view(hourly=LATER_RAIN)))

    def test_no_rain_no_forecast(self):
        dry = [hour("2026-09-25T18:00:00+09:00"), hour("2026-09-25T19:00:00+09:00")]
        self.assertEqual("지금은 비가 없습니다. 24시간 안에 비 예보가 없습니다.", site_summary(make_view(hourly=dry)))

    def test_stale_uses_observation_hour(self):
        text = site_summary(make_view(rain=5.6, state="stale", as_of="2026-09-25T15:00:00+09:00"))
        self.assertTrue(text.startswith("15시 관측 기준 시간당 5.6mm(관측)의 비."))

    def test_missing(self):
        self.assertEqual("관측 자료를 받지 못했습니다.", site_summary(make_view(state="missing")))

    def test_wind_term_only_from_four_meters(self):
        self.assertIn("바람 9.5m/s(강한 바람).", site_summary(make_view(wind=9.5)))
        self.assertNotIn("바람", site_summary(make_view(wind=3.9)))

    def test_forecast_amount_unit_placement(self):
        heavy = [hour("2026-09-25T18:00:00+09:00", 50.0, "50 이상", 90)]
        self.assertIn("예보는 18시 최대 50mm 이상.", site_summary(make_view(rain=31, hourly=heavy)))
        ranged = [hour("2026-09-25T18:00:00+09:00", 30.0, "30~50", 90)]
        self.assertIn("예보는 18시 최대 30~50mm.", site_summary(make_view(rain=31, hourly=ranged)))
        national = national_summary([make_view(rain=31, hourly=heavy)], True)
        self.assertIn("예보는 50mm 이상.", national)

    def test_official_warning_first(self):
        warning = [{"kind": "기상특보", "title": "호우주의보", "level": "주의보"}]
        self.assertTrue(site_summary(make_view(rain=31, warnings=warning)).startswith("기상청 호우주의보 발효 중."))


PRE_WIND = {"kind": "예비특보", "title": "강풍 예비특보", "level": "예비특보"}
PRE_TIMED = {"kind": "예비특보", "title": "09월 27일 새벽(00시~06시)", "level": "예비특보"}


class PreliminaryWarningTests(unittest.TestCase):
    def test_summary_says_announced_not_in_effect(self):
        text = site_summary(make_view(warnings=[PRE_WIND]))
        self.assertTrue(text.startswith("기상청 강풍 예비특보 발표."), text)
        self.assertNotIn("발효", text)
        self.assertTrue(site_summary(make_view(warnings=[PRE_TIMED])).startswith(
            "기상청 예비특보(09월 27일 새벽(00시~06시)) 발표."))

    def test_official_and_preliminary_together(self):
        official = {"kind": "기상특보", "title": "호우주의보", "level": "주의보"}
        self.assertTrue(site_summary(make_view(warnings=[official, PRE_WIND])).startswith(
            "기상청 호우주의보 발효 중. 기상청 강풍 예비특보 발표."))

    def test_notice_says_announced(self):
        text = site_notice(make_view(warnings=[PRE_WIND]))
        self.assertIn("다만 기상청 강풍 예비특보가 발표되었습니다.", flat(text))
        self.assertIn("  : 강풍 예비특보 발표", text)
        self.assertNotIn("예비특보 발효", text)

    def test_national_counts_only_official_warnings_as_in_effect(self):
        text = national_summary([make_view(warnings=[PRE_WIND])], True)
        self.assertIn("기상청 특보는 없습니다. 예비특보는 1개 현장에 발표되어 있습니다.", text)


HEAVY_RAIN_WARNING = {"kind": "기상특보", "title": "호우경보", "level": "경보"}


class MissingSiteWarningTests(unittest.TestCase):
    def test_summary_keeps_official_warning(self):
        self.assertEqual("기상청 호우경보 발효 중. 관측 자료를 받지 못했습니다.",
                         site_summary(make_view(state="missing", warnings=[HEAVY_RAIN_WARNING])))

    def test_notice_keeps_warning_and_actions(self):
        text = site_notice(make_view(state="missing", warnings=[HEAVY_RAIN_WARNING]))
        self.assertIn("  : 호우경보 발효", text)
        self.assertIn("후포 공공하수처리 현장은 관측 자료를 받지 못했습니다.", text.replace("\n", " "))
        self.assertIn("ㅇ 배수로, 집수정, 침사지 사전 점검", text)
        self.assertTrue(text.endswith("감사합니다."))

    def test_national_keeps_warning_count_without_any_observation(self):
        self.assertEqual("관측 자료를 받지 못했습니다. 기상청 특보가 1개 현장에 발효 중입니다.",
                         national_summary([make_view(state="missing", warnings=[HEAVY_RAIN_WARNING])], True))
        self.assertEqual("관측 자료를 받지 못했습니다. 기상청 특보는 확인하지 못했습니다.",
                         national_summary([make_view(state="missing")], False))


NEXT_MORNING = datetime(2026, 9, 26, 4, 17, tzinfo=timezone(timedelta(hours=9)))


class OvernightStaleTests(unittest.TestCase):
    def view(self, rain=0.0):
        return make_view(rain=rain, state="stale", as_of="2026-09-25T17:00:00+09:00",
                         hourly=[hour("2026-09-26T05:00:00+09:00"), hour("2026-09-26T07:00:00+09:00", 2.0, "2", 60)])

    def test_summary_labels_forecast_against_today(self):
        self.assertEqual("9/25 17시 관측 기준 비가 없습니다. 예보상 7시부터 비(강수확률 60%).",
                         site_summary(self.view(), now=NEXT_MORNING))

    def test_notice_labels_forecast_against_today(self):
        self.assertIn("▶ 후포 현장 : 7시부터", site_notice(self.view(), now=NEXT_MORNING))

    def test_national_names_observation_day(self):
        self.assertTrue(national_summary([self.view(rain=5.6)], True, now=NEXT_MORNING).startswith(
            "후포에 9/25 17시 관측 기준 시간당 5.6mm(관측)의 비"))


class PrecipitationTypeTests(unittest.TestCase):
    def test_rain_onset_is_not_called_dry(self):
        text = site_summary(make_view(rain=0.0, pty="비", hourly=LATER_RAIN))
        self.assertTrue(text.startswith("지금 시간당 0.1mm 미만(관측)의 빗방울. 예보는 21시 최대 2mm."), text)
        self.assertNotIn("비가 없습니다", text)
        self.assertIn("  : 빗방울 관측 중(시간당 0.1mm 미만)", site_notice(make_view(rain=0.0, pty="비")))

    def test_snow_is_not_called_rain(self):
        view = make_view(rain=2.0, pty="눈")
        self.assertTrue(site_summary(view).startswith("지금 눈(관측), 1시간 강수량 2mm."), site_summary(view))
        notice = site_notice(view)
        self.assertIn("후포 현장에 눈이 관측되고 있습니다.", notice.replace("\n", " "))
        self.assertIn("【금일 기상현황 및 동절기 안전관리】", notice)
        self.assertNotIn("약한 비", notice)

    def test_national_separates_snow(self):
        sites = [make_view(rain=2.0, pty="눈"), make_view(rain=1.0, pty="비", name="연희·연남동 공공주택", short="연희·연남"),
                 make_view(rain=0.5, pty="눈날림", name="오리온수협 목포 김공장", short="목포 김공장")]
        self.assertTrue(national_summary(sites, True).startswith(
            "후포에 지금 눈(관측), 1시간 강수량 2mm. 그 밖에 1곳에 비, 1곳에 눈."), national_summary(sites, True))


class MissingForecastTests(unittest.TestCase):
    """예보를 받지 못한 현장(hourly 없음)을 "비 예보 없음"으로 적지 않는다."""

    def test_summary_says_forecast_missing(self):
        self.assertEqual("지금은 비가 없습니다. 예보 자료가 없습니다.", site_summary(make_view(hourly=[])))
        self.assertEqual("지금 시간당 31mm(관측)의 매우 강한 비. 예보 자료가 없습니다.",
                         site_summary(make_view(rain=31, hourly=[])))

    def test_notice_says_forecast_missing(self):
        self.assertIn("※ 기상청 예보 자료 없음", site_notice(make_view(rain=31, hourly=[])))
        self.assertIn("※ 기상청 예보 자료 없음", site_notice(make_view(hourly=[])))
        dry = [hour("2026-09-25T18:00:00+09:00")]
        self.assertNotIn("예보 자료 없음", site_notice(make_view(hourly=dry)))


SEOUL, TAEBAEK, GANGNEUNG, HUPO = ("서울특별시 서대문구", "강원특별자치도 태백시", "강원특별자치도 강릉시",
                                   "경상북도 울진군")
DRY = [hour("2026-09-25T18:00:00+09:00")]
SNOW_WARNING = {"kind": "기상특보", "title": "대설주의보", "level": "주의보"}


class NationalNoticeTests(unittest.TestCase):
    def test_kakao_style_with_region_groups(self):
        sites = [make_view(rain=0.5, pty="눈", warnings=[SNOW_WARNING], name="청정고원", short="청정고원", region=TAEBAEK,
                           hourly=DRY),
                 make_view(rain=1.0, pty="비", warnings=[SNOW_WARNING], name="동해안", short="동해안", region=GANGNEUNG,
                           hourly=DRY),
                 make_view(rain=2.0, pty="비", region=HUPO, hourly=DRY),
                 make_view(hourly=LATER_RAIN, name="연희·연남동 공공주택", short="연희·연남", region=SEOUL)]
        self.assertEqual("\n".join([
            "■ 공지드립니다.", "",
            "금일 기상청 기준, 당사 현장 소재 일부",
            "지역에 대설주의보가 발효 중입니다.", "",
            "각 현장에서는 작업 전 강수·적설 상황",
            "및 기상특보 발효현황을 확인하시고, 수방",
            "조치 및 대설·결빙 대비 조치를 철저히",
            "이행하여 주시기 바랍니다.", "",
            "【금일 기상상황 및 현장 안전관리】", "",
            "① 당사 현장 관련 특보현황", "",
            "ㅇ 강원 태백·강릉권", "  : 대설주의보 발효", "  : 눈 관측 중 / 시간당 1mm 비(17시 관측)", "",
            "② 주요 현장권 기상현황", "",
            "ㅇ 경북 울진권", "  : 약한 비 관측 중(시간당 2mm)", "",
            "③ 예상 강수시간", "",
            "▶ 서울권 : 21시부터", "",
            "④ 현장 조치사항", "",
            "ㅇ 배수로, 집수정, 침사지 사전 점검", "ㅇ 양수기 등 수방장비 작동상태 확인",
            "ㅇ 사면·흙막이·굴착부 등 취약구간 점검", "ㅇ 침수 우려 구역 내 장비 안전지대 이동",
            "ㅇ TBM 시 대설·결빙 안전수칙 전파", "ㅇ 가설구조물(지붕·캐노피·가설통로)", "   적설 점검 및 보강",
            "ㅇ 붕괴 우려 장소 작업중지 및 출입통제", "ㅇ 결빙·미끄럼 우려 구간 제설 및 출입통제",
            "ㅇ 제설자재·장비 보유량 및 가동상태 점검", "ㅇ 비상연락망 유지 및 상황 공유", "",
            "※ 위험이 판단되는 경우 '작업중지권'을", "   적극 행사하여 주시기 바랍니다.", "",
            "각 현장에서는 수방 조치 및 대설·결빙",
            "대비 조치가 형식적으로 운영되지 않도록",
            "현장 여건에 맞게 관리하여 주시기",
            "바랍니다.", "",
            "감사합니다."]), national_notice(sites, True))

    def test_only_same_warning_is_grouped(self):
        cold = {"kind": "기상특보", "title": "한파주의보", "level": "주의보"}
        sites = [make_view(warnings=[SNOW_WARNING], short="청정고원", region=TAEBAEK),
                 make_view(warnings=[cold], short="동해안", region=GANGNEUNG)]
        text = national_notice(sites, True)
        self.assertIn("ㅇ 강원 태백권\n  : 대설주의보 발효", text)
        self.assertIn("ㅇ 강원 강릉권\n  : 한파주의보 발효\n  : 기온 18.6℃(17시 관측)", text)
        self.assertIn("ㅇ TBM 시 한랭질환 예방수칙 전파", text)
        self.assertIn("당사 현장 소재 지역에 대설주의보·한파주의보가", text.replace("\n", " "))

    def test_heat_warning_reports_highest_feels(self):
        heat = {"kind": "기상특보", "title": "폭염경보", "level": "경보"}
        text = national_notice([make_view(warnings=[heat], region=SEOUL)], True)
        self.assertIn("【금일 폭염특보 및 온열질환 예방관리】", text)
        self.assertIn("  : 체감온도 18.6℃(17시 관측)", text)
        self.assertIn("ㅇ 체감온도 33℃ 이상 작업장소\n  : 매 2시간 이내 20분 이상 휴식", text)

    def test_no_rain_no_warning_is_short(self):
        text = national_notice([make_view()], True)
        self.assertIn("발효 중인 기상특보는 없습니다.", text.replace("\n", " "))
        self.assertIn("(9/25 17시 관측 기준)", text)
        self.assertNotIn("【", text)
        self.assertNotIn("ㅇ", text)

    def test_all_missing_and_warning_failure(self):
        text = national_notice([make_view(state="missing")], False)
        self.assertIn("이번 수집에서 관측 자료를 받지 못했습니다.", flat(text))
        self.assertTrue(text.endswith("감사합니다."))

    def test_warning_failure_is_reported(self):
        text = national_notice([make_view(rain=5, region=HUPO)], False)
        self.assertIn("※ 기상청 특보는 이번에 확인하지 못했습니다.", text)

    def test_lines_never_split_a_word(self):
        sites = [make_view(rain=31, warnings=[HEAVY_RAIN_WARNING], region=HUPO)]
        for line in national_notice(sites, True).split("\n"):
            self.assertLessEqual(len(line), 26, line)


class NationalSummaryTests(unittest.TestCase):
    def sites(self):
        return [make_view(rain=31, hourly=HUPO_HOURLY),
                make_view(rain=10, name="연희·연남동 공공주택", short="연희·연남"),
                make_view(rain=0, name="오리온수협 목포 김공장", short="목포 김공장")]

    def test_top_site_and_count(self):
        self.assertEqual("후포에 지금 시간당 31mm(관측)의 매우 강한 비, 예보는 1mm 미만. 그 밖에 1곳에 비. 기상청 특보는 없습니다.",
                         national_summary(self.sites(), True))

    def test_warning_failure_and_stale_are_reported(self):
        sites = self.sites()
        sites[2]["state"] = "stale"
        text = national_summary(sites, False)
        self.assertIn("기상청 특보는 확인하지 못했습니다.", text)
        self.assertIn("1개 현장은 이번 수집에 실패했습니다.", text)

    def test_all_missing(self):
        self.assertEqual("관측 자료를 받지 못했습니다.", national_summary([make_view(state="missing")], True))


class NoticeTests(unittest.TestCase):
    def test_rain_notice_in_kakao_style(self):
        text = site_notice(make_view(rain=31, hourly=HUPO_HOURLY))
        self.assertTrue(flat(text).startswith("■ 공지드립니다.  금일 17시 관측 기준, 후포 현장에 비가"), text)
        self.assertIn("ㅇ 후포 현장\n  : 매우 강한 비 관측 중(시간당 31mm)\n  : 예보 20시~내일 1시 1mm 미만", text)
        self.assertIn("【금일 기상현황 및 현장 수방관리】", text)
        self.assertIn("현장에서는 수방 조치가 형식적으로", text)
        self.assertNotIn("각 현장에서는", text)
        self.assertTrue(text.endswith("감사합니다."))

    def test_dry_notice_mentions_later_rain_without_actions(self):
        text = site_notice(make_view(hourly=LATER_RAIN))
        self.assertIn("▶ 후포 현장 : 21시부터", text)
        self.assertNotIn("ㅇ", text)

    def test_wind_warning_adds_wind_actions(self):
        warning = [{"kind": "기상특보", "title": "강풍주의보", "level": "주의보"}]
        text = site_notice(make_view(wind=12, warnings=warning))
        self.assertIn("  : 강풍주의보 발효\n  : 바람 12m/s(17시 관측)", text)
        self.assertIn("【금일 강풍특보 및 강풍 안전관리】", text)
        self.assertIn("ㅇ 강풍 대비 가설물·자재 결속 확인", text)

    def test_missing_notice(self):
        self.assertIn("관측 자료를 받지 못했습니다", flat(site_notice(make_view(state="missing"))))


class ForbiddenWordTests(unittest.TestCase):
    def test_detects_forbidden(self):
        self.assertEqual(["선제", "기준 도달"], contains_forbidden("사내 선제감시 기준 도달"))

    def test_all_outputs_are_clean(self):
        views = [make_view(rain=31, hourly=HUPO_HOURLY), make_view(hourly=LATER_RAIN), make_view(wind=15),
                 make_view(state="stale", rain=2, as_of="2026-09-25T15:00:00+09:00"), make_view(state="missing")]
        for view in views:
            for text in (site_summary(view), site_notice(view)):
                self.assertEqual([], contains_forbidden(text), text)
        self.assertEqual([], contains_forbidden(national_summary(views, True)))
        self.assertEqual([], contains_forbidden(national_notice(views, True)))


if __name__ == "__main__":
    unittest.main()
