// 함께 듣기 방: 방장의 재생 상태를 서버가 SSE로 중계하고, 각 브라우저가 공식 YouTube 플레이어를 같은 위치로 맞춥니다.
//
// 동기화 방식
//   서버는 "마지막 조작 시점의 위치(position)와 그 시각(synced_at)"만 저장합니다.
//   예상 위치 = position + (서버 기준 현재 시각 - synced_at)   (재생 중일 때만 시간이 흐름)
//   서버 기준 현재 시각은 응답의 server_time으로 구한 시계 차이(clockOffset)로 보정합니다.
//   2초마다 실제 위치와 예상 위치를 비교해 1.5초 넘게 어긋나면 맞춥니다.
//   - 참여자: 예상 위치로 이동(seek)
//   - 방장: 방장의 실제 위치가 기준이므로 서버에 seek을 보내 모두를 다시 맞춤(버퍼링·직접 탐색 반영)
import { api } from "./api.js";
import { el } from "./playlist-ui.js";
import { YoutubePlayer, STATE } from "./youtube-player.js";

const DRIFT_LIMIT = 1.5;
const DRIFT_CHECK_MS = 2000;
const ECHO_GUARD_MS = 1200;
const $ = (id) => document.getElementById(id);
const newToken = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), (n) => n.toString(16).padStart(2, "0")).join("");
const parseTime = (iso) => { const t = Date.parse(iso); return Number.isFinite(t) ? t : Date.now(); };
const formatTime = (sec) => { const s = Math.max(0, Math.floor(sec || 0)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };

/** 라운지 화면의 방 목록과 방 만들기.
 *  chat: 라운지 채팅 영역의 "함께 듣기" 탭을 다루는 함수들 { open(title), close(), notify() } */
export class ListenRooms {
    constructor({ getPlaylist, pauseLounge, chat }) {
        this.getPlaylist = getPlaylist;
        this.pauseLounge = pauseLounge;
        this.chat = chat;
        this.lounge = null;
        this.session = null;
        this.version = 0;
        $("listen-room-create").addEventListener("click", () => this.create());
    }
    setLounge(lounge) {
        this.lounge = lounge;
        $("listen-room-feedback").textContent = "";
        this.refresh();
    }
    clear() {
        this.lounge = null;
        this.version++;
        this.session?.leave();
        $("listen-room-list").replaceChildren();
    }
    onLoungeEvent(kind) {
        if (kind === "playlist_rooms_changed") this.refresh();
    }
    async refresh() {
        const lounge = this.lounge, version = ++this.version;
        if (!lounge) return;
        try {
            const { data } = await api(`/api/rooms/${lounge}/playlist-rooms`);
            if (lounge !== this.lounge || version !== this.version) return;
            this.render(data);
        } catch (error) { $("listen-room-feedback").textContent = error.message; }
    }
    render(rooms) {
        const list = $("listen-room-list");
        if (!rooms.length) { list.replaceChildren(el("li", "muted", "아직 열린 방이 없어요. 플레이리스트를 골라 첫 방을 만들어보세요.")); return; }
        list.replaceChildren(...rooms.map((room) => {
            const item = el("li", "listen-room-item");
            const text = el("div", "item-text");
            text.append(el("strong", "", room.title),
                el("small", "muted", `${room.host.nickname} · ${room.playlist_title} · ${room.participant_count}명${room.is_playing ? " · 재생 중" : ""}`));
            if (room.current_track?.title) text.append(el("small", "muted", `♪ ${room.current_track.title}`));
            const enter = el("button", "secondary", "입장");
            enter.type = "button";
            enter.addEventListener("click", () => this.enter(room.room_id));
            item.append(text, enter);
            return item;
        }));
    }
    async create() {
        const playlist = this.getPlaylist();
        const feedback = $("listen-room-feedback");
        if (!this.lounge) return;
        if (!playlist || !Number.isInteger(playlist.id)) { feedback.textContent = "먼저 위에서 함께 들을 플레이리스트를 선택해주세요."; return; }
        const button = $("listen-room-create");
        button.disabled = true;
        try {
            const { data } = await api(`/api/rooms/${this.lounge}/playlist-rooms`, "POST", { playlist_id: playlist.id, title: `${playlist.title} 함께 듣기` });
            feedback.textContent = "";
            this.enter(data.room_id);
        } catch (error) { feedback.textContent = error.message; }
        finally { button.disabled = false; }
    }
    enter(roomId) {
        this.session?.leave();
        this.pauseLounge();
        this.session = new ListenSession(roomId, this.chat, () => { this.session = null; this.refresh(); });
    }
}

/** 방 하나에 들어가 있는 동안의 상태.
 *  방 화면은 라운지 위쪽 패널에 열리고(라운지는 계속 쓸 수 있어요), 방 채팅은 "함께 듣기" 탭에 보여요. */
class ListenSession {
    constructor(roomId, chat, onExit) {
        this.roomId = roomId;
        this.chat = chat;
        this.onExit = onExit;
        this.isHost = false;
        this.playback = null;
        this.queue = [];
        this.tracks = [];
        this.clockOffset = 0;
        this.joined = false;
        this.loadedVideo = null;
        this.guardUntil = 0;
        this.retry = 0;
        this.closed = false;
        this.messageIds = new Set();
        this.panel = $("listen-room-panel");
        this.player = new YoutubePlayer($("listen-room-stage"));
        this.player.addEventListener("state", (event) => this.onPlayerState(event.detail.state));
        this.player.addEventListener("error", (event) => this.onPlayerError(event.detail));
        this.player.ready.catch((error) => this.status(error.message));
        this.bindUi();
        this.resetUi();
        this.panel.hidden = false;
        this.panel.scrollIntoView({ behavior: "smooth", block: "start" });
        this.chat.open("방에 들어가는 중…");
        this.connect();
        this.timer = setInterval(() => this.checkDrift(), DRIFT_CHECK_MS);
    }

    // ---- UI ---------------------------------------------------------------------------------
    bindUi() {
        const on = (id, type, fn) => { const node = $(id); node.addEventListener(type, fn); return [node, type, fn]; };
        this.listeners = [
            on("listen-room-join", "click", () => this.join()),
            on("listen-room-leave", "click", () => this.leave()),
            on("listen-room-close", "click", () => this.closeRoom()),
            on("listen-room-prev", "click", () => this.control("prev_track")),
            on("listen-room-next", "click", () => this.control("next_track")),
            on("listen-room-toggle", "click", () => this.togglePlay()),
            on("listen-room-chat", "submit", (event) => this.sendMessage(event)),
        ];
    }
    resetUi() {
        $("listen-room-title").textContent = "방에 들어가는 중…";
        $("listen-room-meta").textContent = "";
        $("listen-room-now").textContent = "";
        $("listen-room-queue").replaceChildren();
        $("listen-room-people").replaceChildren();
        $("listen-room-messages").replaceChildren();
        $("listen-room-count").textContent = "0명";
        $("listen-room-close").hidden = true;
        $("listen-room-join").hidden = false;
        $("listen-room-input").value = "";
        this.status("");
        this.renderControls();
    }
    status(text) { $("listen-room-status").textContent = text; }
    renderControls() {
        const playing = Boolean(this.playback?.is_playing);
        for (const id of ["listen-room-prev", "listen-room-next", "listen-room-toggle"]) $(id).disabled = !this.isHost || !this.playback;
        $("listen-room-toggle").textContent = playing ? "❚❚ 일시정지" : "▶ 재생";
        $("listen-room-controls").title = this.isHost ? "" : "재생 조작은 방장만 할 수 있어요.";
    }
    renderPlayback() {
        const track = this.playback?.current_track;
        const where = this.playback ? `${this.playback.is_playing ? "재생 중" : "일시정지"} · ${formatTime(this.expectedPosition())}` : "";
        $("listen-room-now").textContent = track ? `♪ ${track.title}${track.artist ? ` · ${track.artist}` : ""}  (${where})` : "재생할 곡이 없어요.";
        this.renderQueue();
        this.renderControls();
    }
    // 전체 곡 목록에서 지금 재생 중인 곡을 표시하고, 그 곡이 보이도록 목록을 스크롤합니다.
    renderQueue() {
        const list = $("listen-room-queue");
        const current = this.playback?.current_track_index;
        if (!this.tracks.length) {
            $("listen-room-queue-count").textContent = "";
            list.replaceChildren(...(this.queue.length
                ? this.queue.map((song) => el("li", "track-row", song.title))
                : [el("li", "muted", "다음 곡이 없어요.")]));
            return;
        }
        const order = this.tracks.findIndex((track) => track.index === current);
        $("listen-room-queue-count").textContent = order >= 0 ? `${order + 1} / ${this.tracks.length}` : `${this.tracks.length}곡`;
        list.replaceChildren(...this.tracks.map((track, i) => {
            const state = i === order ? " is-current" : (order >= 0 && i < order ? " is-played" : "");
            const row = el("li", `track-row${state}`, track.title);
            if (track.artist) row.append(el("small", "track-artist", track.artist));
            if (i === order) {
                row.setAttribute("aria-current", "true");
                row.prepend(el("span", "now-badge", this.playback?.is_playing ? "재생 중" : "일시정지"));
            }
            return row;
        }));
        const row = list.querySelector(".is-current");
        if (row && order !== this.renderedOrder) list.scrollTop = row.offsetTop - list.clientHeight / 3;
        this.renderedOrder = order;
    }
    renderPeople(participants) {
        this.participants = participants;
        $("listen-room-count").textContent = `${participants.length}명`;
        $("listen-room-people").replaceChildren(...participants.map((person) => {
            const host = person.member_id === this.hostMember;
            return el("li", "", `${person.nickname}${host ? " 👑 방장" : ""}${person.member_id === this.self ? " (나)" : ""}`);
        }));
    }
    appendMessage(message, notify = false) {
        if (this.messageIds.has(message.id)) return;
        this.messageIds.add(message.id);
        const box = $("listen-room-messages");
        const row = el("div", `message${message.member_id === this.self ? " mine" : ""}`);
        row.append(el("strong", "", message.user), el("span", "", message.text));
        box.append(row);
        box.scrollTop = box.scrollHeight;
        if (notify && message.member_id !== this.self) this.chat.notify();
    }

    // ---- 실시간 연결 ---------------------------------------------------------------------------
    connect() {
        if (this.closed) return;
        const token = newToken();
        this.token = token;
        const source = new EventSource(`/api/playlist-rooms/${this.roomId}/events?connection=${token}`);
        this.source = source;
        const handle = (kind, fn) => source.addEventListener(kind, (event) => { if (source === this.source) fn(JSON.parse(event.data)); });
        handle("room_snapshot", (data) => this.onSnapshot(data));
        handle("room_sync", (data) => this.onSync(data));
        handle("room_message", (data) => this.appendMessage(data, true));
        handle("room_presence", (data) => this.renderPeople(data.participants));
        handle("room_closed", () => this.finish("방장이 방을 종료했어요."));
        handle("room_host_changed", (data) => this.onHostChanged(data.host));
        source.onerror = () => {
            if (source !== this.source) return;
            source.close();
            this.release(token);
            this.source = null;
            if (this.retry >= 3) {
                // 방이 닫혔는지(404) 확인하고, 아니면 계속 재연결합니다.
                api(`/api/playlist-rooms/${this.roomId}`).then(() => this.scheduleReconnect(), (error) => this.finish(error.message));
            } else this.scheduleReconnect();
        };
    }
    scheduleReconnect() {
        if (this.closed) return;
        this.status("연결이 끊겨 다시 연결하고 있어요…");
        this.reconnectTimer = setTimeout(() => this.connect(), Math.min(10000, 1000 * 2 ** this.retry++));
    }
    // exit: 사용자가 직접 방을 나간 경우(나가기 버튼 등). 서버가 기다리지 않고 바로 방장을 넘기거나 빈 방을 닫아요.
    release(token, exit = false) {
        if (!token) return;
        fetch(`/api/playlist-rooms/${this.roomId}/leave`, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ connection: token, exit }), keepalive: true }).catch(() => {});
    }
    updateClock(serverTime) {
        if (serverTime) this.clockOffset = parseTime(serverTime) - Date.now();
    }
    onSnapshot(data) {
        this.retry = 0;
        this.status(this.joined ? "" : "아래 버튼을 눌러 함께 듣기를 시작하세요.");
        this.updateClock(data.server_time);
        this.isHost = Boolean(data.is_host);
        this.self = data.self;
        this.hostMember = data.host?.member_id;
        $("listen-room-title").textContent = data.title;
        this.playlistTitle = data.playlist_title;
        this.renderHost(data.host);
        $("listen-room-messages").replaceChildren();
        this.messageIds.clear();
        this.chat.open(data.title);
        (data.messages || []).forEach((message) => this.appendMessage(message));
        this.renderPeople(data.participants || []);
        this.playback = data.playback;
        this.queue = data.upcoming_tracks || [];
        this.tracks = data.tracks || [];
        this.renderedOrder = null;
        this.renderPlayback();
        this.apply();
    }
    renderHost(host) {
        this.hostNickname = host?.nickname || "";
        $("listen-room-meta").textContent = `${this.playlistTitle} · 방장 ${this.hostNickname}${this.isHost ? " (나)" : ""}`;
        $("listen-room-close").hidden = !this.isHost;
        this.renderControls();
    }
    onHostChanged(host) {
        // 방장이 나가서 서버가 남은 사람 중 가장 먼저 들어온 사람에게 방장을 넘겼어요.
        this.hostMember = host.member_id;
        this.isHost = host.member_id === this.self;
        this.renderHost(host);
        this.renderPeople(this.participants || []);
        this.status(this.isHost
            ? "방장이 나가서 내가 새 방장이 됐어요. 재생·일시정지·곡 넘김을 할 수 있어요."
            : `방장이 나가서 ${host.nickname}님이 새 방장이 됐어요.`);
    }
    onSync(data) {
        this.updateClock(data.server_time);
        this.playback = { ...data };
        this.queue = data.upcoming_tracks || [];
        this.renderPlayback();
        if (data.action === "next_track" && !data.is_playing) this.status("플레이리스트의 마지막 곡까지 들었어요.");
        this.apply();
    }

    // ---- 재생 맞추기 ----------------------------------------------------------------------------
    expectedPosition() {
        const p = this.playback;
        if (!p) return 0;
        const base = Number(p.current_position_sec) || 0;
        if (!p.is_playing) return base;
        return base + Math.max(0, (Date.now() + this.clockOffset - parseTime(p.synced_at)) / 1000);
    }
    join() {
        // 브라우저 자동재생 정책 때문에 사용자의 클릭으로 첫 재생을 시작해야 소리가 납니다.
        this.joined = true;
        $("listen-room-join").hidden = true;
        this.status(this.isHost ? "방장입니다. 재생·일시정지·곡 넘김이 모든 참여자에게 반영돼요." : "방장의 재생에 맞춰 함께 듣고 있어요.");
        if (this.isHost && this.playback && !this.playback.is_playing) this.control("play", { position_sec: this.expectedPosition() });
        else this.apply();
    }
    async apply() {
        const p = this.playback;
        const videoId = p?.current_track?.video_id;
        if (!this.joined || !videoId) return;
        this.guardUntil = Date.now() + ECHO_GUARD_MS;
        if (this.loadedVideo !== videoId) {
            this.loadedVideo = videoId;
            await this.player.load(videoId, this.expectedPosition(), p.is_playing);
            return;
        }
        if (Math.abs(this.player.currentTime() - this.expectedPosition()) > DRIFT_LIMIT) this.player.seek(this.expectedPosition());
        if (p.is_playing && !this.player.isPlaying()) this.player.play();
        if (!p.is_playing && this.player.isPlaying()) this.player.pause();
    }
    checkDrift() {
        const p = this.playback;
        if (p) this.renderPlayback();
        if (!this.joined || !p || !this.loadedVideo || Date.now() < this.guardUntil) return;
        const state = this.player.state;
        if (state === STATE.BUFFERING || state === STATE.UNSTARTED || state === STATE.CUED) return;
        const actual = this.player.currentTime();
        if (Math.abs(actual - this.expectedPosition()) <= DRIFT_LIMIT && (state === STATE.PLAYING) === Boolean(p.is_playing)) return;
        if (this.isHost) {
            // 방장의 실제 재생이 기준: 버퍼링으로 밀렸거나 플레이어에서 직접 탐색한 위치를 모두에게 알립니다.
            if (state === STATE.PLAYING || state === STATE.PAUSED) this.control(state === STATE.PLAYING ? "play" : "pause", { position_sec: actual });
        } else this.apply();
    }
    onPlayerState(state) {
        if (!this.isHost || !this.joined || !this.playback || Date.now() < this.guardUntil) return;
        if (state === STATE.ENDED) this.control("next_track");
        else if (state === STATE.PLAYING && !this.playback.is_playing) this.control("play", { position_sec: this.player.currentTime() });
        else if (state === STATE.PAUSED && this.playback.is_playing) this.control("pause", { position_sec: this.player.currentTime() });
    }
    onPlayerError(detail) {
        this.status(detail.message);
        if (this.isHost) setTimeout(() => { if (!this.closed) this.control("next_track"); }, 1500);
    }
    togglePlay() {
        if (!this.joined) { this.join(); return; }
        const position = this.player.currentTime() || this.expectedPosition();
        this.control(this.playback?.is_playing ? "pause" : "play", { position_sec: position });
    }
    async control(action, extra = {}) {
        if (!this.isHost || this.closed) return;
        this.guardUntil = Date.now() + ECHO_GUARD_MS;
        try {
            // 서버가 room_sync로 방장 자신을 포함한 모두에게 알려주므로 응답은 따로 적용하지 않습니다.
            await api(`/api/playlist-rooms/${this.roomId}/control`, "POST", { action, ...extra });
        } catch (error) { this.status(error.message); }
    }

    // ---- 채팅·종료 ----------------------------------------------------------------------------
    async sendMessage(event) {
        event.preventDefault();
        const input = $("listen-room-input");
        const text = input.value.trim();
        if (!text) return;
        input.disabled = true;
        try {
            const message = await api(`/api/playlist-rooms/${this.roomId}/messages`, "POST", { text });
            this.appendMessage(message);
            input.value = "";
        } catch (error) { this.status(error.message); }
        finally { input.disabled = false; input.focus(); }
    }
    async closeRoom() {
        $("listen-room-close").disabled = true;
        try { await api(`/api/playlist-rooms/${this.roomId}`, "DELETE"); this.finish("방을 종료했어요."); }
        catch (error) { this.status(error.message); }
        finally { $("listen-room-close").disabled = false; }
    }
    finish(message) {
        if (this.closed) return;
        this.status(message);
        $("listen-room-join").hidden = true;
        this.player.pause();
        setTimeout(() => this.leave(), 1800);
        this.closed = true;
        this.source?.close();
        this.release(this.token);
        this.source = null;
    }
    leave() {
        if (this.left) return;
        this.left = true;
        this.closed = true;
        clearInterval(this.timer);
        clearTimeout(this.reconnectTimer);
        this.source?.close();
        this.release(this.token, true);
        this.source = null;
        this.listeners.forEach(([node, type, fn]) => node.removeEventListener(type, fn));
        this.player.destroy();
        this.panel.hidden = true;
        this.chat.close();
        this.onExit();
    }
}
