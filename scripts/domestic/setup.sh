#!/usr/bin/env bash
# 네이버클라우드 Ubuntu 서버에 국내 수집을 설치한다(root로 실행, 여러 번 실행해도 됨).
#   1회차: 프로그램 설치 + GitHub 등록용 열쇠(배포 키) 만들기 → 공개 열쇠를 출력하고 멈춤
#   2회차(배포 키 등록 뒤): 저장소 받기 + 파이썬 환경 + 예약 실행(systemd 타이머) 설치
# 안내서: design/ops/domestic-server.md
set -euo pipefail

BASE=/opt/weather-alert
REPO_SSH=git@github.com:stkangys-lgtm/weather-alert-system.git
RUN_USER=weather

[ "$(id -u)" = 0 ] || { echo "root로 실행하세요"; exit 1; }

timedatectl set-timezone Asia/Seoul
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq git python3-venv python3-pip > /dev/null
id "$RUN_USER" >/dev/null 2>&1 || useradd --system --create-home --shell /usr/sbin/nologin "$RUN_USER"
mkdir -p "$BASE"
chown "$RUN_USER:$RUN_USER" "$BASE"

HOME_DIR=$(getent passwd "$RUN_USER" | cut -d: -f6)
KEY="$HOME_DIR/.ssh/weather_deploy"
if [ ! -f "$KEY" ]; then
  sudo -u "$RUN_USER" mkdir -p "$HOME_DIR/.ssh"
  sudo -u "$RUN_USER" ssh-keygen -q -t ed25519 -N "" -C "weather-collector-kr" -f "$KEY"
  sudo -u "$RUN_USER" sh -c "ssh-keyscan -t ed25519 github.com >> '$HOME_DIR/.ssh/known_hosts' 2>/dev/null"
  sudo -u "$RUN_USER" tee "$HOME_DIR/.ssh/config" > /dev/null <<CFG
Host github.com
  IdentityFile $KEY
  IdentitiesOnly yes
CFG
fi

if ! sudo -u "$RUN_USER" git ls-remote "$REPO_SSH" HEAD > /dev/null 2>&1; then
  echo
  echo "=== GitHub 배포 키(공개 열쇠) — 저장소에 '쓰기 허용'으로 등록한 뒤 setup.sh를 다시 실행하세요 ==="
  cat "$KEY.pub"
  exit 0
fi

[ -d "$BASE/repo/.git" ] || sudo -u "$RUN_USER" git clone -q "$REPO_SSH" "$BASE/repo"
[ -x "$BASE/venv/bin/python" ] || sudo -u "$RUN_USER" python3 -m venv "$BASE/venv"
sudo -u "$RUN_USER" "$BASE/venv/bin/pip" install -q -r "$BASE/repo/requirements.txt"

install -m 755 "$BASE/repo/scripts/domestic/run_collect.sh" /usr/local/bin/weather-collect
cat > /etc/systemd/system/weather-collect.service <<UNIT
[Unit]
Description=기상안전 관제 수집(국내 서버)
Wants=network-online.target
After=network-online.target

[Service]
Type=oneshot
User=$RUN_USER
Environment=COLLECTION_MODE=auto
ExecStart=/usr/local/bin/weather-collect
TimeoutStartSec=15min
UNIT
# 한국시각 04:17(하루 첫 수집) + 04~17시 매시 :41. GitHub 수집(:47)보다 먼저 올려
# GitHub 쪽은 "20분 안에 이미 수집"으로 건너뛰고, 국내 서버가 멈추면 GitHub가 대신 수집한다.
cat > /etc/systemd/system/weather-collect.timer <<UNIT
[Unit]
Description=기상안전 관제 수집 예약(국내 서버)

[Timer]
OnCalendar=*-*-* 04:17:00
OnCalendar=*-*-* 04..17:41:00
Persistent=false

[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now weather-collect.timer

if [ ! -f "$BASE/repo/config.py" ]; then
  echo
  echo "※ 아직 config.py가 없습니다. 업무용 PC에서 config.py와 credentials/를 $BASE/repo/ 로 복사해 주세요(안내서 4단계)."
fi
echo
echo "설치 완료. 예약 확인: systemctl list-timers weather-collect.timer"
echo "한 번 시험 실행: sudo systemctl start weather-collect.service && journalctl -u weather-collect -n 40 --no-pager"
