#!/usr/bin/env bash
# 실행 중인 웹 서버에 실제 HTTP 요청을 보내 주요 화면과 API가 응답하는지 확인합니다.
set -euo pipefail

BASE_URL="${BASE_URL:-http://localhost:8000}"
JAR="$(mktemp)"
trap 'rm -f "$JAR"' EXIT
fail=0

check() {
  local label="$1" expected="$2"; shift 2
  local code
  code=$(curl -s -o /dev/null -w '%{http_code}' -b "$JAR" -c "$JAR" "$@" || true)
  if [ "$code" = "$expected" ]; then
    echo "통과  [$code] $label"
  else
    echo "실패  [$code, 기대값 $expected] $label"
    fail=1
  fi
}

echo "서버 준비 대기: $BASE_URL"
for _ in $(seq 1 30); do
  curl -sf -o /dev/null "$BASE_URL/login" && break
  sleep 1
done

# 로그인 전
check "메인 페이지"              200 "$BASE_URL/"
check "로그인 페이지"            200 "$BASE_URL/login"
check "회원가입 페이지"          200 "$BASE_URL/signup"
check "정적 JS 파일"             200 "$BASE_URL/static/app.js"
check "라운지 목록 API"          200 "$BASE_URL/api/rooms"
check "비로그인 내 정보 API 차단" 401 "$BASE_URL/api/me"
check "비로그인 마이페이지 이동"  302 "$BASE_URL/mypage"
check "잘못된 아이디 형식 거부"   400 -X POST -d "user_id=a!&password=x" "$BASE_URL/login"

check "아이디 중복 확인 API"       200 "$BASE_URL/api/users/check-id?user_id=ci_smoke_user"
check "가입 안 한 아이디 로그인 거부" 401 -X POST -d "user_id=ci_smoke_user&password=ci-password" "$BASE_URL/login"

# 회원가입 후 (가입하면 바로 로그인됩니다)
check "회원가입"                  302 -X POST \
  -d "user_id=ci_smoke_user&password=ci-password&password_confirm=ci-password&nickname=CI테스터" "$BASE_URL/signup"
check "로그인 후 내 정보 API"     200 "$BASE_URL/api/me"
check "로그인 상태로 로그인 화면 이동" 302 "$BASE_URL/login"
check "로그인 후 마이페이지"      200 "$BASE_URL/mypage"
check "내 플레이리스트 목록 API"  200 "$BASE_URL/api/me/playlists"
check "로그아웃"                  302 -X POST "$BASE_URL/logout"
check "로그아웃 후 내 정보 차단"  401 "$BASE_URL/api/me"
check "아이디·비밀번호로 다시 로그인" 302 -X POST -d "user_id=ci_smoke_user&password=ci-password" "$BASE_URL/login"
check "다시 로그인 후 내 정보 API" 200 "$BASE_URL/api/me"

if [ "$fail" -ne 0 ]; then
  echo "스모크 테스트 실패"
  exit 1
fi
echo "스모크 테스트 모두 통과"
