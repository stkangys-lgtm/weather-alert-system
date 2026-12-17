# 국내에서 수집하기(사내 PC 운영 중 · 네이버클라우드 준비안)

## 지금 운영: 사내 PC (2026-12-17~)

네이버클라우드는 공인 IP가 무료 기간에도 월 4,032원이라 사용자 결정으로 보류하고, 업무용 PC에서 수집한다.

- 작업 폴더: `C:\Users\User\Projects\weather-collector\` — `repo\`(수집 전용 사본, 매번 원격 최신본으로 맞춤,
  `config.py`·`credentials\`를 여기에 둠), `venv\`, `logs\날짜.log`. 개발용 저장소와 따로라서 개발 중인 변경을 건드리지 않는다.
- 예약: 작업 스케줄러 `WeatherCollector` — 04:17, 04:41~17:41 매시(`scripts/domestic/install_task.ps1`로 등록, 다시 실행하면 덮어씀).
  **로그인 중일 때만 실행**(비밀번호 저장 안 함). 화면 잠금은 괜찮고, PC가 꺼짐·잠자기·로그아웃이면 GitHub 수집(:47)이 대신한다.
- 실행 스크립트: `scripts/domestic/run_collect.ps1`(발송 shadow 고정). 기록 확인:
  `Get-Content $env:USERPROFILE\Projects\weather-collector\logs\<날짜>.log -Encoding UTF8 -Tail 30`
- 현장 목록을 바꾸면 GitHub Secret `SITES_JSON`, 개발용 `config.py`, **수집 사본 `repo\config.py`** 셋을 함께 바꾼다.
- 예약 끄기: `Disable-ScheduledTask WeatherCollector` / 지우기: `Unregister-ScheduledTask WeatherCollector`
- 첫 시험(12/17 16:02): 20곳 모두 연결 실패 없이 수집·게시.

## 네이버클라우드 준비안(보류)

콘솔에 VPC `weather-vpc`(10.0.0.0/16)·서브넷 `weather-public`(10.0.1.0/24)만 만들어 둠(요금 없음). 서버는 만들지 않았다.
Micro 서버는 2027-09 말까지 무료(그 뒤 월 10,850원), 공인 IP 월 4,032원은 처음부터 과금.


2026-12-14부터 GitHub 실행 서버(해외)에서 기상청 서버(apis.data.go.kr)로 가는 연결이 자주 끊긴다
(12/13까지 0건, 국내 PC에서는 같은 요청이 모두 성공). 다시 받기(`src/collection.py`)로 버티고
있지만, 수집 자체를 국내 서버에서 돌려 원인을 없앤다.

## 구성

- 국내 서버가 한국시각 04:17, 04~17시 매시 :41에 수집하고 `docs/`를 GitHub에 올린다
  (`scripts/domestic/run_collect.sh`, systemd 타이머).
- GitHub 수집(:17·:47)은 예비로 남긴다. 국내 서버가 :41에 올려 두면 :47 실행은
  "20분 안에 이미 수집"으로 건너뛰고(`src/schedule.py`), 국내 서버가 멈추면 GitHub가 대신 수집한다.
- 공개 화면 주소·화면은 그대로다. 실제 발송은 계속 금지(`NOTIFICATION_MODE=shadow` 고정).
- 서버는 밖에서 들어오는 연결이 필요 없다(관리용 SSH만 사용자 PC에서 허용).
- GitHub 쓰기 권한은 이 저장소 하나에만 쓰는 배포 키(deploy key)로 준다.

## 1. 가입·결제 (사용자)

1. https://www.ncloud.com 가입(회사 명의로 할지 개인으로 할지는 회사 방침에 따름).
2. 결제 수단 등록. **Micro 서버 1년 무료는 결제 정보 등록 시점부터 1년**이며, 한국 거주 신규 가입자 1인 1대.
   무료는 서버 비용만이다. 공인 IP·추가 디스크 등은 따로 과금되니 콘솔 요금 안내를 확인한다.
   1년 뒤 반납하지 않으면 자동 과금된다 → 1년 뒤 계속 쓸지 결정할 날을 달력에 적어 둔다.

## 2. 서버 만들기 (사용자, 콘솔)

- Services → Compute → Server → 서버 생성
- 이미지: **Ubuntu 24.04**(없으면 22.04), 서버 타입: **Micro**(무료 대상 표시 확인), 지역: 한국
- 인증키: 새로 만들고 .pem 파일을 안전한 곳에 보관(이 파일로 root 비밀번호를 확인한다)
- 공인 IP: 서버에 붙인다(인터넷 접속용). 
- ACG(방화벽): 들어오는 규칙은 **TCP 22만, 접근 소스는 "내 IP"**(사무실 공인 IP). 나가는 규칙은 기본(전체 허용).
- 만든 뒤 콘솔에서 "관리자 비밀번호 확인"으로 root 비밀번호를 확인한다.

서버 공인 IP를 Claude에게 알려 준다(비밀번호·.pem 파일은 알려 주지 않는다).

## 3. 관리용 열쇠 등록 (사용자 1회, 이후는 Claude)

업무용 PC에 관리용 열쇠를 만들고 서버에 등록한다. Claude가 열쇠를 만들어 두면 사용자는 PowerShell에서
아래 한 줄만 실행하고 root 비밀번호를 직접 입력한다(비밀번호는 Claude에게 주지 않는다).

```powershell
type $env:USERPROFILE\.ssh\weather_ncp.pub | ssh root@서버IP "mkdir -p ~/.ssh && cat >> ~/.ssh/authorized_keys"
```

사내망에서 22번 포트가 막혀 있으면 이 단계에서 연결이 안 된다 → 정보보안 담당에 서버 IP 22번 허용을
요청하거나, 집·휴대폰 테더링에서 1회 등록한다(이후 관리도 같은 경로가 필요).

## 4. 설치 (Claude)

1. `scripts/domestic/setup.sh`를 서버로 복사해 실행 → 배포 키(공개 열쇠)가 출력된다.
2. 그 공개 열쇠를 저장소 Settings → Deploy keys에 "Allow write access"로 등록(`gh repo deploy-key add`).
3. `setup.sh` 다시 실행 → 저장소 받기, 파이썬 환경, 예약 실행 설치.
4. 업무용 PC의 `config.py`와 `credentials/`를 `/opt/weather-alert/repo/`로 복사(scp), 소유자를 `weather`로.
   **GitHub Secret `SITES_JSON`과 서버 `config.py`의 현장 목록을 같게 유지**한다(현장을 바꾸면 둘 다).
5. 시험 실행: `systemctl start weather-collect.service` → `journalctl -u weather-collect -n 60`에서
   `[다시 받기]`가 거의 없고 `발송 0건`, 공개 화면이 갱신됐는지 확인.

## 5. 함께 돌려 보기 → 정리

- 2~3일 동안 국내(:41)와 GitHub(:47) 로그를 비교한다. GitHub 쪽이 대부분 "중복 실행 건너뜀"이고
  국내 수집에 연결 실패가 없으면 성공.
- 그 뒤 cron-job.org 예약은 그대로 두어도 된다(국내가 정상이면 GitHub 실행은 곧바로 건너뜀, 예비 역할).

## 운영 메모

- 상태: `systemctl list-timers weather-collect.timer`, 기록: `journalctl -u weather-collect --since today`
- 코드는 매 실행마다 원격 최신본을 받으므로 서버에서 따로 업데이트할 필요 없다.
- 서버를 끄거나 반납하면 GitHub 수집이 자동으로 이어받는다.
- API 키가 바뀌면 서버 `config.py`와 GitHub Secret을 함께 바꾼다.
