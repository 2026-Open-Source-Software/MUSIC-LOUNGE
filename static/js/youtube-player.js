// YouTube 공식 IFrame Player API 래퍼.
// 음원을 서버로 내려받지 않고 YouTube가 직접 재생하므로 조회수·광고 수익이 원 업로더에게 돌아갑니다.
// YouTube API 서비스 약관에 따라 재생 중인 플레이어는 화면에 보여야 하며(최소 200×200) 숨기지 않습니다.
const API_SRC = "https://www.youtube.com/iframe_api";
const HOST = "https://www.youtube-nocookie.com";
export const STATE = Object.freeze({ UNSTARTED: -1, ENDED: 0, PLAYING: 1, PAUSED: 2, BUFFERING: 3, CUED: 5 });

let apiPromise = null;
export function loadYoutubeApi() {
    if (window.YT?.Player) return Promise.resolve(window.YT);
    apiPromise ??= new Promise((resolve, reject) => {
        const previous = window.onYouTubeIframeAPIReady;
        window.onYouTubeIframeAPIReady = () => { previous?.(); resolve(window.YT); };
        const script = document.createElement("script");
        script.src = API_SRC;
        script.async = true;
        script.onerror = () => {
            apiPromise = null;
            script.remove();
            reject(new Error("YouTube 플레이어를 불러오지 못했어요. 네트워크 연결을 확인해주세요."));
        };
        document.head.append(script);
    });
    return apiPromise;
}

export function errorMessage(code) {
    if (code === 101 || code === 150 || code === 153) return "업로더가 외부 사이트 재생을 막아둔 영상이에요. YouTube에서 직접 감상해주세요.";
    if (code === 100) return "삭제되었거나 비공개로 바뀐 영상이에요.";
    if (code === 2) return "영상 주소가 올바르지 않아요.";
    return "YouTube 플레이어에서 오류가 발생했어요.";
}

const playerVars = () => ({ playsinline: 1, rel: 0, origin: location.origin });

/** 화면에 보이는 공식 플레이어. 'state'와 'error' 이벤트를 보냅니다. */
export class YoutubePlayer extends EventTarget {
    constructor(mount) {
        super();
        this.frame = document.createElement("div");
        this.frame.className = "yt-frame";
        const target = document.createElement("div");
        this.frame.append(target);
        mount.append(this.frame);
        this.state = STATE.UNSTARTED;
        this.player = null;
        this.destroyed = false;
        this.ready = loadYoutubeApi().then((YT) => new Promise((resolve) => {
            if (this.destroyed) return;
            this.player = new YT.Player(target, {
                host: HOST,
                width: "100%",
                height: "100%",
                playerVars: playerVars(),
                events: {
                    onReady: () => resolve(this),
                    onStateChange: (event) => { this.state = event.data; this.#emit("state", { state: event.data }); },
                    onError: (event) => this.#emit("error", { code: event.data, message: errorMessage(event.data) }),
                },
            });
        }));
    }
    #emit(type, detail) { this.dispatchEvent(new CustomEvent(type, { detail })); }
    async load(videoId, startSeconds = 0, autoplay = true) {
        await this.ready;
        if (this.destroyed) return;
        const options = { videoId, startSeconds: Math.max(0, startSeconds) };
        if (autoplay) this.player.loadVideoById(options); else this.player.cueVideoById(options);
    }
    play() { this.player?.playVideo(); }
    pause() { this.player?.pauseVideo(); }
    seek(seconds) { this.player?.seekTo(Math.max(0, seconds), true); }
    currentTime() { return this.player?.getCurrentTime?.() || 0; }
    duration() { return this.player?.getDuration?.() || 0; }
    volume() { return this.player?.isMuted?.() ? 0 : (this.player?.getVolume?.() ?? 100) / 100; }
    setVolume(value) { if (!this.player) return; this.player.unMute(); this.player.setVolume(Math.round(value * 100)); }
    isPlaying() { return this.state === STATE.PLAYING; }
    hasVideo() { return this.state !== STATE.UNSTARTED || Boolean(this.player?.getVideoData?.()?.video_id); }
    destroy() {
        this.destroyed = true;
        try { this.player?.destroy(); } catch { /* already gone */ }
        this.frame.remove();
    }
}

/**
 * 공개 재생목록의 영상 ID를 공식 API(cuePlaylist + getPlaylist)로 읽습니다.
 * 재생하지 않고 목록만 읽은 뒤 즉시 제거합니다.
 */
export async function playlistVideoIds(listId, { timeoutMs = 20000, signal } = {}) {
    const YT = await loadYoutubeApi();
    const holder = document.createElement("div");
    holder.className = "yt-offscreen";
    holder.setAttribute("aria-hidden", "true");
    const target = document.createElement("div");
    holder.append(target);
    document.body.append(holder);
    let player;
    try {
        return await new Promise((resolve, reject) => {
            const timer = setTimeout(() => reject(new Error("재생목록 응답이 지연되고 있어요. 잠시 후 다시 시도해주세요.")), timeoutMs);
            signal?.addEventListener("abort", () => { clearTimeout(timer); reject(new DOMException("Cancelled", "AbortError")); }, { once: true });
            const done = (fn) => { clearTimeout(timer); fn(); };
            player = new YT.Player(target, {
                host: HOST,
                width: 200,
                height: 200,
                playerVars: playerVars(),
                events: {
                    onReady: () => player.cuePlaylist({ listType: "playlist", list: listId }),
                    onStateChange: () => {
                        const ids = player.getPlaylist?.();
                        if (Array.isArray(ids) && ids.length) done(() => resolve(ids));
                    },
                    onError: () => done(() => reject(new Error("공개 재생목록을 읽지 못했어요. 링크와 공개 설정을 확인해주세요."))),
                },
            });
        });
    } finally {
        try { player?.destroy(); } catch { /* ignore */ }
        holder.remove();
    }
}
