"""현장별 실황·예보·중기예보 수집 유틸리티.

기존 순차 수집을 다음 세 축으로 개선한다.

1. 동일 격자(nx, ny) 캐시: 여러 현장이 같은 격자를 공유하면 API를 1번만 호출한다.
2. 제한된 동시성 병렬 수집: ThreadPoolExecutor로 격자 단위 조회를 동시에 진행하되,
   data.go.kr 부담을 고려해 워커 수는 소수(기본 6)로 제한한다.
3. 회로 차단: 실황·예보·중기예보 호출의 연결 실패를 공유 상태로 카운트하고, 임계치를
   넘으면 재시도를 즉시 중단해 GitHub Actions 타임아웃 안에 대시보드가 갱신되도록 한다.

주 실행 흐름 `src/main.py`가 이 모듈의 `collect_site_data`, `collect_mid_forecasts`를 호출한다.
"""

import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

from src import alert_rules
from src.legal_rules import evaluate_legal_signals, highest_legal_status
from src.mid_client import combine_forecast, get_mid_land_forecast, get_mid_temperature, mid_issue_datetime
from src.mid_regions import resolve_region_codes

MAX_WORKERS = 6
CIRCUIT_BREAKER_THRESHOLD = 3
RECOVERY_PAUSE_SEC = 1  # 다시 받기 때 요청 사이 쉬는 시간(초)
RECOVERY_ROUNDS = 3          # 다시 받기 최대 횟수
RECOVERY_ROUND_GAP_SEC = 15  # 다시 받기 회차 사이 기다림(초)
RECOVERY_BUDGET_SEC = 240    # 다시 받기 전체 시간 상한(초)
OUTAGE_WAIT_SEC = 20    # 모든 격자가 실패했을 때 한 번 더 시도하기 전 기다리는 시간(초). None이면 안 기다림
CONNECTION_ERRORS = (requests.exceptions.ConnectionError, requests.exceptions.Timeout)


class CircuitBreaker:
    """API 연결 실패를 스레드 안전하게 누적한다.

    임계치를 넘는 실패가 발생하면 `is_tripped()`가 True가 되고, 이후의 재시도는
    바로 실패로 처리해 실행시간을 예측 가능한 상한으로 묶는다.
    """

    def __init__(self, threshold=CIRCUIT_BREAKER_THRESHOLD):
        self._lock = threading.Lock()
        self._failures = 0
        self._tripped = False
        self.threshold = threshold

    def record_success(self):
        with self._lock:
            self._failures = 0

    def record_failure(self):
        with self._lock:
            self._failures += 1
            if self._failures >= self.threshold:
                self._tripped = True

    def reset(self):
        """다시 받기로 연결이 살아난 것을 확인했을 때 뒤따르는 중기·특보 호출이 정상 재시도하도록 되돌린다."""
        with self._lock:
            self._failures = 0
            self._tripped = False

    def is_tripped(self):
        with self._lock:
            return self._tripped

    def failure_count(self):
        with self._lock:
            return self._failures


def _grid_key(site):
    return (int(site["nx"]), int(site["ny"]))


def collect_site_data(
    sites,
    api_key=None,
    breaker=None,
    max_workers=MAX_WORKERS,
    current_fetcher=None,
    forecast_fetcher=None,
    executor=None,
):
    """현장별 실황·예보를 병렬 수집한다.

    동일 (nx, ny) 격자의 현장은 API 호출을 1번만 하고 결과를 공유한다.
    breaker가 트립되면 이후 격자는 재시도 없이 1회만 시도한다.

    반환 형식은 기존 `main.collect_site_data`와 동일하다.
    현장 순서는 입력 순서를 그대로 보존한다.
    """
    from src import settings as config

    if api_key is None:
        api_key = config.KMA_API_KEY
    if breaker is None:
        breaker = CircuitBreaker()
    if current_fetcher is None:
        from src.kma_client import get_current_weather

        current_fetcher = get_current_weather
    if forecast_fetcher is None:
        from src.kma_client import get_forecast

        forecast_fetcher = get_forecast

    # 격자별로 현장을 묶는다 (딕셔너리 삽입 순서 유지 → 결정론적 로그).
    grids = {}
    for site in sites:
        grids.setdefault(_grid_key(site), []).append(site)

    def fetch_grid(grid, retries_override=None):
        nx, ny = grid
        retries = retries_override or (1 if breaker.is_tripped() else 3)

        try:
            current = current_fetcher(api_key, nx, ny, retries=retries, breaker=breaker)
        except CONNECTION_ERRORS as e:
            print(f"[실황 오류/연결] 격자 ({nx},{ny}): {type(e).__name__}")
            breaker.record_failure()
            current = None
        except Exception as e:
            print(f"[실황 오류] 격자 ({nx},{ny}): {e}")
            current = None

        # 앞선 실황 호출에서 회로가 트립됐으면 예보는 즉시 재시도 없이 시도.
        retries = retries_override or (1 if breaker.is_tripped() else 3)
        try:
            forecast = forecast_fetcher(api_key, nx, ny, retries=retries, breaker=breaker)
        except CONNECTION_ERRORS as e:
            print(f"[예보 오류/연결] 격자 ({nx},{ny}): {type(e).__name__}")
            breaker.record_failure()
            forecast = []
        except Exception as e:
            print(f"[예보 오류] 격자 ({nx},{ny}): {e}")
            forecast = []

        return grid, current, forecast

    grid_results = {}
    own_executor = executor is None
    if own_executor:
        workers = max(1, min(max_workers, len(grids)))
        executor = ThreadPoolExecutor(max_workers=workers)
    try:
        futures = [executor.submit(fetch_grid, grid) for grid in grids]
        for fut in as_completed(futures):
            grid, current, forecast = fut.result()
            grid_results[grid] = (current, forecast)
    finally:
        if own_executor:
            executor.shutdown(wait=True)

    # 다시 받기: GitHub 실행 서버(해외)에서 기상청 서버로 가는 연결이 가끔 끊겨(2026-12-17 확인:
    # :47 실행 대부분에서 4~7개 격자 ConnectionError, 국내 PC에서는 같은 요청이 모두 성공)
    # 회로 차단이 켜지면 남은 격자가 재시도 없이 실패했다. 한 격자라도 성공했다면 전면 장애가
    # 아니므로, 실패한 격자만 동시 요청 없이 하나씩 다시 받는다.
    def failed(result):
        current, forecast = result
        return current is None or not forecast

    retry_grids = [g for g in grids if failed(grid_results.get(g, (None, [])))]
    any_success = any(not failed(r) for r in grid_results.values())
    if retry_grids and not any_success and OUTAGE_WAIT_SEC is not None:
        # 모두 실패: 연결이 몇십 초씩 통째로 끊기는 일도 있어(2026-12-17 실행) 잠시 기다렸다가
        # 한 격자만 다시 시도해 보고, 살아났으면 나머지도 다시 받는다. 정말 장애면 여기서 끝.
        print(f"[다시 받기] 모든 격자 실패 → {OUTAGE_WAIT_SEC}초 뒤 한 곳만 다시 시도합니다.")
        time.sleep(OUTAGE_WAIT_SEC)
        probe = retry_grids[0]
        _, current, forecast = fetch_grid(probe, retries_override=1)
        if current is not None and forecast:
            grid_results[probe] = (current, forecast)
            retry_grids = retry_grids[1:]
            any_success = True
            breaker.reset()
    if retry_grids and any_success:
        deadline = time.monotonic() + RECOVERY_BUDGET_SEC
        for round_no in range(1, RECOVERY_ROUNDS + 1):
            if round_no > 1:
                if time.monotonic() + RECOVERY_ROUND_GAP_SEC > deadline:
                    break
                time.sleep(RECOVERY_ROUND_GAP_SEC)
            print(f"[다시 받기 {round_no}회] 실패한 격자 {len(retry_grids)}곳을 하나씩 다시 요청합니다.")
            for grid in retry_grids:
                if time.monotonic() > deadline:
                    break
                time.sleep(RECOVERY_PAUSE_SEC)
                _, current, forecast = fetch_grid(grid, retries_override=2)
                old_current, old_forecast = grid_results.get(grid, (None, []))
                grid_results[grid] = (current if current is not None else old_current, forecast or old_forecast)
            still = [g for g in retry_grids if failed(grid_results[g])]
            print(f"[다시 받기 {round_no}회] {len(retry_grids) - len(still)}곳 성공, {len(still)}곳 실패")
            if len(still) < len(retry_grids):
                breaker.reset()
            retry_grids = still
            if not retry_grids:
                break
    elif breaker.is_tripped():
        print(
            f"[전면 장애 감지] 연결 실패 누적 {breaker.failure_count()}회 → 이후 호출은 "
            "재시도 없이 조기 종료합니다."
        )

    results = []
    for site in sites:
        current, forecast = grid_results.get(_grid_key(site), (None, []))
        judgment = alert_rules.judge(current) if current is not None else alert_rules.unknown_judgment()
        legal_signals = evaluate_legal_signals(site, current or {})
        results.append(
            {
                "site": site,
                "current": current,
                "forecast": forecast,
                "judgment": judgment,
                "legal_signals": legal_signals,
                "legal_status": highest_legal_status(legal_signals),
            }
        )
        if current is not None:
            print(
                f"[실황 수집] {site['site_name']}: 기온 {current.get('T1H', '?')}°C ({judgment['level']})"
            )
        print(f"[예보 수집] {site['site_name']}: {len(forecast)}건")

    return results


def collect_mid_forecasts(
    sites,
    api_key=None,
    breaker=None,
    land_fetcher=None,
    ta_fetcher=None,
    now=None,
):
    """중기예보(3~10일)를 지역코드별로 한 번씩만 조회한 뒤 현장별로 매핑.

    breaker가 트립되면 이후 지역코드는 재시도 없이 1회만 시도한다. 지역코드가 같은
    현장들은 캐시에서 즉시 재사용된다.
    """
    from src import settings as config

    if api_key is None:
        api_key = config.KMA_API_KEY
    if breaker is None:
        breaker = CircuitBreaker()
    if land_fetcher is None:
        land_fetcher = get_mid_land_forecast
    if ta_fetcher is None:
        ta_fetcher = get_mid_temperature

    # 중기예보의 "N일 뒤"는 발표일 기준이다. 실행한 날 기준으로 계산하면 전날 18시 발표를
    # 쓰는 새벽 실행(04:17~06:17)에서 날짜가 하루씩 밀린다.
    issue_date = mid_issue_datetime(now).date()

    land_cache, ta_cache = {}, {}
    result = {}

    for site in sites:
        land_reg, ta_reg, _, _ = resolve_region_codes(
            site["lat"],
            site["lon"],
            land_override=site.get("mid_land_override"),
            ta_override=site.get("mid_ta_override"),
        )

        mid_timeout = 5
        mid_retries = 1 if breaker.is_tripped() else 2

        if land_reg not in land_cache:
            try:
                land_cache[land_reg] = land_fetcher(
                    api_key, land_reg, now=now, timeout=mid_timeout, retries=mid_retries, breaker=breaker,
                )
            except CONNECTION_ERRORS as e:
                print(f"[중기 육상 오류/연결] {land_reg}: {type(e).__name__}")
                breaker.record_failure()
                land_cache[land_reg] = {}
            except Exception as e:
                print(f"[중기 육상 오류] {land_reg}: {e}")
                land_cache[land_reg] = {}

        if ta_reg not in ta_cache:
            try:
                ta_cache[ta_reg] = ta_fetcher(
                    api_key, ta_reg, now=now, timeout=mid_timeout, retries=mid_retries, breaker=breaker,
                )
            except CONNECTION_ERRORS as e:
                print(f"[중기 기온 오류/연결] {ta_reg}: {type(e).__name__}")
                breaker.record_failure()
                ta_cache[ta_reg] = {}
            except Exception as e:
                print(f"[중기 기온 오류] {ta_reg}: {e}")
                ta_cache[ta_reg] = {}

        land, temp = land_cache[land_reg], ta_cache[ta_reg]
        if land or temp:
            result[site["site_name"]] = combine_forecast(land, temp, base_date=issue_date)
        else:
            result[site["site_name"]] = []

    return result
