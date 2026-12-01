import { YoutubePlayer, STATE } from "./youtube-player.js";
export const el = (tag, className = "", text) => {
    const node = document.createElement(tag); node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
};
export const tracksToText = (songs) => songs.map((s) => typeof s === "string" ? s : `${s.title} | ${s.url}`).join("\n");
export const textToTracks = (text) => text.split("\n").map((s) => s.trim()).filter(Boolean);
export function trackList(songs, onPlay) {
    const list = el("ol", "track-list");
    songs.forEach((song) => {
        const item = el("li", "track-row");
        if (typeof song === "string") item.append(el("span", "", song), el("small", "muted", "기존 곡 · 유튜브 링크 미등록"));
        else if (/^[\w-]{11}$/.test(song.video_id)) {
            const title = el(onPlay ? "button" : "span", onPlay ? "track-play" : "", `${onPlay ? "▶ " : ""}${song.title}`);
            if (onPlay) { title.type = "button"; title.addEventListener("click", () => onPlay(song)); }
            const link = el("a", "youtube-link", "YouTube ↗");
            link.href = `https://www.youtube.com/watch?v=${song.video_id}`; link.target = "_blank"; link.rel = "noopener";
            item.append(title);
            if (song.artist) item.append(el("small", "track-artist", song.artist));
            item.append(link);
        }
        list.append(item);
    });
    return list;
}
let activePlayer = null;
export function renderPlayer(container, playlist) {
    container.player?.destroy();
    container.player = null;
    container.replaceChildren(el("div", "eyebrow", "YOUTUBE PLAYER"), el("h3", "", playlist.title), el("p", "muted", `${playlist.user} · ${playlist.songs.length}곡`));
    const playable = playlist.songs.filter((s) => typeof s === "object" && /^[\w-]{11}$/.test(s.video_id));
    const controls = el("div", "player-controls"), now = el("p", "now-playing", "재생할 곡을 선택해주세요."), status = el("p", "feedback audio-status");
    status.setAttribute("role", "status"); status.setAttribute("aria-live", "polite");
    const credit = el("p", "muted playback-help", "YouTube 공식 플레이어로 재생합니다. 음원은 서버에 저장되지 않으며, 영상의 저작권은 각 업로더에게 있습니다.");
    if (!playable.length) { container.append(now, status, trackList(playlist.songs), credit); status.textContent = "재생 가능한 유튜브 링크가 없습니다."; return; }
    const stage = el("div", "player-stage");
    const prev = el("button", "secondary", "← 이전"), all = el("button", "primary play-all", "▶ 전체 재생"), next = el("button", "secondary", "다음 →");
    [prev, all, next].forEach((b) => b.type = "button");
    controls.append(prev, all, next);
    container.append(controls, now, stage, status, trackList(playlist.songs, play), credit);
    const player = new YoutubePlayer(stage);
    container.player = player;
    let index = -1;
    const notify = () => container.dispatchEvent(new CustomEvent("playback-state", { detail: { playlist, playing: player.isPlaying(), muted: player.volume() === 0 } }));
    player.ready.catch((error) => { status.textContent = error.message; });
    function play(song) {
        index = playable.findIndex((s) => s.video_id === song.video_id);
        now.textContent = `${index + 1} / ${playable.length} · ${song.title}`;
        status.textContent = "";
        if (activePlayer && activePlayer !== player) activePlayer.pause();
        activePlayer = player;
        player.load(song.video_id).catch((error) => { status.textContent = error.message; });
    }
    player.addEventListener("state", ({ detail }) => {
        if (detail.state === STATE.PLAYING && activePlayer !== player) { activePlayer?.pause(); activePlayer = player; }
        if (detail.state === STATE.ENDED) {
            if (index + 1 < playable.length) play(playable[index + 1]);
            else status.textContent = "플레이리스트 재생이 끝났어요.";
        }
        notify();
    });
    player.addEventListener("error", ({ detail }) => {
        status.textContent = detail.message;
        notify();
        if (index >= 0 && index + 1 < playable.length) setTimeout(() => { if (container.player === player) play(playable[index + 1]); }, 1500);
    });
    prev.addEventListener("click", () => play(playable[Math.max(0, index - 1)]));
    next.addEventListener("click", () => play(playable[Math.min(playable.length - 1, index + 1)]));
    all.addEventListener("click", () => play(playable[0]));
    const observer = new MutationObserver(() => {
        if (!stage.isConnected) { player.destroy(); if (container.player === player) container.player = null; if (activePlayer === player) activePlayer = null; observer.disconnect(); }
    });
    observer.observe(document.body, { childList: true, subtree: true });
}
