SET NAMES utf8mb4;

-- 1. 회원 정보 (users)
CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id VARCHAR(64) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    nickname VARCHAR(64) NOT NULL,
    tag VARCHAR(100) NULL,
    profile_image VARCHAR(500) NULL,
    role VARCHAR(16) NOT NULL DEFAULT 'USER',
    status VARCHAR(16) NOT NULL DEFAULT 'ACTIVE',
    CONSTRAINT chk_users_role CHECK (role IN ('USER', 'ADMIN')),
    CONSTRAINT chk_users_status CHECK (status IN ('ACTIVE', 'LOCKED', 'DELETED'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 2. 장르별 라운지 (lounges)
CREATE TABLE IF NOT EXISTS lounges (
    id INT AUTO_INCREMENT PRIMARY KEY,
    room VARCHAR(64) NOT NULL UNIQUE,
    name VARCHAR(100) NOT NULL,
    description VARCHAR(500) NULL,
    thumbnail_image VARCHAR(500) NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 3. 플레이리스트 (playlists) - 샘플 ID(1~8)와 겹치지 않도록 AUTO_INCREMENT=9 시작
CREATE TABLE IF NOT EXISTS playlists (
    id INT AUTO_INCREMENT PRIMARY KEY,
    owner_id INT NOT NULL,
    title VARCHAR(120) NOT NULL,
    songs MEDIUMTEXT NOT NULL,
    likes INT NOT NULL DEFAULT 0,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_playlists_likes CHECK (likes >= 0),
    INDEX idx_playlists_owner_id (owner_id),
    INDEX idx_playlists_likes (likes DESC),
    CONSTRAINT fk_playlists_owner
        FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB AUTO_INCREMENT=9 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 4. 플레이리스트 좋아요 매핑 (playlist_likes)
CREATE TABLE IF NOT EXISTS playlist_likes (
    user_id INT NOT NULL,
    playlist_id INT NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, playlist_id),
    INDEX idx_playlist_likes_playlist_id (playlist_id),
    CONSTRAINT fk_playlist_likes_user
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT fk_playlist_likes_playlist
        FOREIGN KEY (playlist_id) REFERENCES playlists(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 5. 실시간 채팅 메시지 (messages)
CREATE TABLE IF NOT EXISTS messages (
    id INT AUTO_INCREMENT PRIMARY KEY,
    room VARCHAR(64) NOT NULL,
    user_id VARCHAR(64) NOT NULL,
    nickname VARCHAR(64) NOT NULL,
    text VARCHAR(500) NOT NULL,
    created_at VARCHAR(64) NOT NULL,
    INDEX idx_messages_room_id (room, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 6. 플레이리스트 함께 듣기 방 (playlist_rooms)
CREATE TABLE IF NOT EXISTS playlist_rooms (
    id INT AUTO_INCREMENT PRIMARY KEY,
    lounge_room VARCHAR(64) NOT NULL,
    playlist_id INT NOT NULL,
    host_id INT NOT NULL,
    title VARCHAR(100) NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'ACTIVE',
    current_track_index INT NOT NULL DEFAULT 0,
    current_video_id VARCHAR(32) NULL,
    current_position_sec DOUBLE NOT NULL DEFAULT 0.0,
    is_playing TINYINT(1) NOT NULL DEFAULT 1,
    synced_at VARCHAR(64) NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT chk_playlist_rooms_status CHECK (status IN ('ACTIVE', 'PAUSED', 'CLOSED')),
    CONSTRAINT chk_playlist_rooms_playing CHECK (is_playing IN (0, 1)),
    INDEX idx_playlist_rooms_lounge (lounge_room, status),
    INDEX idx_playlist_rooms_host (host_id),
    CONSTRAINT fk_playlist_rooms_lounge
        FOREIGN KEY (lounge_room) REFERENCES lounges(room) ON DELETE CASCADE,
    CONSTRAINT fk_playlist_rooms_playlist
        FOREIGN KEY (playlist_id) REFERENCES playlists(id) ON DELETE CASCADE,
    CONSTRAINT fk_playlist_rooms_host
        FOREIGN KEY (host_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 7. 방 내부 전용 채팅 (room_messages)
CREATE TABLE IF NOT EXISTS room_messages (
    id INT AUTO_INCREMENT PRIMARY KEY,
    room_id INT NOT NULL,
    user_id VARCHAR(64) NOT NULL,
    nickname VARCHAR(64) NOT NULL,
    text VARCHAR(500) NOT NULL,
    created_at VARCHAR(64) NOT NULL,
    INDEX idx_room_messages_room_id (room_id, id),
    CONSTRAINT fk_room_messages_room
        FOREIGN KEY (room_id) REFERENCES playlist_rooms(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 8. 자동화 트리거 3종
DROP TRIGGER IF EXISTS update_playlist_timestamp;
DROP TRIGGER IF EXISTS trg_like_add;
DROP TRIGGER IF EXISTS trg_like_remove;

DELIMITER //

CREATE TRIGGER update_playlist_timestamp
BEFORE UPDATE ON playlists
FOR EACH ROW
BEGIN
    IF NEW.title <> OLD.title OR NEW.songs <> OLD.songs THEN
        SET NEW.updated_at = CURRENT_TIMESTAMP;
    END IF;
END//

CREATE TRIGGER trg_like_add
AFTER INSERT ON playlist_likes
FOR EACH ROW
BEGIN
    UPDATE playlists SET likes = likes + 1 WHERE id = NEW.playlist_id;
END//

CREATE TRIGGER trg_like_remove
AFTER DELETE ON playlist_likes
FOR EACH ROW
BEGIN
    UPDATE playlists
    SET likes = CASE WHEN likes > 0 THEN likes - 1 ELSE 0 END
    WHERE id = OLD.playlist_id;
END//

DELIMITER ;

-- 9. 기본 라운지 시드 데이터
INSERT IGNORE INTO lounges (room, name, description) VALUES
    ('ballad', '발라드', '🌙 발라드 라운지'),
    ('rnb', 'R&B', '💜 R&B 라운지'),
    ('hiphop', '힙합', '🔥 힙합 라운지'),
    ('indie', '인디', '🌿 인디 라운지');