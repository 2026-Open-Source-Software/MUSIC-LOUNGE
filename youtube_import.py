"""YouTube 곡 정보 가져오기 (공식 oEmbed 엔드포인트, API 키 불필요).

음원이나 영상 데이터는 내려받지 않고 제목·채널명만 읽습니다. oEmbed가 400/401/403/404를 돌려주는
영상은 없거나 비공개·삭제됐거나 업로더가 외부 재생(임베드)을 막아둔 영상이므로 가져오지 않습니다.
그래서 가져온 곡은 모두 사이트의 공식 임베드 플레이어에서 재생할 수 있습니다.

공개 재생목록은 서버가 스크래핑하지 않고, 브라우저가 IFrame Player API(getPlaylist)로 영상 ID를
읽어 `import_videos`로 보냅니다.
"""
import re
import time
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore, Lock
from urllib.parse import urlsplit, parse_qs

import requests

from playlist_service import ValidationError, youtube_track

OEMBED_URL = 'https://www.youtube.com/oembed'
OEMBED_TIMEOUT = 10
MAX_TRACKS = 100
OEMBED_WORKERS = 4
CACHE_TTL = 6 * 3600
CACHE_MAX = 2000
VIDEO_ID = re.compile(r'[A-Za-z0-9_-]{11}')
PLAYLIST_ID = re.compile(r'[A-Za-z0-9_-]{10,150}')
UNAVAILABLE = (400, 401, 403, 404)  # 400: no such video

_slots = BoundedSemaphore(2)
_cache = {}
_cache_lock = Lock()


class MediaError(Exception):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


def normalize_url(url):
    """정규화한 영상 주소 또는 재생목록 주소. 허용하지 않는 링크는 ValidationError."""
    if not isinstance(url, str) or not url.strip() or len(url) > 2048:
        raise ValidationError('유튜브 영상 또는 공개 재생목록 링크를 입력해주세요.')
    try:
        p = urlsplit(url.strip())
        if p.scheme != 'https' or p.hostname not in ('youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com', 'youtu.be', 'www.youtu.be') or p.username or p.password or p.port not in (None, 443):
            raise ValueError()
        playlist = parse_qs(p.query).get('list', [''])[0]
        if playlist:
            if (p.path not in ('/playlist', '/watch') and p.hostname not in ('youtu.be', 'www.youtu.be')) or not PLAYLIST_ID.fullmatch(playlist):
                raise ValueError()
            return 'https://www.youtube.com/playlist?list=' + playlist
        return youtube_track('https://' + p.hostname + p.path + ('?' + p.query if p.query else ''))['url']
    except (ValueError, ValidationError):
        raise ValidationError('https://로 시작하는 올바른 유튜브 영상·재생목록 링크를 입력해주세요.') from None


def fetch_oembed(url):
    """oEmbed JSON, 또는 비공개·임베드 금지 영상이면 None."""
    try:
        response = requests.get(OEMBED_URL, params={'url': url, 'format': 'json'}, timeout=OEMBED_TIMEOUT)
    except requests.Timeout:
        raise MediaError('유튜브 응답이 지연되고 있습니다. 잠시 후 다시 시도해주세요.', 504) from None
    except requests.RequestException:
        raise MediaError('유튜브에 연결하지 못했습니다. 서버의 인터넷 연결을 확인해주세요.') from None
    if response.status_code in UNAVAILABLE:
        return None
    if response.status_code != 200:
        raise MediaError('곡 정보를 가져오지 못했습니다. 잠시 후 다시 시도해주세요.')
    try:
        data = response.json()
    except ValueError:
        raise MediaError('곡 정보를 읽지 못했습니다.') from None
    return data if isinstance(data, dict) else None


def _text(value, limit, default=''):
    return value.strip()[:limit] if isinstance(value, str) and value.strip() else default


def video_track(video_id):
    """영상 하나의 곡 정보. 가져올 수 없는 영상이면 None. 결과는 잠시 캐시합니다."""
    now = time.monotonic()
    with _cache_lock:
        hit = _cache.get(video_id)
        if hit and hit[0] > now:
            return hit[1]
    data = fetch_oembed(f'https://www.youtube.com/watch?v={video_id}')
    track = None
    if data is not None:
        track = {
            'video_id': video_id,
            'url': f'https://www.youtube.com/watch?v={video_id}',
            'title': _text(data.get('title'), 120, f'YouTube · {video_id}'),
            'artist': _text(data.get('author_name'), 200, 'YouTube'),
            'duration': 0,
        }
    with _cache_lock:
        if len(_cache) >= CACHE_MAX:
            for key in [k for k, (expires, _) in _cache.items() if expires <= now] or list(_cache)[:CACHE_MAX // 4]:
                _cache.pop(key, None)
        _cache[video_id] = (now + CACHE_TTL, track)
    return track


def _track_or_error(video_id):
    """One failing video must not sink a whole playlist import."""
    try:
        return video_track(video_id)
    except MediaError as error:
        return error


def clear_cache():
    with _cache_lock:
        _cache.clear()


def _acquire():
    if not _slots.acquire(blocking=False):
        raise MediaError('다른 곡 정보를 가져오는 중입니다. 잠시 후 다시 시도해주세요.', 429)


def extract(url):
    """영상 링크 하나를 가져옵니다. 재생목록 링크는 브라우저가 영상 ID를 읽어 import_videos로 보냅니다."""
    url = normalize_url(url)
    if '/playlist?list=' in url:
        return {'playlist_id': url.rsplit('=', 1)[1], 'title': '', 'tracks': [], 'skipped': 0, 'limit_reached': False, 'source_url': url}
    _acquire()
    try:
        track = video_track(youtube_track(url)['video_id'])
    finally:
        _slots.release()
    if not track:
        raise MediaError('비공개이거나 업로더가 외부 재생을 막아둔 영상이라 가져올 수 없어요.', 422)
    return {'title': track['title'][:60], 'tracks': [track], 'skipped': 0, 'limit_reached': False, 'source_url': url}


def import_videos(video_ids, playlist_id=None):
    """브라우저가 공식 플레이어로 읽은 재생목록 영상 ID들의 곡 정보."""
    if not isinstance(video_ids, list) or not video_ids:
        raise ValidationError('가져올 영상 목록이 비어 있습니다.')
    if playlist_id is not None and (not isinstance(playlist_id, str) or not PLAYLIST_ID.fullmatch(playlist_id)):
        raise ValidationError('재생목록 ID가 올바르지 않습니다.')
    ids, seen, skipped = [], set(), 0
    for vid in video_ids:
        if not isinstance(vid, str) or not VIDEO_ID.fullmatch(vid) or vid in seen:
            skipped += 1
            continue
        seen.add(vid)
        ids.append(vid)
    limit_reached = len(ids) > MAX_TRACKS
    ids = ids[:MAX_TRACKS]
    if not ids:
        raise MediaError('가져올 수 있는 공개 영상이 없습니다.', 422)
    _acquire()
    try:
        with ThreadPoolExecutor(max_workers=OEMBED_WORKERS) as pool:
            results = list(pool.map(_track_or_error, ids))
        errors = [r for r in results if isinstance(r, MediaError)]
        if len(errors) == len(results):
            raise errors[0]
        results = [None if isinstance(r, MediaError) else r for r in results]
        title = ''
        if playlist_id:
            try:
                title = _text((fetch_oembed(f'https://www.youtube.com/playlist?list={playlist_id}') or {}).get('title'), 60)
            except MediaError:
                title = ''
    finally:
        _slots.release()
    tracks = [t for t in results if t]
    skipped += len(results) - len(tracks)
    if not tracks:
        raise MediaError('가져올 수 있는 공개 영상이 없습니다. 비공개이거나 외부 재생이 막힌 영상만 있어요.', 422)
    return {'title': title, 'tracks': tracks, 'skipped': skipped, 'limit_reached': limit_reached}
