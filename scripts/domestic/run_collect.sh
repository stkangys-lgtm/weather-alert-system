#!/usr/bin/env bash
# 국내 서버(네이버클라우드)에서 한 번 수집하고 공개 화면(docs/)을 올린다.
# .github/workflows/collector.yml과 같은 일을 하며, systemd 타이머가 부른다(설치: setup.sh).
# 안내서: design/ops/domestic-server.md
set -euo pipefail

BASE=/opt/weather-alert
REPO="$BASE/repo"
VENV="$BASE/venv"

# 앞선 실행이 아직 돌고 있으면 이번은 건너뛴다.
exec 9>"$BASE/collect.lock"
flock -n 9 || { echo "[국내 수집] 앞선 실행이 아직 진행 중이라 건너뜁니다"; exit 0; }

cd "$REPO"
# 서버 사본은 손으로 고치지 않는다: 늘 원격 최신본으로 맞춘다(config.py·credentials/는 git 밖이라 남는다).
git fetch -q origin main
git reset -q --hard origin/main
git clean -fdq -- docs

# 필요한 패키지 목록이 바뀌었을 때만 다시 설치한다.
REQ_HASH=$(sha256sum requirements.txt | cut -d' ' -f1)
if [ "$(cat "$BASE/requirements.sha" 2>/dev/null)" != "$REQ_HASH" ]; then
  "$VENV/bin/pip" install -q -r requirements.txt
  echo "$REQ_HASH" > "$BASE/requirements.sha"
fi

export TZ=Asia/Seoul
export NOTIFICATION_MODE=shadow          # 실제 발송 금지(사용자 승인 전까지)
export COLLECTION_MODE="${COLLECTION_MODE:-auto}"
"$VENV/bin/python" -m src.main

git add --all -- docs
if git diff --cached --quiet; then
  echo "[국내 수집] 바뀐 화면 자료 없음"
  exit 0
fi
git -c user.name="weather-collector-kr" -c user.email="weather-collector-kr@users.noreply.github.com" \
  commit -q -m "대시보드 자동 갱신(국내 서버) [skip ci]"
for attempt in 1 2 3; do
  if git pull -q --rebase origin main && git push -q origin HEAD:main; then
    echo "[국내 수집] 공개 화면 올림"
    exit 0
  fi
  sleep $((attempt * 5))
done
echo "[국내 수집] 올리기 실패" >&2
exit 1
