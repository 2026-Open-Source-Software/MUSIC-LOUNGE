import os
import threading
import time
from contextlib import contextmanager

import pymysql
from dotenv import load_dotenv
from dbutils.pooled_db import PooledDB
from pymysql.constants import FIELD_TYPE
from pymysql.converters import conversions
from pymysql.cursors import DictCursor

# Docker 외부(로컬 실행/테스트)에서는 .env 로드, 이미 주입된 환경변수는 덮어쓰지 않음
load_dotenv(override=False)

DBError = pymysql.MySQLError
IntegrityError = pymysql.IntegrityError

REQUIRED_TABLES = frozenset({
    "users",
    "lounges",
    "playlists",
    "playlist_likes",
    "messages",
    "playlist_rooms",
    "room_messages",
})

# DATETIME/TIMESTAMP를 문자열로 반환 (SSE json.dumps 호환)
_CONVERSIONS = conversions.copy()
_CONVERSIONS[FIELD_TYPE.DATETIME] = str
_CONVERSIONS[FIELD_TYPE.TIMESTAMP] = str

_pools = {}
_pool_lock = threading.Lock()


def _db_config(database=None):
    return {
        "host": os.environ.get("DB_HOST", "127.0.0.1"),
        "port": int(os.environ.get("DB_PORT", "3307")),
        "user": os.environ.get("DB_USER", "lounge_user"),
        "password": os.environ.get("DB_PASSWORD", ""),
        "database": database if database is not None else os.environ.get("DB_NAME", "music_lounge"),
        "charset": "utf8mb4",
        "cursorclass": DictCursor,
        "conv": _CONVERSIONS,
        "autocommit": False,
    }


def _get_pool(database=None):
    cfg = _db_config(database)
    key = (cfg["host"], cfg["port"], cfg["user"], cfg["database"])
    pool = _pools.get(key)
    if pool is None:
        with _pool_lock:
            pool = _pools.get(key)
            if pool is None:
                min_cached = int(os.environ.get("DB_POOL_MIN", "2"))
                max_conns = int(os.environ.get("DB_POOL_MAX", "20"))
                pool = PooledDB(
                    creator=pymysql,
                    mincached=min_cached,
                    maxcached=min(max_conns, 10),
                    maxconnections=max_conns,
                    blocking=True,
                    ping=1,
                    **cfg,
                )
                _pools[key] = pool
    return pool


class MySQLConnection:
    """기존 db.execute() / db.executemany() 패턴을 유지하는 경량 래퍼."""

    def __init__(self, conn):
        self._conn = conn
        self._cursors = []

    def execute(self, sql, params=None):
        cur = self._conn.cursor()
        self._cursors.append(cur)
        cur.execute(sql, params)
        return cur

    def executemany(self, sql, seq_of_params):
        cur = self._conn.cursor()
        self._cursors.append(cur)
        cur.executemany(sql, seq_of_params)
        return cur

    def close_cursors(self):
        for cur in self._cursors:
            try:
                cur.close()
            except Exception:
                pass
        self._cursors.clear()


@contextmanager
def connect_db():
    conn = _get_pool().connection()
    wrapper = MySQLConnection(conn)
    try:
        yield wrapper
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        wrapper.close_cursors()
        conn.close()  # 소켓 종료가 아닌 커넥션 풀로 반납


def init_db(retries=20, delay=1.0):
    """DB 접속 준비 및 init.sql로 생성된 필수 테이블 존재 여부를 검증합니다."""
    last_error = None
    for _ in range(retries):
        try:
            with connect_db() as db:
                rows = db.execute("SHOW TABLES").fetchall()
            tables = {next(iter(r.values())) for r in rows}
            missing = REQUIRED_TABLES - tables
            if not missing:
                return
            last_error = RuntimeError(
                f"필수 테이블이 없습니다({sorted(missing)}). db/init.sql을 먼저 적용해주세요."
            )
        except DBError as exc:
            last_error = exc
        time.sleep(delay)
    raise last_error or RuntimeError("DB 초기화에 실패했습니다.")


if __name__ == "__main__":
    init_db()
    print("[MySQL 연결 및 커넥션 풀 검증 완료] 필수 7개 테이블 정상 확인")