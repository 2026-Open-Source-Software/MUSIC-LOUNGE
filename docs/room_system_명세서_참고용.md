# MUSIC-LOUNGE 플레이리스트 함께 듣기 방(Room) 백엔드 아키텍처 및 API 명세서

본 문서는 MUSIC-LOUNGE 프로젝트에 새롭게 추가된 **플레이리스트 함께 듣기 방(Playlist Room)** 기능의 데이터베이스 설계, 백엔드 서버 로직, REST API 및 실시간 SSE 이벤트 규격을 정리한 문서입니다.

---

## 1. 아키텍처 및 동작 원리

### (1) 시스템 계층 구조
1. **장르 라운지 (Lounge):** 기존 대분류 공간 (예: `ballad`, `hiphop`, `rnb`, `indie`).
2. **플레이리스트 (Playlist):** 사용자가 유튜브 링크 기반으로 생성하여 라운지에 공유한 곡 목록.
3. **함께 듣기 방 (Playlist Room):** 라운지에 공유된 플레이리스트를 기반으로 개설되는 실시간 동시 청취 및 전용 소통 공간.

### (2) 핵심 동작 메커니즘
- **호스트 주도형 재생 동기화:** 방을 개설한 사용자가 호스트(Host/DJ)가 되며, 재생/일시정지/구간이동/곡변경 권한을 독점합니다.
- **경과 시간 보정 (Time Drift Compensation):** 서버는 무거운 음원 바이너리를 스트리밍하지 않고, `synced_at`(서버 기준 시각)과 `current_position_sec`(기준 재생 초) 메타데이터를 관리합니다. 클라이언트가 접속하거나 상태를 조회할 때 `현재 시각 - synced_at`의 경과 초를 더해 정확한 재생 초를 산출합니다.
- **채팅 채널의 완전 분리:** 기존 라운지 전체 채팅(`messages`)과 별도로, 방 내부 전용 채팅 테이블(`room_messages`)과 독립 SSE 이벤트를 통해 방 참여자들만의 실시간 대화를 지원합니다.

---

## 2. 데이터베이스 스키마 변경 및 추가 명세

### (1) 플레이리스트 함께 듣기 방 (`playlist_rooms`)
방의 메타데이터와 실시간 재생 상태를 영구/준영구 보관합니다.

| 컬럼명 | 데이터 타입 | 제약 조건 | 기본값 | 설명 |
| :--- | :--- | :--- | :--- | :--- |
| `id` | INT | PRIMARY KEY AUTO_INCREMENT | 자동 증가 | 방 고유 식별 번호 |
| `lounge_room` | VARCHAR(64) | NOT NULL, FK -> lounges(room) ON DELETE CASCADE | - | 방이 개설된 장르 라운지 코드 (`hiphop` 등) |
| `playlist_id` | INT | NOT NULL, FK -> playlists(id) ON DELETE CASCADE | - | 재생 대상 플레이리스트 ID |
| `host_id` | INT | NOT NULL, FK -> users(id) ON DELETE CASCADE | - | 방 호스트(개설자)의 회원 번호 (`users.id`) |
| `title` | VARCHAR(100) | NOT NULL | - | 방 표시 제목 (미지정 시 `"{닉네임}님의 함께 듣기 방"`) |
| `status` | VARCHAR(16) | NOT NULL, CHECK (status IN ('ACTIVE', 'PAUSED', 'CLOSED')) | 'ACTIVE' | 방 활성화 상태 |
| `current_track_index` | INT | NOT NULL | 0 | 현재 재생 중인 곡의 인덱스 (0부터 시작) |
| `current_video_id` | VARCHAR(32) | NULL | NULL | 현재 재생 중인 곡의 유튜브 Video ID |
| `current_position_sec`| DOUBLE | NOT NULL | 0.0 | 마지막 기준 재생 위치 (초 단위) |
| `is_playing` | TINYINT(1) | NOT NULL, CHECK (is_playing IN (0, 1)) | 1 | 1: 재생 중, 0: 일시 정지 (방 생성 시에는 0으로 저장) |
| `synced_at` | VARCHAR(64) | NOT NULL | - | 마지막 상태 변경 UTC ISO-8601 타임스탬프 |
| `created_at` | DATETIME | NOT NULL | CURRENT_TIMESTAMP | 방 생성 일시 |
| `updated_at` | DATETIME | NOT NULL, ON UPDATE CURRENT_TIMESTAMP | CURRENT_TIMESTAMP | 최종 상태 수정 일시 (행이 바뀔 때 MySQL이 자동 갱신) |

### (2) 방 내부 전용 채팅 (`room_messages`)
방 참여자 간에 오가는 실시간 대화 내역을 격리 보관합니다.

| 컬럼명 | 데이터 타입 | 제약 조건 | 설명 |
| :--- | :--- | :--- | :--- |
| `id` | INT | PRIMARY KEY AUTO_INCREMENT | 메시지 고유 번호 |
| `room_id` | INT | NOT NULL, FK -> playlist_rooms(id) ON DELETE CASCADE | 소속 방 번호 |
| `user_id` | VARCHAR(64) | NOT NULL | 작성자 로그인 아이디 (`users.user_id`) |
| `nickname` | VARCHAR(64) | NOT NULL | 메시지 작성 시점의 닉네임 |
| `text` | VARCHAR(500) | NOT NULL (1~300자) | 채팅 본문 내용 |
| `created_at` | VARCHAR(64) | NOT NULL | 작성 시각 (UTC ISO-8601) |

### (3) 추가 인덱스 및 자동 갱신
두 테이블 모두 [`db/init.sql`](../db/init.sql)에 정의되어 있습니다(MySQL 8.0, InnoDB, `utf8mb4`).

- **인덱스:**
  - `idx_playlist_rooms_lounge`: `playlist_rooms(lounge_room, status)` — 라운지별 활성 방 목록 고속 조회
  - `idx_playlist_rooms_host`: `playlist_rooms(host_id)` — 호스트별 개설 방 조회
  - `idx_room_messages_room_id`: `room_messages(room_id, id)` — 방 내부 최근 채팅 100건 고속 조회
- **자동 갱신:** 별도 트리거 없이 `updated_at` 컬럼의 `ON UPDATE CURRENT_TIMESTAMP`로 행 수정 시각을 갱신합니다.
- **동시성:** 재생 제어(`/control`)와 방 종료(`DELETE`)는 `SELECT ... FOR UPDATE`로 방 행을 잠근 뒤 호스트 여부를 확인하고 갱신합니다.

---

## 3. 백엔드 REST API 및 실시간 통신 명세

### 3.1. 라운지 내 방 목록 조회 및 방 생성
#### ① 라운지 내 활성 방 목록 조회
- **Method & Path:** `GET /api/rooms/<room>/playlist-rooms`
- **설명:** 해당 장르 라운지에서 현재 개설되어 음악을 재생 중인 활성(`status != 'CLOSED'`) 방 목록을 최신순으로 조회합니다.
- **Response (200 OK):**
```json
{
  "success": true,
  "data": [
    {
      "room_id": 1,
      "title": "DJ 지민의 새벽 힙합방",
      "lounge_room": "hiphop",
      "playlist_id": 10,
      "playlist_title": "Good Vibes Only",
      "host": {
        "user_pk": 1,
        "user_id": "jimin01",
        "nickname": "지민",
        "member_id": "9f86d081884c7d659a2feaa0"
      },
      "current_track": {
        "title": "SUN GOES DOWN",
        "artist": "Khalid",
        "video_id": "ba7mB8oueCY",
        "duration": 185
      },
      "is_playing": true,
      "status": "ACTIVE",
      "participant_count": 5,
      "created_at": "2026-11-13 06:00:00"
    }
  ]
}
```

#### ② 플레이리스트 기반 방 개설 (호스트)
- **Method & Path:** `POST /api/rooms/<room>/playlist-rooms`
- **Request Body (JSON):**
```json
{
  "playlist_id": 10,
  "title": "DJ 지민의 새벽 힙합방"
}
```
- **Response (201 Created):**
```json
{
  "success": true,
  "data": {
    "room_id": 1,
    "title": "DJ 지민의 새벽 힙합방",
    "playlist_id": 10,
    "is_host": true
  }
}
```
- **실시간 연동:** 개설 즉시 해당 장르 라운지 SSE 스트림에 `playlist_room_created` 이벤트(`{"room": "hiphop", "room_id": 1, "title": "..."}`)를 브로드캐스트합니다.

---

### 3.2. 방 입장, 상세 정보, 대기열 및 참여자 조회
#### ① 방 상세 정보 및 대기열/참여자 조회
- **Method & Path:** `GET /api/playlist-rooms/<int:room_id>`
- **설명:** 방에 입장했을 때 현재 재생 중인 곡, 재생 시간(서버 경과 시간 보정값), 재생 예정 목록, 전체 곡 수, 참여자 목록 및 인원 수를 조회합니다.
- **Response (200 OK):**
```json
{
  "success": true,
  "data": {
    "room_id": 1,
    "title": "DJ 지민의 새벽 힙합방",
    "lounge_room": "hiphop",
    "playlist_id": 10,
    "playlist_title": "Good Vibes Only",
    "is_host": false,
    "host": {
      "user_pk": 1,
      "user_id": "jimin01",
      "nickname": "지민",
      "member_id": "9f86d081884c7d659a2feaa0"
    },
    "playback": {
      "current_track_index": 0,
      "current_track": {
        "title": "SUN GOES DOWN",
        "artist": "Khalid",
        "video_id": "ba7mB8oueCY",
        "duration": 185
      },
      "current_position_sec": 42.5,
      "is_playing": true,
      "synced_at": "2026-11-13T06:10:00+00:00"
    },
    "upcoming_tracks": [
      {
        "title": "STARGAZING",
        "artist": "Travis Scott",
        "video_id": "vid002",
        "duration": 270
      },
      {
        "title": "SICKO MODE",
        "artist": "Travis Scott",
        "video_id": "vid003",
        "duration": 312
      }
    ],
    "all_tracks_count": 12,
    "participant_count": 3,
    "participants": [
      {"member_id": "9f86d081...", "nickname": "지민", "user_id": "jimin01"},
      {"member_id": "a3b2c1d0...", "nickname": "도윤", "user_id": "doyoon02"},
      {"member_id": "e5f6g7h8...", "nickname": "서연", "user_id": "seoyeon03"}
    ]
  }
}
```

---

### 3.3. 호스트 전용 재생 제어 API
호스트 권한 검증(`session['user_pk'] == room['host_id']`)을 수행하며, 비인가 사용자의 요청은 `403 Forbidden`을 반환합니다.

#### ① 재생 제어 (일시정지, 재개, 탐색, 곡 변경, 다음/이전 곡)
- **Method & Path:** `POST /api/playlist-rooms/<int:room_id>/control`
- **Request Body (JSON):**
  - **재생 재개:** `{"action": "play", "position_sec": 45.0}`
  - **일시 정지:** `{"action": "pause", "position_sec": 45.0}`
  - **구간 이동 (Seek):** `{"action": "seek", "position_sec": 90.0}`
  - **특정 곡 변경:** `{"action": "change_track", "track_index": 2}`
  - **다음 곡 / 이전 곡:** `{"action": "next_track"}` 또는 `{"action": "prev_track"}`
- **동작:** DB 상태 즉시 업데이트 및 해당 방의 모든 접속자에게 `room_sync` SSE 이벤트 브로드캐스트.
- **Response (200 OK):**
```json
{
  "success": true,
  "data": {
    "room_id": 1,
    "action": "play",
    "current_track_index": 0,
    "current_track": {
      "title": "SUN GOES DOWN",
      "artist": "Khalid",
      "video_id": "ba7mB8oueCY",
      "duration": 185
    },
    "current_position_sec": 45.0,
    "is_playing": true,
    "synced_at": "2026-11-13T06:15:00+00:00",
    "upcoming_tracks": [ ... ]
  }
}
```

#### ② 방 종료
- **Method & Path:** `DELETE /api/playlist-rooms/<int:room_id>`
- **설명:** 호스트가 방을 닫습니다. `status = 'CLOSED'` 처리 후 접속자들에게 `room_closed` 이벤트를 푸시합니다.
- **Response (200 OK):** `{"success": true, "message": "방이 성공적으로 종료되었습니다."}`

---

### 3.4. 방 내부 전용 채팅 API
#### ① 방 채팅 내역 조회
- **Method & Path:** `GET /api/playlist-rooms/<int:room_id>/messages`
- **설명:** 해당 방의 최근 채팅 내역 최대 100건을 과거→최신 순으로 반환합니다.
- **Response (200 OK):**
```json
[
  {
    "id": 1,
    "member_id": "a3b2c1d0...",
    "user": "도윤",
    "text": "안녕하세요!",
    "created_at": "2026-11-13T06:11:00+00:00"
  }
]
```

#### ② 방 채팅 전송
- **Method & Path:** `POST /api/playlist-rooms/<int:room_id>/messages`
- **Request Body (JSON):** `{"text": "방 안에서만 공유되는 메시지입니다."}` (1~300자)
- **동작:** `room_messages` 테이블 저장 및 방 접속자들에게 `room_message` SSE 이벤트 푸시.
- **Response (201 Created):**
```json
{
  "id": 2,
  "room_id": 1,
  "member_id": "a3b2c1d0...",
  "user": "도윤",
  "text": "방 안에서만 공유되는 메시지입니다.",
  "created_at": "2026-11-13T06:12:00+00:00"
}
```

---

### 3.5. 방 실시간 이벤트 스트림 (SSE) 및 퇴장
#### ① 방 전용 SSE 스트림 구독
- **Method & Path:** `GET /api/playlist-rooms/<int:room_id>/events?connection=<20~80자_토큰>`
- **이벤트 목록:**
  1. `room_snapshot`: 방 입장 직후 1회 전송 (`room_id`, `title`, `playlist_title`, `playback`, `upcoming_tracks`, `participants`, `messages`(최근 대화 100건), `self`)
  2. `room_sync`: 호스트의 제어로 재생/정지/탐색/곡변경 시 방 전체 브로드캐스트
  3. `room_message`: 방 내부 신규 채팅 발생 시 브로드캐스트
  4. `room_presence`: 참여자 입/퇴장 시 인원수(`count`) 및 목록(`participants`) 갱신 (다중 탭 중복 제거)
  5. `room_closed`: 호스트가 방을 종료했을 때 전송 (`{"room_id": 1}`)
  6. `closed`: 연결 종료 시 전송 (`{}`)

#### ② 방 명시적 퇴장
- **Method & Path:** `POST /api/playlist-rooms/<int:room_id>/leave`
- **Request Body (JSON):** `{"connection": "<토큰>"}`
- **Response (200 OK):** `{"ok": true}` (방 참여자 목록에서 즉시 연결 해제 및 `room_presence` 브로드캐스트)