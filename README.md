# MUSIC LOUNGE

장르별 라운지에서 YouTube 플레이리스트를 공유하고 실시간으로 대화하는 웹 앱입니다. Flask와 MySQL 8.0을 사용하며, 음악은 **YouTube 공식 임베드 플레이어(IFrame Player API)** 로 재생합니다. 서버는 음원을 내려받거나 저장하지 않습니다([저작권과 콘텐츠 정책](#저작권과-콘텐츠-정책)).

- 원본 프로젝트: [2026-Open-Source-Software/MUSIC-LOUNGE](https://github.com/2026-Open-Source-Software/MUSIC-LOUNGE)

## 주요 기능

- **계정과 보관함**: 로그인·회원가입, 프로필 수정, 플레이리스트 생성·수정·삭제, 여러 라운지에 공유
- **장르별 라운지**: 기본 발라드·R&B·힙합·인디 라운지, DB의 라운지 정보 조회, 공유 목록과 좋아요
- **실시간 소통**: SSE 기반 메인 라운지 채팅·참여자·공유 목록 변경 알림, 계정별 참여 인원 표시, 한국 시간 기준 채팅 날짜 구분선
- **YouTube 가져오기·재생**: 공식 oEmbed로 공개 영상·재생목록의 곡 정보 가져오기, 공식 IFrame 플레이어로 재생(외부 재생이 막힌 영상은 제외)
- **현재 재생 UI**: NOW LISTENING에서 선택한 플레이리스트 표시, 재생·일시정지, 재생 위치 이동, 세로 슬라이더로 음량 조절. 청취자 목록과 개별 라운지 채팅은 UI만 구성
- **함께 듣기 방**: 라운지에서 플레이리스트로 방을 열면 방장의 재생·일시정지·곡 넘김이 모든 참여자의 YouTube 플레이어에 실시간으로 맞춰짐. 참여자 목록과 방 채팅 ([함께 듣기 방](#함께-듣기-방))
- **AI 노래 추천**: 내 플레이리스트 기반 비슷한 곡 추천, Ollama 기반 분위기 추천. 실존하는 곡만 표시하고 결과는 요청한 사람에게만 보임 ([AI 노래 추천](#ai-노래-추천))
- **플레이리스트 찾기·수집**: 노래 제목이나 가수로 곡을 골라 그 곡들이 담긴 플레이리스트를 찾고, 마음에 드는 목록을 내 계정에 수집 ([플레이리스트 찾기·수집](#플레이리스트-찾기수집))

프론트엔드는 Jinja 템플릿, 일반 JavaScript ES modules, CSS로 구성합니다. 별도의 Node.js 빌드 과정은 없습니다.

## 빠른 실행: Docker Compose

Docker와 Docker Compose를 사용할 수 있는 환경에서 실행합니다.

```sh
git clone https://github.com/2026-Open-Source-Software/MUSIC-LOUNGE.git
cd MUSIC-LOUNGE
cp .env.example .env   # SECRET_KEY와 MySQL 비밀번호를 원하는 값으로 바꿉니다
docker compose up --build -d
```

`.env`에 `SECRET_KEY`, `MYSQL_ROOT_PASSWORD`, `MYSQL_USER`, `MYSQL_PASSWORD`가 없으면 Compose가 실행을 거부합니다. `.env`는 Git에 올리지 않습니다.

MySQL 볼륨이 비어 있는 첫 실행에서 `db/init.sql`이 자동으로 적용되어 테이블 7개·트리거·기본 라운지 4개가 만들어집니다. `web`은 `db`의 healthcheck가 통과한 뒤 시작합니다.

처음 실행하면 `ollama-pull`이 AI 모델(`gemma4`, 약 6.6GB)을 내려받습니다. 다운로드가 끝나기 전에도 사이트와 "비슷한 곡 추천"은 사용할 수 있고, 분위기 추천만 완료 후 동작합니다. 진행 상황은 `docker compose logs -f ollama-pull`로 확인합니다.

| 화면·서비스 | 주소 |
| --- | --- |
| 메인 | http://localhost:8000/ |
| 로그인 | http://localhost:8000/login |
| 회원가입 | http://localhost:8000/signup |
| 마이페이지 | http://localhost:8000/mypage |

```sh
docker compose ps
docker compose logs -f web
docker compose down
```

`docker compose down` 후에도 DB 볼륨은 유지됩니다. `docker compose down -v`는 계정·플레이리스트·채팅이 담긴 `mysql_data` 볼륨을 삭제하므로 데이터 초기화가 필요한 경우에만 사용하세요.

### 컨테이너 구조

```mermaid
flowchart LR
    Browser[브라우저] -->|localhost:8000| Web[web · Flask :5000]
    Browser -->|IFrame Player API · 영상 재생| YouTube[YouTube]
    Web -->|oEmbed · 제목·채널명만| YouTube
    Web -->|PyMySQL · 커넥션 풀 · db:3306| DB[db · MySQL 8.0]
    Init[db/init.sql] -->|첫 실행 시 자동 적용| DB
    DB --- Volume[(mysql_data 볼륨)]
    Web -->|HTTP · ollama:11434| Ollama[ollama · AI 모델]
    Pull[ollama-pull · 최초 모델 다운로드] -->|ollama pull| Ollama
    Ollama --- Models[(ollama_models 볼륨)]
```

| Compose 서비스 | 컨테이너명 | 역할 | 호스트 포트 | 마운트 |
| --- | --- | --- | --- | --- |
| `web` | `music-lounge-app` | 화면, 인증, REST API, SSE, MySQL 접근, oEmbed 곡 정보 조회 | `8000 → 5000` | 프로젝트 `.:/app` |
| `db` | `music-lounge-db` | MySQL 8.0 서버(`utf8mb4`). `mysqladmin ping`으로 준비 확인 | `DB_EXTERNAL_PORT → 3306` (`.env.example` 기준 3306, 미설정 시 3307) | `mysql_data:/var/lib/mysql`, `./db/init.sql` (읽기 전용) |
| `ollama` | `music-lounge-ollama` | AI 노래 추천의 분위기 추천에 쓰는 로컬 LLM 서버 | 없음 (내부망 `ollama:11434`) | `ollama_models:/root/.ollama` |
| `ollama-pull` | `music-lounge-ollama-pull` | `ollama`가 준비되면 모델을 내려받고 종료. 이미 받은 모델은 다시 받지 않음 | 없음 | 없음 |

- `web`은 `db`가 healthy가 될 때까지 기다리고, `ollama`는 시작만 기다립니다. `ollama-pull`은 `ollama`의 healthcheck를 기다립니다.
- `db/init.sql`은 **볼륨이 비어 있을 때 한 번만** 적용됩니다. 스키마를 바꾼 뒤에는 기존 볼륨에 직접 적용하거나 `docker compose down -v`로 초기화해야 합니다.
- `db` 포트가 호스트에 열려 있으므로 로컬 실행·테스트나 DB 클라이언트에서 접속할 수 있습니다. 음원 파일은 어디에도 저장하지 않습니다.

## 로컬 개발 실행

Docker 없이 웹 앱을 직접 실행할 때도 MySQL은 필요합니다. Compose의 `db`만 띄워 쓰는 것이 가장 간단합니다. Dockerfile의 Python 버전은 3.11입니다.

```sh
cp .env.example .env            # 이미 있으면 생략
docker compose up -d --wait db  # MySQL만 실행
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

`storage.py`가 python-dotenv로 프로젝트의 `.env`를 읽으므로 따로 `export`할 필요가 없습니다(이미 설정된 환경 변수가 우선). `.env.example`의 `DB_HOST=127.0.0.1`, `DB_PORT=3306`은 `DB_EXTERNAL_PORT=3306`으로 열린 Compose `db`를 가리킵니다. 앱은 시작할 때 MySQL 접속과 필수 테이블 7개를 확인하며, 테이블이 없으면 `db/init.sql`을 먼저 적용하라는 오류로 종료합니다.

Windows PowerShell에서는 `python -m venv .venv`로 생성한 뒤 `.\.venv\Scripts\Activate.ps1`로 활성화하고 `python app.py`를 실행합니다.

직접 실행한 웹 앱은 http://localhost:5000/ 에서 열립니다. macOS는 AirPlay 수신기가 5000번 포트를 쓰는 경우가 많으니, 사용 중이면 다른 포트로 실행합니다(Compose `web`이 떠 있다면 8000번도 피하세요).

```sh
python -m flask --app app run --host 127.0.0.1 --port 8001 --debug
```

HTML 파일을 직접 열거나 Live Server로 실행하면 Flask API와 템플릿이 동작하지 않습니다. 디버그 모드가 꺼져 있으면 Python·템플릿 변경 후 서버를 재시작하세요. CSS·JavaScript 변경이 보이지 않으면 브라우저를 강력 새로고침합니다.

### 환경 변수

`.env.example`을 복사해 사용합니다. Compose는 `MYSQL_*` 값으로 MySQL 계정을 만들고 `web`에 `DB_*` 값을 넘기며, 로컬 실행은 `.env`의 `DB_*` 값을 직접 읽습니다.

| 변수 | 기본값 | 설명 |
| --- | --- | --- |
| `SECRET_KEY` | 로컬: 시작 시 임의 생성 / Compose: 필수 | 로그인 세션 서명 키. 재시작 후 세션을 유지하려면 고정된 비밀 값 설정 |
| `FLASK_DEBUG` | 미설정 (Compose `1`) | `python app.py` 실행 시 `1`이면 디버그 모드 |
| `TZ` | `Asia/Seoul` (Compose) | 컨테이너 시간대 |
| `MYSQL_ROOT_PASSWORD` | Compose 필수 | MySQL root 비밀번호 |
| `MYSQL_DATABASE` | `music_lounge` | Compose가 만드는 DB 이름 |
| `MYSQL_USER`, `MYSQL_PASSWORD` | Compose 필수 | Compose가 만드는 앱 계정 |
| `DB_EXTERNAL_PORT` | `3307` | `db` 컨테이너를 호스트에 여는 포트 (`.env.example`은 3306) |
| `DB_HOST` | `127.0.0.1` | 앱이 접속할 MySQL 주소 (Compose `web`은 `db`) |
| `DB_PORT` | `3307` | 앱이 접속할 MySQL 포트 (Compose `web`은 3306) |
| `DB_NAME` | `music_lounge` | 앱이 사용할 DB 이름 |
| `DB_USER`, `DB_PASSWORD` | `lounge_user`, 빈 값 | 앱이 사용할 MySQL 계정 |
| `DB_POOL_MIN`, `DB_POOL_MAX` | `2`, `20` | DBUtils 커넥션 풀의 최소 유지·최대 연결 수 |
| `TEST_DB_NAME` | `music_lounge_test` | 자동화 테스트가 사용할 DB 이름 |

`DB_PORT` 기본값(3307)과 `.env.example`의 값(3306)이 다르니, `.env`를 쓰지 않을 때는 `DB_EXTERNAL_PORT`와 `DB_PORT`를 같은 값으로 맞추세요.

## 사용 방법

1. 처음이면 **회원가입** 화면에서 닉네임·아이디·비밀번호(확인 포함)를 입력해 계정을 만들고(아이디는 입력하는 동안 사용 가능 여부를 바로 알려줍니다), 이후에는 **로그인** 화면에서 아이디·비밀번호만 입력합니다. 아이디는 영문·숫자·밑줄 4~20자, 닉네임은 2~20자입니다. 라운지 카드를 누르다 로그인 화면으로 왔다면 로그인 후 그 라운지로 바로 들어갑니다.
2. 마이페이지 우측 상단의 **+ 플레이리스트 만들기** 버튼을 눌러 플레이리스트 이름·기본 장르·YouTube 링크를 저장합니다. 편집창의 **곡 정보 가져오기**로 공개 영상이나 재생목록의 제목·채널·길이를 가져올 수 있습니다.
3. 공유 설정에서 라운지를 선택합니다. 하나의 목록을 여러 라운지에 공유할 수 있습니다.
4. 라운지에서 참여자의 공유 목록을 선택해 전체 재생 또는 곡별 재생을 사용하고 채팅에 참여합니다.
5. 공유 해제는 보관함 원본을 유지합니다. 플레이리스트 삭제는 모든 라운지의 공유 목록에서도 제거합니다.

재생 중에는 NOW LISTENING의 진행 바로 재생 위치를 이동하고, 스피커 아이콘을 눌러 세로 음량바를 조절할 수 있습니다. 메인 채팅은 한국 시간 기준으로 날짜가 바뀐 뒤 첫 메시지 위에 새 날짜와 요일을 표시합니다.

한 줄에 한 동영상 링크를 입력하며, 플레이리스트당 최대 100곡을 저장합니다. 곡 제목을 지정할 수도 있습니다.

```text
https://www.youtube.com/watch?v=M7lc1UVf-VE
곡 이름 | https://youtu.be/M7lc1UVf-VE
```

`watch`, `youtu.be`, `shorts`, `live`, `embed`, `music.youtube.com` 링크를 검증해 표준 영상 URL과 ID로 저장합니다. 곡 정보 가져오기는 HTTPS 링크를 받습니다. 이전 데이터의 텍스트 곡명은 보존하지만, 재생에는 영상 정보가 필요합니다. 라운지의 기본 샘플 목록은 예시 데이터입니다.

### 추가 개발 중인 기능

**청취자 목록 UI**: NOW LISTENING의 사람 아이콘 버튼을 누르면 청취자 목록 영역이 펼쳐집니다. 실제 청취 인원과 목록은 아직 연결하지 않아 인원은 `—`로 표시하고 목록은 비워둡니다.

**개별 라운지 채팅 UI**: 폴더 형태의 탭으로 메인 라운지와 개별 라운지 화면을 전환합니다. 개별 라운지에는 선택한 플레이리스트 이름과 메인 라운지와 같은 스타일의 입력창·전송 버튼을 표시합니다. 같은 플레이리스트를 듣는 사람끼리 대화하는 공간을 위한 UI이며, 개별 라운지 생성·메시지 전송·실시간 수신은 아직 연결하지 않았습니다. 기존 메인 라운지 채팅은 계속 동작합니다.

### 함께 듣기 방

라운지 가운데 **함께 듣기 방** 영역에서 사용합니다.

1. 위에서 플레이리스트를 선택하고 **선택한 목록으로 방 만들기**를 누릅니다. 내 플레이리스트나 이 라운지에 공유된 플레이리스트만 쓸 수 있습니다.
2. 같은 라운지의 다른 사람에게 방 목록이 실시간으로 나타나고, **입장**을 누르면 방 화면이 열립니다.
3. 처음에는 **▶ 참여하고 듣기**를 한 번 눌러야 합니다(브라우저 자동재생 정책).
4. 방장의 재생·일시정지·이전/다음 곡은 모든 참여자에게 반영됩니다. 참여자는 재생을 조작할 수 없고 방장을 따라갑니다. 방장이 방을 종료하면 참여자에게 안내 후 방이 닫힙니다.

**동기화 방식.** 서버는 영상 파일을 다루지 않고 "마지막 조작 시점의 재생 위치(`current_position_sec`)와 그 시각(`synced_at`)"만 저장해 SSE로 중계합니다.

- 각 브라우저는 `예상 위치 = 위치 + (서버 기준 현재 시각 − synced_at)`(재생 중일 때만)을 계산합니다. 사용자 PC 시계가 틀려도 되도록, 응답의 `server_time`으로 서버와의 시계 차이를 보정합니다.
- 2초마다 실제 위치와 예상 위치를 비교해 1.5초 넘게 어긋나면 맞춥니다. 참여자는 예상 위치로 이동하고, 방장은 자기 실제 위치(버퍼링으로 밀렸거나 플레이어에서 직접 탐색한 위치)를 서버에 보내 모두를 다시 맞춥니다.
- 서버가 보낸 상태를 적용하는 직후 1.2초 동안은 방장의 플레이어 이벤트를 다시 보내지 않아, 이벤트가 서로 되돌아오며 반복되지 않게 합니다.
- 곡이 끝나면 방장의 플레이어가 다음 곡을 요청하고, 영상 정보가 없는 곡과 외부 재생이 막힌 영상은 건너뜁니다.
- 아무도 없는 채로 10분 넘게 조작이 없던 방은 목록을 불러올 때 자동으로 닫힙니다.

### 플레이리스트 찾기·수집

메인 화면의 **Find your perfect mix.** 영역에서 사용합니다. 로그인 없이 검색할 수 있고, 수집은 로그인이 필요합니다.

1. 입력칸에 노래 제목이나 가수를 쉼표로 구분해 최대 3개 입력하고 **검색**을 누릅니다(예: `밤편지, 아이유, Hype Boy`).
2. 검색어마다 DB의 플레이리스트에 담긴 곡 중 제목이나 가수에 검색어가 포함된 곡이 나옵니다(최대 10곡). 원하는 곡을 1~3개 선택합니다.
3. **플레이리스트 찾기**를 누르면 선택한 곡이 모두 담긴 플레이리스트를 좋아요 순으로 보여줍니다(최대 30개). 카드에는 작성자 닉네임, 곡 수, 좋아요 수가 표시되고 **상세보기**로 전체 곡을 확인합니다.
4. **수집하기**를 누르면 그 플레이리스트가 마이페이지의 **수집한 플레이리스트**에 복사됩니다. 라운지의 플레이리스트 카드에서도 같은 버튼으로 수집할 수 있습니다.

- 같은 곡 여부는 YouTube 영상 ID로 판단합니다. 같은 노래라도 다른 영상을 담은 플레이리스트는 찾지 않습니다.
- 곡의 가수 정보는 YouTube 채널명으로 저장됩니다. 가수로 검색할 때 영상 제목이나 채널명에 가수 이름이 없으면 검색되지 않을 수 있습니다.
- 라운지 공유 여부와 관계없이 등록된 모든 플레이리스트를 검색합니다. 작성자는 닉네임만 표시합니다.
- **수집한 플레이리스트**는 원본 정보를 기억해 원작자 닉네임과 원본의 좋아요 수를 표시합니다. 수정과 라운지 공유는 할 수 없고 삭제만 가능합니다. 마이페이지에서는 직접 만든 플레이리스트와 구분해 보여줍니다.
- 수집한 플레이리스트는 검색 결과에서 제외하고, 같은 플레이리스트를 다시 수집하거나 내 플레이리스트를 수집할 수 없습니다. 복사본 때문에 같은 목록이 여러 번 검색되는 것을 막기 위한 규칙입니다.
- 수집 버튼은 상태에 따라 **수집하기**, **수집함 ✓**, **내 플레이리스트**, **로그인하고 수집하기**로 표시되며, 라운지의 예시 목록(`sample_data.py`)은 DB에 없어 수집할 수 없습니다.

## 저장·실시간 통신·미디어 처리

### MySQL과 SSE

스키마는 `db/init.sql` 하나로 관리합니다(InnoDB, `utf8mb4_unicode_ci`). `storage.py`는 테이블을 만들지 않고, PyMySQL·DBUtils 커넥션 풀을 관리하며 시작 시 필수 테이블 7개가 있는지 확인합니다(최대 20회 재시도). 요청마다 풀에서 연결을 빌려 성공하면 커밋하고 오류가 나면 롤백합니다.

| 테이블 | 역할 |
| --- | --- |
| `users` | 계정, 비밀번호 해시, 닉네임, 프로필, 권한·상태 |
| `lounges` | 장르별 라운지 정보 |
| `playlists` | 소유자, 제목, 곡·공유 라운지 JSON(수집한 목록은 원본 정보 `collected_from` 포함), 좋아요 수, 생성·수정 시각. 샘플 목록 ID(1~8)와 겹치지 않게 ID는 9부터 시작 |
| `playlist_likes` | 계정별 좋아요 매핑 |
| `messages` | 라운지별 최근 채팅 100개 |
| `playlist_rooms` | 함께 듣기 방: 라운지, 플레이리스트, 방장, 현재 곡 인덱스·영상 ID, 재생 위치·재생 여부·기준 시각(`synced_at`), 상태 |
| `room_messages` | 함께 듣기 방 채팅 |

좋아요 수와 목록 수정 시각은 MySQL 트리거(`trg_like_add`, `trg_like_remove`, `update_playlist_timestamp`)로 갱신합니다. 계정을 삭제하면 외래 키(`ON DELETE CASCADE`)로 그 계정의 플레이리스트·좋아요·함께 듣기 방도 삭제됩니다. 계정 정보 수정과 방 재생 제어는 `SELECT ... FOR UPDATE`로 행을 잠가 동시 수정을 막습니다. 비밀번호는 Werkzeug 해시로 저장합니다.

브라우저의 `EventSource`가 참여자·메시지·공유 변경을 SSE로 받습니다. 메시지 작성과 청취 상태 변경은 인증된 HTTP POST를 사용합니다. 같은 계정의 여러 탭은 라운지별 한 명으로 집계하며, 재연결 시 스냅샷을 받습니다. 네트워크 단절 감지에는 heartbeat 전송까지 시간이 걸릴 수 있습니다.

라운지 SSE 이벤트는 `snapshot`, `presence`, `message`, `playlists_changed`, `playlist_rooms_changed`(방 개설·종료), `closed`입니다. 함께 듣기 방 SSE 이벤트는 `room_snapshot`, `room_sync`, `room_presence`, `room_message`, `room_closed`입니다. 연결 상태는 프로세스 메모리에 있으므로 **단일 웹 프로세스**를 전제로 합니다. 다중 worker·서버에는 Redis 같은 공통 상태·pub/sub 계층이 필요합니다. 프록시를 추가하면 SSE 버퍼링을 끄고 장기 연결을 허용해야 합니다. `presence`의 참여자별 `listening` 값으로, 지금 연 플레이리스트를 재생 중인 청취자를 "NOW LISTENING" 패널(오른쪽 위 목록과 재생바 아래 줄)에 보여줍니다.

### 곡 정보와 재생

- **곡 정보**: 영상 링크는 서버가 YouTube 공식 [oEmbed](https://oembed.com/) 엔드포인트(`https://www.youtube.com/oembed`, API 키 불필요)로 제목·채널명만 조회합니다. oEmbed가 401·403·404를 돌려주는 영상(비공개, 삭제, 업로더가 외부 재생을 막은 영상)은 가져오지 않으므로 **가져온 곡은 모두 임베드 플레이어에서 재생할 수 있습니다.** 결과는 메모리에 6시간 캐시하고, 동시 가져오기는 2건입니다.
- **재생목록**: 서버는 YouTube 페이지를 읽지 않습니다. 브라우저가 공식 IFrame Player API의 `cuePlaylist`·`getPlaylist()`로 영상 ID를 읽어 `/api/import/videos`로 보내면, 서버가 영상마다 oEmbed로 확인합니다(최대 100곡, 동시 4건).
- **재생**: `static/js/youtube-player.js`가 IFrame Player API로 `youtube-nocookie.com` 플레이어를 띄웁니다. 약관에 따라 플레이어는 화면에 보이게(최소 200×200) 두고, 재생 중인 영상을 가리거나 광고를 막지 않습니다. 업로더가 외부 재생을 막은 영상(오류 101·150)은 안내 후 다음 곡으로 넘어갑니다.
- 곡 길이는 oEmbed가 제공하지 않아 `duration`이 0으로 저장되며, 재생 중에는 플레이어가 알려주는 길이를 씁니다.

## 저작권과 콘텐츠 정책

과제 피드백(YouTube 저작권 문제)을 반영해 미디어 처리 방식을 바꿨습니다.

| 이전 | 현재 |
| --- | --- |
| `ytdlp-server`가 yt-dlp로 음원을 내려받아 FFmpeg로 MP3 변환 | **삭제.** 음원·영상 데이터를 내려받지 않음 |
| 웹 서버가 MP3를 24시간 보관하고 로그인 사용자에게 전송 | **삭제.** 서버에 음원 파일이 없음 |
| YouTube 검색·Mix(관련곡)·재생목록을 yt-dlp로 스크래핑 | 공식 oEmbed·IFrame Player API만 사용, YouTube 검색은 하지 않음 |
| 미디어 서버 5001 포트가 인증 없이 외부에 열려 있음 | 서비스 자체를 제거 |

- 재생은 YouTube가 직접 하므로 **조회수와 광고 수익은 원래 업로더에게 돌아가고**, 업로더가 외부 재생을 막거나 영상을 내리면 이 사이트에서도 바로 재생되지 않습니다.
- 사이트가 저장하는 것은 영상 주소·제목·채널명(공개 메타데이터)뿐이며, 플레이어 아래에 "영상의 저작권은 각 업로더에게 있습니다"를 표시합니다.
- [YouTube API 서비스 약관](https://developers.google.com/youtube/terms/api-services-terms-of-service)과 [개발자 정책](https://developers.google.com/youtube/terms/developer-policies)을 따릅니다. 공유하는 영상은 공식 채널 등 정당한 권리자가 올린 영상을 사용해주세요.
- AI 추천의 "발매된 곡인지" 확인에는 Apple iTunes Search API를 사용합니다.

## 사용한 오픈소스

| 오픈소스 | 라이선스 | 용도 |
| --- | --- | --- |
| [Flask](https://github.com/pallets/flask) | BSD-3-Clause | 웹 서버: 화면, REST API, SSE 실시간 이벤트 |
| [Werkzeug](https://github.com/pallets/werkzeug) | BSD-3-Clause | 비밀번호 해시 (Flask 의존성) |
| [Jinja2](https://github.com/pallets/jinja) | BSD-3-Clause | HTML 템플릿 (Flask 의존성) |
| [itsdangerous](https://github.com/pallets/itsdangerous) | BSD-3-Clause | 로그인 세션 쿠키 서명 (Flask 의존성) |
| [Requests](https://github.com/psf/requests) | Apache-2.0 | iTunes·oEmbed·Ollama HTTP 호출 |
| [MySQL Community Server](https://github.com/mysql/mysql-server) | GPL-2.0 | 데이터베이스 (`mysql:8.0` 이미지) |
| [PyMySQL](https://github.com/PyMySQL/PyMySQL) | MIT | MySQL 드라이버 |
| [cryptography](https://github.com/pyca/cryptography) | Apache-2.0 · BSD-3-Clause | MySQL 8 기본 인증 방식(`caching_sha2_password`) 지원 (PyMySQL이 사용) |
| [DBUtils](https://github.com/WebwareForPython/DBUtils) | MIT | DB 커넥션 풀 |
| [python-dotenv](https://github.com/theskumar/python-dotenv) | BSD-3-Clause | 로컬 실행 시 `.env` 읽기 |
| [Ollama](https://github.com/ollama/ollama) | MIT | AI 추천용 로컬 LLM 서버 |
| [flake8](https://github.com/PyCQA/flake8) · [pip-audit](https://github.com/pypa/pip-audit) · [coverage.py](https://github.com/nedbat/coveragepy) | MIT · Apache-2.0 · Apache-2.0 | CI 린트·의존성 취약점 점검·테스트 커버리지 |

- AI 모델 `gemma4`는 가중치가 공개된 모델(Gemma 이용약관)로, OSI 기준 오픈소스 라이선스는 아닙니다.
- YouTube IFrame Player API·oEmbed, iTunes Search API는 오픈소스가 아닌 외부 서비스입니다.
- 초기 버전에서 쓰던 yt-dlp·FFmpeg는 저작권 문제로 제거했습니다([저작권과 콘텐츠 정책](#저작권과-콘텐츠-정책)).

## 폴더 구조

```text
MUSIC-LOUNGE/
├── app.py                       # 화면·인증·REST API·SSE
├── storage.py                   # MySQL 커넥션 풀·연결 관리·필수 테이블 확인
├── playlist_service.py          # 곡 검증·목록 저장·공유·좋아요
├── realtime.py                  # 메모리 기반 연결·참여자·청취 상태
├── youtube_import.py            # 링크 정규화, 공식 oEmbed로 곡 정보 조회
├── sample_data.py               # 기본 라운지·샘플 목록
├── recommend_service.py         # AI 노래 추천: DB·Ollama, iTunes로 실존 확인
├── discovery_service.py         # 플레이리스트 찾기·수집
├── db/
│   └── init.sql                 # MySQL 스키마·트리거·기본 라운지 (Compose 첫 실행 시 자동 적용)
├── tests/
│   ├── test_recommend.py        # AI 노래 추천 자동화 테스트
│   ├── test_import.py           # oEmbed 곡 정보 가져오기 테스트
│   ├── test_rooms.py            # 함께 듣기 방 권한·재생 제어·동기화 테스트
│   └── test_discovery.py        # 플레이리스트 찾기·수집 자동화 테스트
├── templates/
│   ├── index.HTML               # 메인·라운지 화면 (확장자 대문자)
│   ├── _sidebar.html            # 모든 페이지 공통 왼쪽 사이드바
│   ├── login.html
│   └── mypage.html
├── static/
│   ├── app.js                   # 라운지 화면 동작
│   ├── style.css                # 공통 스타일
│   ├── css/                     # 홈·로그인·마이페이지·공통 화면 스타일
│   ├── js/                      # API/SSE·YouTube 플레이어·가져오기·계정·플레이리스트 찾기·수집·함께 듣기 방 UI
│   └── backgrounds/             # 라운지 배경 이미지
├── docs/
│   ├── music_lounge_db_api.md   # DB/API 상세 참고 명세
│   └── room_system_명세서_참고용.md # 함께 듣기 방 설계 참고 명세
├── Dockerfile
├── docker-compose.yml
├── docker-compose.gpu.yml       # 선택: Ollama NVIDIA GPU 설정
├── requirements.txt             # 웹 앱 의존성: Flask·requests·PyMySQL·DBUtils 등
├── .env.example                 # 환경 변수 예시 (복사해서 .env로 사용, .env는 Git 제외)
├── .github/
│   ├── workflows/               # GitHub Actions CI
│   └── scripts/smoke_test.sh    # 실행 중인 서버에 HTTP 요청을 보내는 스모크 테스트
└── GIT_CONVENTION.md
```

## 주요 API

웹 앱의 미디어·계정·라운지 변경 API는 로그인이 필요합니다. 플레이리스트 찾기의 조회 API(`/api/discovery/songs`, `/api/discovery/playlists`)는 로그인 없이 사용할 수 있습니다.

| 메서드 | 경로 | 기능 |
| --- | --- | --- |
| `POST` | `/login`, `/signup`, `/logout` | 로그인, 회원가입, 로그아웃 |
| `GET` | `/api/users/check-id?user_id=` | 회원가입 아이디 사용 가능 여부 |
| `GET, PATCH, DELETE` | `/api/me` | 계정 조회·수정·탈퇴 |
| `GET` | `/api/me/likes` | 좋아요한 목록 조회 |
| `GET, POST` | `/api/me/playlists` | 내 목록 조회·생성 |
| `PATCH, DELETE` | `/api/me/playlists/<id>` | 내 목록 수정·삭제 |
| `PUT` | `/api/me/playlists/<id>/share` | `{room, enabled}` 공유 설정 |
| `POST` | `/api/playlists/cart-combine` | 전달된 제목·곡으로 목록 생성, 선택적 라운지 공유 |
| `GET` | `/api/search?q=검색어&room=장르` | 공유 목록의 제목·작성자 검색, 최대 20개 |
| `POST` | `/api/import` | `{url}` 영상 곡 정보 가져오기(oEmbed). 재생목록 링크는 `{playlist_id}`를 돌려줌 |
| `POST` | `/api/import/videos` | `{video_ids, playlist_id?}` 브라우저가 읽은 재생목록 영상들의 곡 정보(최대 100곡) |
| `GET` | `/api/rooms` | 라운지 정보·참여 인원 |
| `GET, POST` | `/api/rooms/<room>/playlists` | 라운지 목록 조회·생성 후 공유 |
| `POST` | `/api/rooms/<room>/playlists/<id>/like` | 좋아요 전환 |
| `GET, POST` | `/api/rooms/<room>/messages` | 최근 메시지 조회·전송 |
| `GET` | `/api/rooms/<room>/events?connection=<token>` | SSE 연결 |
| `POST` | `/api/rooms/<room>/listening` | `{connection, playlist_id}` 청취 목록 알림 |
| `POST` | `/api/rooms/<room>/leave` | `{connection}` 연결 퇴장 |
| `POST` | `/api/rooms/<room>/ai-recommend` | `{request?}` AI 노래 추천, 요청자에게만 응답 |
| `GET, POST` | `/api/rooms/<room>/playlist-rooms` | 라운지의 함께 듣기 방 목록 조회, `{playlist_id, title?}` 방 만들기 |
| `GET, DELETE` | `/api/playlist-rooms/<id>` | 방 상세(현재 곡·동기화 위치·대기열·참여자·`server_time`), 방장의 방 종료 |
| `POST` | `/api/playlist-rooms/<id>/control` | 방장 전용 `{action: play·pause·seek·next_track·prev_track·change_track, position_sec?, track_index?}` |
| `GET, POST` | `/api/playlist-rooms/<id>/messages` | 방 채팅 조회·전송 |
| `GET` | `/api/playlist-rooms/<id>/events?connection=<token>` | 방 SSE 연결 |
| `POST` | `/api/playlist-rooms/<id>/leave` | `{connection}` 방 퇴장 |
| `GET` | `/api/discovery/songs?q=검색어` | DB에 담긴 곡을 제목·가수로 검색, 최대 10곡 |
| `GET` | `/api/discovery/playlists?first=&second=&third=` | 선택한 1~3곡(영상 ID)이 모두 담긴 플레이리스트, 좋아요 순 최대 30개 |
| `POST` | `/api/discovery/playlists/<id>/collect` | 플레이리스트를 수집한 플레이리스트로 복사 |

## AI 노래 추천

라운지 채팅창 옆 **✨ AI 추천** 버튼을 누르면 입력칸이 AI 요청용으로 바뀝니다. 결과는 **요청한 사람 화면에만** 보이고, 채팅으로 저장하거나 다른 참여자에게 보내지 않습니다. 라운지 플레이리스트에 이미 등록된 영상이 있는 곡은 **내 플레이리스트로 저장**해 바로 들을 수 있고, 아직 등록된 영상이 없는 곡은 YouTube 검색 페이지로 가는 **YouTube에서 찾기** 링크를 보여줍니다(서버는 YouTube를 검색하지 않음).

| 입력 | 동작 |
| --- | --- |
| 비워두고 Enter | **비슷한 곡 추천.** 내 플레이리스트와 좋아요한 플레이리스트에서 기준 곡 3개를 고릅니다(내 목록 가중치가 더 높고, 누를 때마다 무작위 선택). 기준 곡마다 "같은 플레이리스트에 함께 담긴 곡"(전체 플레이리스트 기준)에 점수를 매기고, 실존 확인을 통과한 6곡을 보여줍니다. 함께 담긴 곡이 없으면 기준 곡을 참고한 AI 추천으로 넘어갑니다. |
| 분위기를 적고 Enter (예: `비 오는 날 듣기 좋은 노래`) | **AI 추천.** Ollama가 요청과 기준 곡을 참고해 장르 제한 없이 8곡을 제안하고, 실존 확인을 통과한 곡만 보여줍니다. AI가 없는 곡을 지어내면 같은 검색으로 찾은 실제 곡(보통 같은 아티스트의 다른 곡)으로 바뀝니다. |

- **입장한 라운지는 추천에 쓰지 않습니다.** 라운지 장르, 라운지에 공유된 다른 사람의 목록, 라운지 채팅은 추천에 들어가지 않아 어느 라운지에서 눌러도 같은 기준으로 추천합니다.
- 이미 가진 곡도 걸러내지 않습니다. 기준 곡이 하나도 없으면 비워두고 Enter를 눌러도 AI 추천(널리 사랑받는 곡)으로 동작합니다.
- 사용자당 5초에 1번, 서버 전체 동시 2건까지 처리합니다.

### 실존하는 곡만 보여주는 방법

어떤 곡이 나오는지보다 **실제로 있는 곡인지**를 우선합니다. 확인하지 못한 곡은 보여주지 않습니다.

1. **음원 카탈로그 확인**: iTunes Search API(키 불필요)에서 발매된 곡으로 검색되어야 합니다. 커버·노래방·MR·Instrumental·오르골 버전은 제외합니다. 한국 스토어는 결과가 비어 있어 미국 스토어를 쓰며, 한국 곡은 영어 표기로 나오는 경우가 많습니다(예: 밤편지 → `Through the Night · IU`). **화면의 곡 이름은 항상 카탈로그 표기**입니다.
2. **등록된 영상 연결**: 라운지 플레이리스트에 이미 등록된 영상 중, 제목에 카탈로그의 곡 제목과 아티스트(제목 또는 채널명)가 모두 단어 단위로 있어야 합니다(예: "IU"는 "Stadium" 안에서 맞지 않음, 띄어쓰기 차이는 허용). 커버·노래방(TJ·금영·MR·멜로디 제거 등, 채널명 포함)·1시간 모음·티저 영상은 제외합니다.
3. 등록된 영상이 없으면 YouTube 검색 링크만 보여줍니다. 카탈로그에 연결하지 못하면 그때까지 확인된 곡만 보여주고, 하나도 없으면 오류를 안내합니다.

iTunes는 IP당 분당 약 20회만 허용해서 서버 전체에서 분당 18회로 제한하고, 확인 결과는 6시간 캐시합니다. 한 번 추천에 보통 6~12회를 써서 1분 안에 여러 번 추천받으면 일부만 확인될 수 있습니다(화면에 안내).

YouTube Music은 로그인 없이는 곡 검색 결과가 비어 있고(`ytmusicapi`, `music.youtube.com` 검색 모두 앨범·채널만 반환), 영상에 붙는 공식 음원 정보도 일부 공식 오디오 영상에만 있어 실존 확인 기준으로 쓰지 않았습니다. 저작권·약관 문제로 YouTube 검색·관련곡(Mix) 스크래핑은 쓰지 않으며, iTunes는 "발매된 곡인지" 확인에만 씁니다.

### Ollama 준비

분위기 추천에는 [Ollama](https://ollama.com)가 필요하며, **Docker Compose가 `ollama` 컨테이너로 함께 실행하므로 따로 설치할 필요가 없습니다.** 모델은 처음 실행 때 `ollama-pull`이 내려받아 `ollama_models` 볼륨에 저장합니다(`docker compose down -v`를 하면 다시 받습니다). 모델이 준비되기 전이나 Ollama에 연결할 수 없으면 분위기 추천을 요청할 때 안내 문구만 뜨고, "비워두고 Enter"와 나머지 기능은 정상 동작합니다.

- **기본은 CPU 실행**이라 분위기 추천에 1~2분이 걸릴 수 있어 Compose에서는 `OLLAMA_TIMEOUT=300`으로 설정합니다. 첫 요청은 모델을 메모리에 올리느라 더 오래 걸립니다.
- `gemma4`는 메모리를 많이 사용합니다. Docker Desktop의 메모리 한도(Settings → Resources)가 부족하면 모델이 실행되지 않으니 8GB 이상으로 설정하세요.
- **NVIDIA GPU**가 있으면 GPU 설정 파일을 함께 지정합니다(Docker Desktop은 WSL2 백엔드, Linux는 NVIDIA Container Toolkit 필요).

  ```sh
  docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --build -d
  ```

- 다른 모델을 쓰려면 프로젝트 폴더의 `.env`에 `OLLAMA_MODEL=모델명`을 적고 다시 실행합니다. `web`과 `ollama-pull`이 같은 값을 사용합니다.
- Compose 없이 직접 실행할 때는 호스트에 Ollama를 설치하고 `ollama pull gemma4` 후 `OLLAMA_BASE_URL`(기본 `http://localhost:11434`)로 연결합니다.

| 환경 변수 | 기본값 | 설명 |
| --- | --- | --- |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama 주소 (Compose에서는 `http://ollama:11434`) |
| `OLLAMA_MODEL` | `gemma4` | 사용할 모델 |
| `OLLAMA_TIMEOUT` | `120` | 응답 대기 시간(초) (Compose에서는 `300`) |
| `OLLAMA_TEMPERATURE` | `0.5` | 낮을수록 대표곡 위주 |
| `AI_CATALOG_COUNTRY` | `US` | 곡 확인에 쓰는 iTunes 스토어 국가 (`KR`은 결과가 비어 있음) |
| `ITUNES_MAX_PER_MINUTE` | `18` | 서버 전체의 분당 iTunes 호출 상한 |
| `AI_CATALOG_TIMEOUT` | `8` | iTunes 응답 대기 시간(초) |
| `AI_COOLDOWN_SECONDS` | `5` | 사용자별 재요청 대기 시간(초) |
| `AI_MAX_CONCURRENT` | `2` | 동시에 처리할 추천 요청 수 |
| `AI_DEBUG` | 미설정 | `1`이면 서버 콘솔에 프롬프트와 AI가 제안한 곡을 출력 |

## 검증과 현재 한계

Compose 설정 문법을 확인합니다(`.env`가 있어야 합니다).

```sh
docker compose config --quiet
```

AI 노래 추천, 곡 정보 가져오기, 함께 듣기 방, 플레이리스트 찾기·수집의 자동화 테스트는 **별도의 MySQL 테스트 DB**(`music_lounge_test`)를 사용합니다. 테스트가 테이블 데이터를 지우므로 실제 DB(`music_lounge`)와 분리해야 합니다. iTunes·oEmbed·Ollama는 가짜 응답으로 대체하므로 외부 네트워크 없이 실행됩니다.

처음 한 번 Compose `db`에 테스트 DB를 만들고 스키마를 적용합니다.

```sh
docker compose up -d --wait db
docker compose exec -T db sh -c 'mysql -uroot -p"$MYSQL_ROOT_PASSWORD" -e "CREATE DATABASE IF NOT EXISTS music_lounge_test; GRANT ALL PRIVILEGES ON music_lounge_test.* TO \`$MYSQL_USER\`@\`%\`;"'
docker compose exec -T db sh -c 'mysql -uroot -p"$MYSQL_ROOT_PASSWORD" music_lounge_test' < db/init.sql
```

이후에는 가상환경에서 테스트를 실행합니다. 접속 정보는 `.env`에서 읽습니다.

```sh
python -m unittest discover -s tests -v
```

실행 중인 서버에는 CI와 같은 스모크 테스트를 돌릴 수 있습니다. 기본 주소는 `http://localhost:8000`이고 `BASE_URL`로 바꿀 수 있습니다. 테스트 계정 `ci_smoke_user`를 만들므로 실제 데이터가 있는 DB에서는 주의하세요.

```sh
bash .github/scripts/smoke_test.sh
```

`develop`·`main`에 push하거나 PR을 열면 `.github/workflows/`의 GitHub Actions가 다음 검사를 자동으로 실행합니다. Ollama 모델 다운로드처럼 무거운 작업은 포함하지 않았습니다.

| 워크플로 | 파일 | 검사 내용 |
| --- | --- | --- |
| 파이썬 자동화 테스트 | `python-tests.yml` | MySQL 8.0 서비스에 `db/init.sql`을 적용한 뒤 Python 3.11·3.12에서 `unittest` 실행, 커버리지 요약과 HTML 리포트(3.11) 업로드 |
| 파이썬 문법·린트 검사 | `python-lint.yml` | `compileall`, flake8 오류 수준(E9·F63·F7·F82) |
| 프론트 JS 문법 검사 | `js-syntax.yml` | `static/**/*.js`에 `node --check` |
| Docker Compose 설정 검사 | `compose-config.yml` | `.env.example`로 기본·GPU 합친 설정 `config --quiet`, 서비스 4개 존재 확인 |
| 웹 이미지 빌드 검사 | `docker-build-web.yml` | 루트 `Dockerfile` 빌드 후 MySQL에 스키마를 적용하고 이미지 안에서 `import app` 확인 |
| 서버 실행 스모크 테스트 | `smoke-test.yml` | Compose로 `db`·`web`을 띄우고(Ollama 제외) `smoke_test.sh`로 주요 화면·API·로그인 흐름 확인 |
| 의존성 보안 점검 | `dependency-audit.yml` | `pip-audit`로 알려진 취약점 점검 |
| CodeQL 보안 분석 | `codeql.yml` | Python·JavaScript 정적 보안 분석(`security-and-quality` 쿼리) |

실행 후 메인·로그인·마이페이지를 확인하고, 실제 YouTube 가져오기·임베드 재생·여러 브라우저의 SSE 채팅은 해당 실행 환경에서 별도로 확인해야 합니다.

현재 Docker CMD는 Flask 개발 서버를 사용합니다. 운영 배포 시 서버 실행 방식·접근 제어를 별도로 구성해야 합니다.

## 기여

브랜치·커밋·PR 규칙은 [GIT_CONVENTION.md](GIT_CONVENTION.md)를 따릅니다. 기능 브랜치에서 변경하고 `develop`을 대상으로 기능별 PR을 작성합니다. README 수정 PR 제목 예시는 `[docs][docs] 현재 구현 기준 실행·구조·기능 문서 갱신`입니다.

DB 스키마를 바꿀 때는 `db/init.sql`을 수정하고, 필요하면 `storage.py`의 `REQUIRED_TABLES`도 함께 맞춥니다. DB/API 상세 자료는 [통합 명세](docs/music_lounge_db_api.md)를 참고하세요. 개별 명세와 현재 동작이 다르면 코드를 함께 확인해주세요. 현재 저장소에는 `LICENSE` 파일이 없습니다.
