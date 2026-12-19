-- 仅限首次初始化空的 agent_chat 开发库，使用有建表权限的本机管理员执行一次。
USE `agent_chat`;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL,
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001_auth

CREATE TABLE users (
    id VARCHAR(36) NOT NULL,
    username VARCHAR(32) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (username)
)ENGINE=InnoDB CHARSET=utf8mb4;

CREATE TABLE login_sessions (
    id VARCHAR(36) NOT NULL,
    user_id VARCHAR(36) NOT NULL,
    expires_at BIGINT NOT NULL,
    revoked BOOL NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
)ENGINE=InnoDB CHARSET=utf8mb4;

INSERT INTO alembic_version (version_num) VALUES ('0001_auth');

-- Running upgrade 0001_auth -> 0002_chats

CREATE TABLE conversations (
    id VARCHAR(36) NOT NULL,
    user_id VARCHAR(36) NOT NULL,
    mode VARCHAR(16) NOT NULL,
    head_id VARCHAR(36),
    kb_id VARCHAR(36),
    PRIMARY KEY (id),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
)ENGINE=InnoDB CHARSET=utf8mb4;

UPDATE alembic_version SET version_num='0002_chats' WHERE alembic_version.version_num = '0001_auth';
