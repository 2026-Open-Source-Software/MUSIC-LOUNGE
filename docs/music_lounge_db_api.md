# 🎵 MUSIC LOUNGE 데이터베이스(DB) 및 API 통합 명세서

본 문서는 **취향 기반 음악 라운지(MUSIC LOUNGE)** 프로젝트의 최신 백엔드(Flask + MySQL 8.0, YouTube 공식 oEmbed·IFrame Player API) 구현 기준 데이터베이스 스키마와 REST API / SSE 실시간 이벤트 명세를 정리한 통합 문서입니다.

---

## Part 1. 데이터베이스(DB) 명세서

### 1.1 DB 설계 개요
* **DBMS**: MySQL 8.0 (InnoDB, 문자셋 `utf8mb4`, 콜레이션 `utf8mb4_unicode_ci`)
* **스키마 원본**: [`db/init.sql`](../db/init.sql). Docker Compose의 `db` 컨테이너가 볼륨이 비어 있는 첫 실행 때 자동 적용합니다. 앱(`storage.py`)은 테이블을 만들지 않고 시작 시 필수 테이블 7개의 존재만 확인합니다.
* **접속 방식**: PyMySQL + DBUtils `PooledDB` 커넥션 풀. 요청 단위로 연결을 빌려 성공 시 `COMMIT`, 예외 시 `ROLLBACK` 후 풀에 반납합니다. SQL 파라미터 자리표시자는 `%s`입니다.
* **설계 핵심 방향**:
  1. 불필요한 세션(`sessions`) 및 개별 트랙(`tracks`, `playlist_tracks`) 테이블을 제거하고 핵심 테이블 중심으로 경량화했습니다.
  2. 유튜브 곡 정보(제목·채널명)는 공식 oEmbed로 조회한 후 `playlists` 테이블 내부에 JSON(`songs`) 형태로 직렬화하여 관리합니다.
  3. 좋아요 증감(`likes`)과 플레이리스트 수정 시각(`updated_at`)은 **MySQL Trigger**를 통해 DB 레벨에서 자동 갱신됩니다.
  4. 외래키(`FOREIGN KEY ... ON DELETE CASCADE`)로 회원·플레이리스트 삭제 시 연관 데이터를 함께 정리합니다.

### 1.2 전체 테이블 요약
| 번호 | 테이블명 | 한글명 | 주요 역할 |
| :---: | :--- | :--- | :--- |
| **1** | `users` | 회원 정보 | 사용자 계정, 프로필(닉네임, 취향 태그, 이미지), 권한 및 상태 관리 |
| **2** | `lounges` | 장르별 라운지 | 음악 장르별(발라드, R&B, 힙합, 인디) 라운지 공간 정보 관리 |
| **3** | `playlists` | 플레이리스트 | 사용자가 생성한 플레이리스트 제목, 수록곡·공유방 JSON(또는 유튜브 URL), 좋아요 수 관리 |
| **4** | `playlist_likes` | 플레이리스트 좋아요 매핑 | 회원별 플레이리스트 좋아요 이력 관리 및 중복 좋아요 방지 |
| **5** | `messages` | 실시간 채팅 내역 | 각 장르 라운지별 최근 채팅 메시지 보관 (방당 최신 100건 유지) |
| **6** | `playlist_rooms` | 함께 듣기 방 | 방 메타데이터와 재생 동기화 상태 ([함께 듣기 방 명세](room_system_명세서_참고용.md) 참고) |
| **7** | `room_messages` | 방 전용 채팅 | 함께 듣기 방 내부 채팅 ([함께 듣기 방 명세](room_system_명세서_참고용.md) 참고) |

---

### 1.3 테이블별 상세 스키마 명세

#### 1) `users` (회원 정보 테이블)
사용자의 계정 정보와 프로필, 권한 및 계정 상태를 관리합니다.

| 컬럼명 | 데이터 타입 | 제약 조건 | 기본값 | 설명 및 역할 |
| :--- | :--- | :--- | :--- | :--- |
| **`id`** | `INT` | `PRIMARY KEY AUTO_INCREMENT` | 자동 증가 | 내부 외래키(FK) 참조용 회원 고유 번호 (`session['user_pk']`) |
| **`user_id`** | `VARCHAR(64)` | `NOT NULL UNIQUE` | - | 로그인 아이디 (영문·숫자·밑줄 4~20자, 중복 불가) |
| **`password_hash`** | `VARCHAR(255)` | `NOT NULL` | - | Werkzeug로 단방향 해시한 비밀번호 |
| **`nickname`** | `VARCHAR(64)` | `NOT NULL` | - | 라운지 및 플레이리스트에 표시될 사용자 닉네임 (2~20자) |
| **`tag`** | `VARCHAR(100)` | `NULL` | `NULL` | 사용자 대표 음악 취향 태그 (예: `#힙합`, `#알앤비`) |
| **`profile_image`** | `VARCHAR(500)` | `NULL` | `NULL` | 프로필 이미지 URL 또는 경로 |
| **`role`** | `VARCHAR(16)` | `NOT NULL`, `CHECK (role IN ('USER', 'ADMIN'))` | `'USER'` | 사용자 권한 등급 (`USER`: 일반 회원, `ADMIN`: 관리자) |
| **`status`** | `VARCHAR(16)` | `NOT NULL`, `CHECK (status IN ('ACTIVE', 'LOCKED', 'DELETED'))` | `'ACTIVE'` | 계정 상태 (`ACTIVE`: 정상, `LOCKED`: 정지, `DELETED`: 탈퇴) |

---

#### 2) `lounges` (장르별 라운지 테이블)
음악 장르별로 구분된 라운지 공간의 정보를 관리합니다. `db/init.sql`이 기본 라운지 4개(`ballad`, `rnb`, `hiphop`, `indie`)를 `INSERT IGNORE`로 넣습니다.

| 컬럼명 | 데이터 타입 | 제약 조건 | 기본값 | 설명 및 역할 |
| :--- | :--- | :--- | :--- | :--- |
| **`id`** | `INT` | `PRIMARY KEY AUTO_INCREMENT` | 자동 증가 | 라운지 고유 번호 |
| **`room`** | `VARCHAR(64)` | `NOT NULL UNIQUE` | - | 장르 라운지 식별 코드 (예: `ballad`, `rnb`, `hiphop`, `indie`) |
| **`name`** | `VARCHAR(100)` | `NOT NULL` | - | 라운지 표시 이름 (예: `발라드`, `R&B`, `힙합`, `인디`) |
| **`description`** | `VARCHAR(500)` | `NULL` | `NULL` | 라운지 설명 및 소개글 (이모지 포함 가능) |
| **`thumbnail_image`** | `VARCHAR(500)` | `NULL` | `NULL` | 라운지 대표 썸네일 이미지 URL |

---

#### 3) `playlists` (플레이리스트 테이블)
사용자가 생성하고 관리하는 플레이리스트의 기본 정보, 수록곡(또는 유튜브 URL), 좋아요 수를 관리합니다. `sample_data.py`의 샘플 목록 ID(1~8)와 겹치지 않도록 `AUTO_INCREMENT=9`부터 시작합니다.

| 컬럼명 | 데이터 타입 | 제약 조건 | 기본값 | 설명 및 역할 |
| :--- | :--- | :--- | :--- | :--- |
| **`id`** | `INT` | `PRIMARY KEY AUTO_INCREMENT` | 9부터 자동 증가 | 플레이리스트 고유 번호 |
| **`owner_id`** | `INT` | `NOT NULL`, `FK -> users(id) ON DELETE CASCADE` | - | 생성한 회원 고유 번호 (회원 탈퇴 시 연쇄 삭제) |
| **`title`** | `VARCHAR(120)` | `NOT NULL` | - | 플레이리스트 제목 (1~60자, 예: `Good Vibes Only`) |
| **`songs`** | `MEDIUMTEXT` | `NOT NULL` | - | 유튜브 플레이리스트 URL 또는 추출된 수록곡 배열·공유 라운지(`room`, `shared_rooms`) JSON 문자열 |
| **`likes`** | `INT` | `NOT NULL`, `CHECK (likes >= 0)` | `0` | 좋아요 수 캐시 (랭킹 산정용, 음수 방지, 트리거로 자동 증감) |
| **`created_at`** | `DATETIME` | `NOT NULL` | `CURRENT_TIMESTAMP` | 플레이리스트 최초 생성 일시 |
| **`updated_at`** | `DATETIME` | `NOT NULL` | `CURRENT_TIMESTAMP` | 플레이리스트 최종 수정 일시 (제목·수록곡 수정 시 트리거로 자동 갱신) |

> **💡 `playlists.songs` 내부 JSON 구조 상세**
> ```json
> {
>   "room": "hiphop",
>   "shared_rooms": ["hiphop", "rnb"],
>   "songs": [
>     {
>       "video_id": "ba7mB8oueCY",
>       "url": "https://www.youtube.com/watch?v=ba7mB8oueCY",
>       "title": "SUN GOES DOWN",
>       "artist": "Khalid",
>       "duration": 185
>     }
>   ]
> }
> ```
> 수집한 플레이리스트는 원본 정보를 담은 `collected_from` 키가 추가됩니다.

---

#### 4) `playlist_likes` (플레이리스트 좋아요 매핑 테이블)
어떤 회원이 어떤 플레이리스트에 좋아요를 눌렀는지 기록하며 중복 좋아요를 방지합니다.

| 컬럼명 | 데이터 타입 | 제약 조건 | 기본값 | 설명 및 역할 |
| :--- | :--- | :--- | :--- | :--- |
| **`user_id`** | `INT` | `PK`, `NOT NULL`, `FK -> users(id) ON DELETE CASCADE` | - | 좋아요를 누른 회원 고유 번호 (`users.id`, 탈퇴 시 연쇄 삭제) |
| **`playlist_id`** | `INT` | `PK`, `NOT NULL`, `FK -> playlists(id) ON DELETE CASCADE` | - | 좋아요 대상 플레이리스트 번호 (`playlists.id`, 삭제 시 연쇄 삭제) |
| **`created_at`** | `DATETIME` | `NOT NULL` | `CURRENT_TIMESTAMP` | 좋아요를 누른 일시 |

* **복합 기본키 제약**: `PRIMARY KEY (user_id, playlist_id)`를 통해 한 사용자가 동일 플레이리스트에 중복으로 좋아요를 누르는 것을 방지합니다.

---

#### 5) `messages` (실시간 라운지 채팅 내역 테이블)
라운지 내 실시간 채팅 메시지를 저장하고 최근 대화 목록(최대 100건)을 제공합니다. 메시지를 저장할 때마다 해당 라운지의 최신 100건을 제외한 나머지를 삭제합니다.

| 컬럼명 | 데이터 타입 | 제약 조건 | 기본값 | 설명 및 역할 |
| :--- | :--- | :--- | :--- | :--- |
| **`id`** | `INT` | `PRIMARY KEY AUTO_INCREMENT` | 자동 증가 | 채팅 메시지 고유 번호 |
| **`room`** | `VARCHAR(64)` | `NOT NULL` | - | 메시지가 전송된 라운지 코드 (`lounges.room`) |
| **`user_id`** | `VARCHAR(64)` | `NOT NULL` | - | 작성자 로그인 아이디 (`users.user_id`) |
| **`nickname`** | `VARCHAR(64)` | `NOT NULL` | - | 메시지 작성 시점의 닉네임 |
| **`text`** | `VARCHAR(500)` | `NOT NULL` | - | 채팅 메시지 본문 (1~300자) |
| **`created_at`** | `VARCHAR(64)` | `NOT NULL` | - | 작성 시각 (UTC ISO-8601 문자열) |

---

### 1.4 데이터베이스 트리거(Triggers) 및 인덱스(Indexes)
| 구분 | 명칭 | 대상 테이블 | 동작 시점 및 설명 |
| :--- | :--- | :--- | :--- |
| **Trigger** | `update_playlist_timestamp` | `playlists` | `BEFORE UPDATE` 시 `title` 또는 `songs`가 바뀌면 `updated_at = CURRENT_TIMESTAMP` 자동 갱신 |
| **Trigger** | `trg_like_add` | `playlist_likes` | `AFTER INSERT` 시 해당 `playlists.likes` 값을 `+ 1` 자동 증가 |
| **Trigger** | `trg_like_remove` | `playlist_likes` | `AFTER DELETE` 시 해당 `playlists.likes` 값을 `- 1` 자동 감소 (0 미만으로 내려가지 않음) |
| **Index** | `idx_playlists_owner_id` | `playlists(owner_id)` | 회원별 플레이리스트 조회 |
| **Index** | `idx_playlists_likes` | `playlists(likes DESC)` | 좋아요 순 정렬 |
| **Index** | `idx_playlist_likes_playlist_id` | `playlist_likes(playlist_id)` | 플레이리스트별 좋아요 조회 |
| **Index** | `idx_messages_room_id` | `messages(room, id)` | 라운지별 최근 채팅 메시지 100건 고속 조회 및 오래된 메시지 정리 |

* 함께 듣기 방 관련 테이블(`playlist_rooms`, `room_messages`)의 인덱스는 [함께 듣기 방 명세](room_system_명세서_참고용.md)를 참고합니다.
* 동시 수정이 일어날 수 있는 계정 정보 수정과 방 재생 제어·종료는 `SELECT ... FOR UPDATE`로 행을 잠근 뒤 갱신합니다.

---
---

## Part 2. API 명세서

### 2.1 공통 규격 (Common Specifications)
* **인증 방식**: Flask 서버 세션 쿠키 (`SESSION_COOKIE_HTTPONLY=True`, `SESSION_COOKIE_SAMESITE='Lax'`)
* **보안 및 출처(Origin) 검증**: `GET`, `HEAD`, `OPTIONS` 외의 상태 변경 요청(`POST`, `PATCH`, `PUT`, `DELETE`) 및 실시간 스트림(`/events`) 요청 시 `Origin` 헤더가 현재 호스트와 일치하는지 검증 (불일치 시 `403 Forbidden`)
* **데이터 형식**: 요청 및 응답 모두 `application/json` 사용 (단, `/login`·`/signup` 폼 전송은 `application/x-www-form-urlencoded` 지원)
* **공통 에러 응답 형식**:
  ```json
  {
    "error": "상세 에러 메시지 문자열"
  }
  ```
  * 주요 상태 코드: `400 Bad Request`(입력값 오류), `401 Unauthorized`(비로그인), `403 Forbidden`(권한/출처 오류), `404 Not Found`(대상 없음), `409 Conflict`(미접속/미준비 상태, 중복 아이디), `422 Unprocessable Entity`(가져올 수 없는 YouTube 영상), `429 Too Many Requests`(곡 정보 가져오기·AI 추천 동시 요청 제한), `502/503/504`(YouTube oEmbed·Ollama·iTunes 연동 오류)

---

### 2.2 전체 API 엔드포인트 요약표

| 분류 | Method | Endpoint | 설명 | 인증 필요 |
| :--- | :---: | :--- | :--- | :---: |
| **인증/계정** | `POST` | `/login` | 가입한 계정으로 로그인 | X |
| **인증/계정** | `POST` | `/signup` | 회원가입 후 바로 로그인 | X |
| **인증/계정** | `GET` | `/api/users/check-id` | 아이디 사용 가능 여부 확인 | X |
| **인증/계정** | `POST` | `/logout` | 실시간 라운지 연결 종료 및 로그아웃 | X |
| **회원/프로필** | `GET` | `/api/me` | 내 프로필 정보(아이디, 닉네임, 태그, 권한 등) 조회 | O |
| **회원/프로필** | `PATCH` | `/api/me` | 내 닉네임, 취향 태그, 프로필 이미지, 비밀번호 수정 | O |
| **회원/프로필** | `DELETE` | `/api/me` | 회원 탈퇴 (연관 플레이리스트·좋아요·함께 듣기 방 CASCADE 삭제) | O |
| **회원/프로필** | `GET` | `/api/me/likes` | 내가 좋아요 누른 플레이리스트 목록 조회 | O |
| **라운지** | `GET` | `/api/rooms` | 전체 장르 라운지 목록 및 현재 접속 인원수 조회 | X |
| **라운지** | `GET` | `/api/rooms/<room>/playlists` | 해당 라운지에 공유된 플레이리스트 목록 조회 (로그인 시 수집 상태 포함) | X |
| **라운지** | `POST` | `/api/rooms/<room>/playlists` | 플레이리스트 생성과 동시에 해당 라운지에 즉시 공유 | O |
| **라운지** | `POST` | `/api/rooms/<room>/playlists/<id>/like` | 플레이리스트 좋아요 토글 (추가/취소) | O |
| **내 보관함** | `GET` | `/api/me/playlists` | 내 보관함 플레이리스트 목록 조회 | O |
| **내 보관함** | `POST` | `/api/me/playlists` | 내 보관함에 새 플레이리스트 생성 | O |
| **내 보관함** | `PATCH` | `/api/me/playlists/<id>` | 내 플레이리스트 제목·장르·수록곡 수정 | O |
| **내 보관함** | `DELETE` | `/api/me/playlists/<id>` | 내 플레이리스트 삭제 | O |
| **내 보관함** | `PUT` | `/api/me/playlists/<id>/share` | `{room, enabled}` 내 플레이리스트의 특정 라운지 공유 설정/해제 | O |
| **내 보관함** | `POST` | `/api/playlists/cart-combine` | 전달된 제목·곡으로 플레이리스트 생성, 선택적으로 라운지 공유 | O |
| **유튜브** | `POST` | `/api/import` | 유튜브 영상 URL의 곡 정보(oEmbed). 재생목록 URL은 `playlist_id` 반환 | O |
| **유튜브** | `POST` | `/api/import/videos` | 브라우저가 IFrame API로 읽은 재생목록 영상 ID들의 곡 정보 (최대 100곡) | O |
| **검색** | `GET` | `/api/search?q=&room=` | 라운지에 공유된 플레이리스트를 제목·작성자 닉네임으로 검색, 좋아요 순 최대 20개 | X |
| **찾기·수집** | `GET` | `/api/discovery/songs?q=` | DB에 담긴 곡을 제목·가수로 검색, 최대 10곡 | X |
| **찾기·수집** | `GET` | `/api/discovery/playlists?first=&second=&third=` | 선택한 1~3곡(영상 ID)이 모두 담긴 플레이리스트, 좋아요 순 최대 30개 | X |
| **찾기·수집** | `POST` | `/api/discovery/playlists/<id>/collect` | 플레이리스트를 내 수집한 플레이리스트로 복사 | O |
| **실시간/채팅** | `GET` | `/api/rooms/<room>/events?connection=<token>` | 라운지 실시간 SSE 이벤트 스트림 구독 | O |
| **실시간/채팅** | `GET`, `POST` | `/api/rooms/<room>/messages` | 라운지 최근 채팅 100건 조회(`GET`) 및 메시지 전송(`POST`) | O |
| **실시간/채팅** | `POST` | `/api/rooms/<room>/listening` | `{connection, playlist_id}` 현재 듣는 플레이리스트 알림 (NOW LISTENING 표시용) | O |
| **실시간/채팅** | `POST` | `/api/rooms/<room>/leave` | `{connection}` 라운지 현재 연결 명시적 퇴장 | O |
| **AI 추천** | `POST` | `/api/rooms/<room>/ai-recommend` | `{request?}` AI 노래 추천, 요청자에게만 응답 | O |
| **함께 듣기 방** | `GET` | `/api/rooms/<room>/playlist-rooms` | 라운지의 활성 방 목록 조회 | X |
| **함께 듣기 방** | `POST` | `/api/rooms/<room>/playlist-rooms` | `{playlist_id, title?}` 방 만들기 | O |
| **함께 듣기 방** | `GET` | `/api/playlist-rooms/<id>` | 방 상세(현재 곡·동기화 위치·대기열·참여자·`server_time`) | O |
| **함께 듣기 방** | `DELETE` | `/api/playlist-rooms/<id>` | 방장의 방 종료 | O |
| **함께 듣기 방** | `POST` | `/api/playlist-rooms/<id>/control` | 방장 전용 재생 제어(`play`·`pause`·`seek`·`next_track`·`prev_track`·`change_track`) | O |
| **함께 듣기 방** | `GET`, `POST` | `/api/playlist-rooms/<id>/messages` | 방 채팅 조회·전송 | O |
| **함께 듣기 방** | `GET` | `/api/playlist-rooms/<id>/events?connection=<token>` | 방 SSE 이벤트 스트림 구독 | O |
| **함께 듣기 방** | `POST` | `/api/playlist-rooms/<id>/leave` | `{connection}` 방 퇴장 | O |

* 함께 듣기 방 API의 요청·응답 상세는 [함께 듣기 방 명세](room_system_명세서_참고용.md)를 참고합니다.
* 화면 라우트(`GET /`, `GET /login`, `GET /mypage`)는 API가 아니므로 표에서 제외했습니다.

---

### 2.3 도메인별 상세 API 명세

> 함께 듣기 방 API(`/api/rooms/<room>/playlist-rooms`, `/api/playlist-rooms/...`)의 상세는 [함께 듣기 방 명세](room_system_명세서_참고용.md)를 참고합니다.

#### 0) 플레이리스트 공통 응답 객체

플레이리스트를 돌려주는 API(보관함·라운지 목록·좋아요 목록·검색·생성·수정)는 아래 형식을 공통으로 사용합니다.

```json
{
  "id": 9,
  "member_id": "9f86d081884c7d659a2feaa0",
  "user": "지민",
  "title": "Good Vibes Only",
  "room": "hiphop",
  "room_name": "힙합",
  "shared_rooms": ["hiphop"],
  "likes": 15,
  "songs": [
    {
      "video_id": "ba7mB8oueCY",
      "url": "https://www.youtube.com/watch?v=ba7mB8oueCY",
      "title": "SUN GOES DOWN",
      "artist": "Khalid",
      "duration": 185
    }
  ],
  "created_at": "2026-11-10 12:00:00",
  "updated_at": "2026-11-10 12:00:00",
  "collected_from": null
}
```

* `member_id`: 로그인 아이디를 해시한 공개 식별자. 아이디 자체는 응답에 노출하지 않습니다.
* `collected_from`: 수집한 플레이리스트면 `{"playlist_id", "nickname", "likes"}`(원본 번호·원작자 닉네임·원본 좋아요 수), 직접 만든 목록이면 `null`
* 라운지 목록(`GET /api/rooms/<room>/playlists`, SSE `snapshot`)은 여기에 `collect_state`가 추가됩니다: `sample`(예시 목록), `login`(비로그인), `mine`(내 목록), `collected`(이미 수집), `available`(수집 가능). 예시 목록(`sample_data.py`)에는 `"sample": true`가 붙고 `member_id`는 `sample-<id>`입니다.

---

#### 1) 인증 및 회원 프로필 API (`users` 연동)

##### ① 로그인 (`POST /login`)
* **설명**: 가입한 계정의 비밀번호와 상태(`ACTIVE`)를 검증해 로그인 세션을 발급합니다. 가입하지 않은 아이디나 틀린 비밀번호는 `401`을 돌려주며, 계정을 새로 만들지 않습니다.
* **Request (`FormData` / `application/x-www-form-urlencoded`)**
  * `user_id` (필수): 영문, 숫자, 밑줄(`_`) 조합 4~20자
  * `password` (필수): 1~128자
  * `next` (선택): 로그인 후 돌아갈 이 사이트 안의 경로 (예: `/?room=ballad`). 외부 주소는 무시하고 `/mypage`로 이동

##### ①-2 회원가입 (`POST /signup`)
* **설명**: 신규 계정을 생성(`INSERT INTO users`)하고 바로 로그인 세션을 발급합니다. 이미 있는 `user_id`면 `409`를 돌려줍니다.
* **Request (`FormData` / `application/x-www-form-urlencoded`)**
  * `user_id` (필수): 영문, 숫자, 밑줄(`_`) 조합 4~20자
  * `password` (필수): 1~128자
  * `password_confirm` (필수): `password`와 같아야 함 (다르면 `400`)
  * `nickname` (필수): 2~20자
  * `tag` (선택): 대표 취향 태그 (예: `#힙합`)
  * `profile_image` (선택): 프로필 이미지 URL
  * `next` (선택): 가입 후 돌아갈 이 사이트 안의 경로
* **`POST /login`, `POST /signup` 공통 Response**
  * `Accept: application/json` 요청 시 `200 OK`: `{"ok": true, "redirect_url": "/mypage"}` (`next`가 있으면 그 경로)
  * 그 외에는 `302` 리다이렉트로 `redirect_url`과 같은 곳으로 이동
* **오류**
  * `POST /login`: `400`(아이디·비밀번호 형식), `401`(가입하지 않은 아이디 또는 비밀번호 불일치), `403`(정지·탈퇴 계정)
  * `POST /signup`: `400`(아이디·비밀번호·닉네임 형식, 비밀번호 확인 불일치), `409`(이미 사용 중인 아이디)
* 이미 로그인한 상태로 `GET /login`, `GET /signup`에 들어오면 화면 대신 `next`(없으면 `/mypage`)로 이동합니다.

##### ①-3 아이디 사용 가능 여부 (`GET /api/users/check-id?user_id=...`)
* **설명**: 회원가입 화면에서 아이디를 입력하는 동안 이미 가입된 아이디인지 확인합니다. 형식이 틀리면 `400`.
* **Response (`200 OK`)**: `{"user_id": "jimin123", "available": true}`

##### ② 로그아웃 (`POST /logout`)
* **설명**: 해당 세션의 실시간 연결을 모두 종료하고 세션을 비운 뒤 `/login`으로 `302` 리다이렉트합니다. 로그인하지 않은 상태에서 호출해도 같은 응답입니다.

##### ③ 내 프로필 조회 및 수정 (`GET /api/me`, `PATCH /api/me`)
* **`PATCH /api/me` Request Body** (모든 필드 선택)
  ```json
  {
    "nickname": "지민_힙합러",
    "tag": "#알앤비",
    "profile_image": "https://example.com/profile.png",
    "current_password": "기존비밀번호(비밀번호 변경 시 필수)",
    "new_password": "새비밀번호"
  }
  ```
  * 닉네임은 2~20자, 새 비밀번호는 1~128자. `new_password`가 있으면 `current_password`가 일치해야 합니다(불일치 시 `400`).
  * 수정 후 모든 라운지에 `playlists_changed`를 보내 바뀐 닉네임이 반영되게 합니다.
* **`GET`, `PATCH /api/me` Response (`200 OK`)**
  ```json
  {
    "id": 1,
    "user_pk": 1,
    "user_id": "jimin123",
    "nickname": "지민_힙합러",
    "tag": "#알앤비",
    "profile_image": "https://example.com/profile.png",
    "role": "USER",
    "member_id": "9f86d081884c7d659a2feaa0"
  }
  ```

##### ④ 회원 탈퇴 (`DELETE /api/me`)
* **설명**: 현재 로그인한 회원 계정을 삭제하며, DB 외래키(`ON DELETE CASCADE`)를 통해 작성한 플레이리스트, 좋아요 이력, 개설한 함께 듣기 방이 함께 삭제됩니다.
* **Response (`200 OK`)**
  ```json
  {
    "ok": true,
    "message": "회원 탈퇴가 완료되었습니다."
  }
  ```

##### ⑤ 내가 좋아요 누른 플레이리스트 (`GET /api/me/likes`)
* **Response (`200 OK`)**: 좋아요를 누른 최신순으로 [공통 응답 객체](#0-플레이리스트-공통-응답-객체) 배열

---

#### 2) 장르별 라운지 API (`lounges`, `playlists`, `playlist_likes` 연동)

##### ① 전체 장르 라운지 목록 조회 (`GET /api/rooms`)
* **설명**: `lounges` 테이블의 모든 장르 라운지 정보와 실시간 접속자 수(`current_users`)를 조회합니다. DB를 읽지 못하면 `sample_data.py`의 기본 라운지로 대신합니다(이때는 `id`가 없음).
* **Response (`200 OK`)**
  ```json
  {
    "ballad": {
      "id": 1,
      "room": "ballad",
      "name": "발라드",
      "emoji": "🌙",
      "description": "🌙 발라드 라운지",
      "thumbnail_image": null,
      "current_users": 3
    },
    "hiphop": {
      "id": 3,
      "room": "hiphop",
      "name": "힙합",
      "emoji": "🔥",
      "description": "🔥 힙합 라운지",
      "thumbnail_image": null,
      "current_users": 5
    }
  }
  ```

##### ② 라운지 공유 목록 조회·생성 (`GET`, `POST /api/rooms/<room>/playlists`)
* **`GET`**: 라운지에 공유된 플레이리스트와 예시 목록을 좋아요 순으로 반환합니다(공통 응답 객체 + `collect_state`). 로그인 없이 조회할 수 있습니다.
* **`POST`** (로그인 필요): 플레이리스트를 만들면서 즉시 해당 라운지에 공유합니다. Body는 아래 3)-① 플레이리스트 생성과 같고 `room`은 경로의 라운지로 고정됩니다. `201 Created`로 생성된 객체를 반환하고 라운지에 `playlists_changed`를 보냅니다.
* 존재하지 않는 라운지는 `404`

##### ③ 플레이리스트 좋아요 토글 (`POST /api/rooms/<room>/playlists/<int:playlist_id>/like`)
* **설명**: 로그인한 회원이 해당 플레이리스트에 좋아요를 누르지 않았다면 `playlist_likes`에 추가(트리거로 `likes + 1`)하고, 이미 눌렀다면 취소(`likes - 1`)합니다. 해당 라운지에 공유되지 않은 목록이면 `404`입니다.
* **Response (`200 OK`)**
  ```json
  {
    "likes": 16,
    "is_liked_by_me": true
  }
  ```
* 목록이 공유된 모든 라운지에 `playlists_changed`를 보냅니다.

---

#### 3) 내 플레이리스트 보관함 API (`playlists` 연동)

##### ① 플레이리스트 생성 (`POST /api/me/playlists`)
* **설명**: 미공유 상태(`shared_rooms: []`)로 보관함에 생성합니다.
* **Request Body**
  ```json
  {
    "title": "Good Vibes Only",
    "room": "hiphop",
    "songs": [
      "https://youtu.be/ba7mB8oueCY",
      "곡 이름 | https://www.youtube.com/watch?v=M7lc1UVf-VE",
      {
        "url": "https://www.youtube.com/watch?v=ba7mB8oueCY",
        "title": "SUN GOES DOWN",
        "artist": "Khalid",
        "duration": 185
      }
    ]
  }
  ```
  * `title`: 1~60자 / `songs`: 1~100곡. 각 곡은 유튜브 링크 문자열, `곡 이름 | 링크` 문자열, 또는 곡 객체
  * 링크는 `watch`, `youtu.be`, `shorts`, `live`, `embed`, `music.youtube.com` 형식을 검증해 표준 URL과 `video_id`로 저장합니다.
  * `room`: 기본 장르(라운지 코드). 생략하면 `ballad`
* **Response (`201 Created`)**: 생성된 [공통 응답 객체](#0-플레이리스트-공통-응답-객체)

##### ② 내 플레이리스트 조회 (`GET /api/me/playlists`)
* **Response (`200 OK`)**: 내가 만든 목록과 수집한 목록의 공통 응답 객체 배열(최신순). 수집한 목록은 `collected_from`으로 구분합니다.

##### ③ 플레이리스트 수정·삭제 (`PATCH`, `DELETE /api/me/playlists/<int:playlist_id>`)
* **`PATCH` Body**: ①과 같은 `title`, `songs`, `room`. 이전 데이터의 텍스트 곡명은 그대로 보존됩니다.
* **Response (`200 OK`)**: `{"ok": true, "playlist": { ...공통 응답 객체 }}`
* 수정·삭제 후 목록이 공유되어 있던 라운지에 `playlists_changed`를 보냅니다.
* 내 목록이 아니거나 없으면 `404`, 수집한 목록을 수정하면 `400`(삭제는 가능)

##### ④ 라운지 공유 설정/해제 (`PUT /api/me/playlists/<int:playlist_id>/share`)
* **Request Body**
  ```json
  {
    "room": "hiphop",
    "enabled": true
  }
  ```
* **Response (`200 OK`)**: `{"ok": true, "playlist": { ...공통 응답 객체 }}`
* 공유 해제는 보관함 원본을 유지합니다. 수집한 목록은 공유할 수 없습니다(`400`).

##### ⑤ 곡 묶음으로 플레이리스트 생성 (`POST /api/playlists/cart-combine`)
* **설명**: 화면에서 모은 곡으로 플레이리스트를 만들고, 선택적으로 라운지에 바로 공유합니다.
* **Request Body**: ①의 필드에 공유 옵션 추가
  * `shared_room`: 공유할 라운지 코드, 또는
  * `is_public: true`이면 `room`의 라운지에 공유
  * 존재하지 않는 라운지면 공유 없이 생성
* **Response (`201 Created`)**: 생성된 공통 응답 객체

---

#### 4) 유튜브 곡 정보 API (공식 oEmbed)

> 저작권·YouTube 약관 준수를 위해 서버는 음원·영상을 내려받거나 저장·전송하지 않습니다. 재생은 브라우저의 YouTube IFrame Player API(`youtube-nocookie.com`)가 직접 담당하며, 이전의 MP3 변환 API(`/api/playlists/<id>/audio/...`)와 `ytdlp-server`는 제거되었습니다.

##### ① 영상 곡 정보 가져오기 (`POST /api/import`)
* **설명**: 영상 URL은 `https://www.youtube.com/oembed`로 제목·채널명을 조회합니다. oEmbed가 401/403/404를 돌려주는 영상(비공개·삭제·임베드 금지)은 `422`로 거절합니다. 재생목록 URL은 서버가 읽지 않고 `playlist_id`만 돌려주며, 브라우저가 IFrame API의 `getPlaylist()`로 영상 ID를 읽어 ②를 호출합니다. 결과는 6시간 캐시하고 동시 조회는 2건까지입니다(초과 시 `429`).
* **Request Body**
  ```json
  { "url": "https://youtu.be/ba7mB8oueCY" }
  ```
* **Response (`200 OK`)**
  ```json
  {
    "title": "Khalid - SUN GOES DOWN",
    "source_url": "https://youtu.be/ba7mB8oueCY",
    "skipped": 0,
    "limit_reached": false,
    "tracks": [
      {
        "video_id": "ba7mB8oueCY",
        "url": "https://www.youtube.com/watch?v=ba7mB8oueCY",
        "title": "Khalid - SUN GOES DOWN",
        "artist": "Khalid",
        "duration": 0
      }
    ]
  }
  ```
* 재생목록 URL의 응답: `{"playlist_id": "PLxxxxxx", "title": "", "tracks": [], "skipped": 0, "limit_reached": false, "source_url": "..."}`
* `duration`은 oEmbed가 제공하지 않아 항상 `0`이며, 재생 중 플레이어가 알려주는 길이를 사용합니다.

##### ② 재생목록 영상들의 곡 정보 (`POST /api/import/videos`)
* **Request Body**: `{"video_ids": ["ba7mB8oueCY", "..."], "playlist_id": "PLxxxxxx"}` (`playlist_id`는 선택, 재생목록 제목 조회용)
* **동작**: 형식이 틀리거나 중복된 ID, 가져올 수 없는 영상은 `skipped`로 셉니다. 최대 100곡, oEmbed 동시 호출 4건, 결과 6시간 캐시. 가져올 수 있는 영상이 하나도 없으면 `422`.
* **Response (`200 OK`)**: `{"title", "tracks", "skipped", "limit_reached"}` (`title`은 재생목록 제목)

---

#### 5) 검색 API

##### ① 공유 플레이리스트 검색 (`GET /api/search`)
* **Query Parameters**: `?q=드라이브&room=hiphop` (둘 다 선택)
* **설명**: 라운지에 공유된 플레이리스트 중 제목 또는 작성자 닉네임에 `q`가 포함된 목록을 찾습니다(대소문자 무시). `room`을 주면 그 라운지에 공유된 목록만 찾습니다.
* **Response (`200 OK`)**: 좋아요 순 최대 20개의 공통 응답 객체 배열

---

#### 6) 플레이리스트 찾기·수집 API (`discovery_service.py`)

> 같은 곡 여부는 YouTube 영상 ID로 판단합니다. 공유 여부와 관계없이 모든 플레이리스트를 대상으로 하되, 수집한 플레이리스트(복사본)는 제외합니다.

##### ① 곡 검색 (`GET /api/discovery/songs?q=밤편지`)
* **설명**: DB의 플레이리스트에 담긴 곡 중 제목이나 가수(채널명)에 검색어가 포함된 곡을 찾습니다. 검색어는 120자 이하. 제목이 정확히 일치 → 제목이 검색어로 시작 → 그 외 순서, 같은 순위에서는 담긴 플레이리스트가 많은 곡이 먼저입니다.
* **Response (`200 OK`)**
  ```json
  {
    "songs": [
      {
        "title": "밤편지",
        "artist": "IU",
        "video_id": "BzYnNdJhZQw",
        "url": "https://www.youtube.com/watch?v=BzYnNdJhZQw",
        "playlist_count": 3
      }
    ]
  }
  ```

##### ② 선택한 곡이 모두 담긴 플레이리스트 (`GET /api/discovery/playlists?first=&second=&third=`)
* **Query Parameters**: 서로 다른 영상 ID 1~3개(11자). 형식이 틀리거나 중복이면 `400`
* **Response (`200 OK`)**: 좋아요 순 최대 30개
  ```json
  {
    "playlists": [
      {
        "id": 12,
        "title": "새벽 감성",
        "user": "지민",
        "member_id": "9f86d081884c7d659a2feaa0",
        "likes": 7,
        "song_count": 15,
        "shared_rooms": ["ballad"],
        "cover_url": "https://i.ytimg.com/vi/BzYnNdJhZQw/hqdefault.jpg",
        "songs": [ { "title": "...", "artist": "...", "url": "...", "video_id": "..." } ],
        "collect_state": "available"
      }
    ]
  }
  ```

##### ③ 플레이리스트 수집 (`POST /api/discovery/playlists/<int:playlist_id>/collect`)
* **설명**: 원본 플레이리스트를 내 계정에 "수집한 플레이리스트"로 복사합니다. 복사본은 원본 정보(`collected_from`)를 기억하며 수정·라운지 공유는 할 수 없고 삭제만 가능합니다.
* **Response (`201 Created`)**: 복사된 공통 응답 객체(`collected_from`에 원본 좋아요 수 포함)
* **오류**: `404`(원본 없음, 또는 수집한 복사본을 다시 수집), `400`(내 플레이리스트, 이미 수집함, 재생 가능한 곡 없음)

---

#### 7) 실시간 라운지 채팅 및 SSE 이벤트 스트림 API (`messages`, `realtime.py` 연동)

##### ① 실시간 이벤트 스트림 구독 (`GET /api/rooms/<room>/events?connection=<토큰>`)
* **설명**: `EventSource`(SSE) 연결을 통해 라운지 입장 및 실시간 이벤트를 수신합니다. `connection`은 클라이언트가 만든 20~80자 토큰(영문·숫자·`_`·`-`)이며, 이미 사용 중인 토큰이면 `409`입니다. 보낼 이벤트가 없으면 약 5초마다 heartbeat 주석(`: heartbeat`)을 보냅니다. 첫 메시지에 `retry: 2000`을 담아 끊기면 2초 뒤 재연결합니다.
* **SSE 수신 이벤트 목록 (`text/event-stream`)**:
  | 이벤트명 (`event:`) | 발생 시점 | 데이터 (`data:`) 주요 필드 |
  | :--- | :--- | :--- |
  | **`snapshot`** | 연결 직후 1회 (재연결 시 다시 전송) | `room`, `messages`(최근 100건), `participants`, `playlists`(공통 응답 객체 + `collect_state`), `self`(내 `member_id`) |
  | **`presence`** | 입/퇴장, 닉네임 변경, 청취 목록 변경 시 | `room`, `participants`(`member_id`, `nickname`, `listening`: 재생 중인 플레이리스트 ID 배열), `count` |
  | **`message`** | 라운지에 새 채팅 메시지 등록 시 | `room`, `message`(`id`, `member_id`, `user`, `text`, `created_at`) |
  | **`playlists_changed`** | 플레이리스트 공유·수정·삭제, 좋아요, 프로필 수정, 회원 탈퇴 시 | `room` (클라이언트가 목록을 재조회하도록 알림) |
  | **`playlist_rooms_changed`** | 함께 듣기 방 개설·종료 시 | `room`, `room_id`, (개설 시) `title` |
  | **`closed`** | 로그아웃, 명시적 퇴장, 연결 종료 시 | `{}` |
* 같은 계정의 여러 탭은 라운지별 참여자 한 명으로 집계합니다.

##### ② 채팅 내역 조회·메시지 전송 (`GET`, `POST /api/rooms/<room>/messages`)
* **`GET` Response (`200 OK`)**: 최근 100건을 오래된 순으로 담은 메시지 배열
* **`POST` Request Body**
  ```json
  {
    "text": "이 노래 진짜 좋다..!"
  }
  ```
  * 1~300자. 이 라운지에 SSE로 연결된 상태여야 하며 아니면 `409`
* **`POST` Response (`201 Created`)**
  ```json
  {
    "id": 12,
    "member_id": "9f86d081884c7d659a2feaa0",
    "user": "지민",
    "text": "이 노래 진짜 좋다..!",
    "created_at": "2026-11-10T12:00:00.000000+00:00"
  }
  ```
  * 저장 후 라운지별 최신 100건을 넘는 메시지는 삭제하고, 라운지에 `message` 이벤트를 보냅니다.

##### ③ 청취 중인 플레이리스트 알림 (`POST /api/rooms/<room>/listening`)
* **설명**: NOW LISTENING 표시용으로, 이 연결에서 지금 재생 중인 플레이리스트를 서버에 알립니다. 값이 바뀌면 라운지에 `presence`를 보냅니다.
* **Request Body**: `{"connection": "<토큰>", "playlist_id": 9}` (재생을 멈추면 `playlist_id: null`)
  * `playlist_id`는 이 라운지에 공유된 목록이어야 합니다(아니면 `400`).
* **Response (`200 OK`)**: `{"ok": true}` / 연결이 끊겼으면 `409`

##### ④ 라운지 퇴장 (`POST /api/rooms/<room>/leave`)
* **Request Body**: `{"connection": "<토큰>"}`
* **Response (`200 OK`)**: `{"ok": true}` (해당 연결을 닫고 `closed` 이벤트를 보냄)

---

#### 8) AI 노래 추천 API (`recommend_service.py`)

##### ① 추천 요청 (`POST /api/rooms/<room>/ai-recommend`)
* **설명**: 내 플레이리스트와 좋아요한 플레이리스트를 기준으로 곡을 추천합니다. 결과는 **요청자에게만** 응답하며 저장하거나 라운지에 보내지 않습니다. 입장한 라운지의 장르·공유 목록·채팅은 사용하지 않습니다.
* **Request Body**: `{"request": "비 오는 날 듣기 좋은 노래"}` (선택, 100자 이하)
  * 비우면 **비슷한 곡 추천**(`mode: "related"`): 같은 플레이리스트에 함께 담긴 곡 기반. 함께 담긴 곡이 없으면 AI 추천으로 넘어갑니다.
  * 적으면 **AI 추천**(`mode: "request"`): Ollama가 요청과 기준 곡을 참고해 제안
* **Response (`200 OK`)**
  ```json
  {
    "mode": "request",
    "recommendations": [
      {
        "title": "Through the Night",
        "artist": "IU",
        "reasons": ["AI 추천"],
        "verified": true,
        "video_id": "BzYnNdJhZQw",
        "url": "https://www.youtube.com/watch?v=BzYnNdJhZQw",
        "duration": 0,
        "playable": true
      },
      {
        "title": "Rain",
        "artist": "Taeyeon",
        "reasons": ["AI 추천"],
        "verified": true,
        "video_id": null,
        "url": null,
        "duration": 0,
        "playable": false,
        "search_url": "https://www.youtube.com/results?search_query=..."
      }
    ],
    "stats": { "proposed": 8, "checked": 8, "dropped": 1, "replaced": 0, "unavailable": false, "unplayable": 3 },
    "context": {
      "request": "비 오는 날 듣기 좋은 노래",
      "seeds": [ { "video_id": "...", "title": "...", "why": "..." } ]
    }
  }
  ```
  * 모든 곡은 iTunes Search API로 실존이 확인된 곡이며, 곡 이름은 카탈로그 표기입니다. 등록된 영상이 있는 곡(`playable: true`)이 먼저 나옵니다.
  * `stats` 필드는 모드에 따라 다릅니다(`related`: `candidates`, `checked`, `dropped`, `unavailable`).
* **오류**: `400`(요청 100자 초과), `429`(사용자당 5초 간격 또는 서버 동시 2건 초과), `503`(Ollama 연결 불가·모델 미준비·iTunes 연결 불가), `504`(AI 응답 시간 초과), `502`(AI 응답 해석 실패 등)
