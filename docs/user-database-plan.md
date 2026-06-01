# 用户数据库重设计 — 实现计划

> **状态：已实现** | 分支：`feature/user-database-v2` | 提交：`ace788c`
>
> **实际实现与原始设计的差异：**
> - 表名统一复数（`users`/`posts`/`comment_likes`），非设计稿单数形式
> - 帖子/评论主键保持 **TEXT** 类型（兼容既有 API 契约），非 INTEGER AUTOINCREMENT
> - 帖子点赞表名 `post_likes`（非 `user_like`），评论点赞表名 `comment_likes`（非 `comment_like`）
> - `post_store.py` 保持为唯一帖子 Store，新增 `content_store.py` 已删除
> - 所有交互 Store 内置 `_ensure_schema()` 自愈逻辑，无需手动运行迁移
> - Phase 10 前端适配：authStore/useAuth/AuthGuard 已就绪，消息通知 UI（铃铛/通知页/设置页）已完整实现。待补齐：LoginPage/RegisterPage/ProfilePage 页面组件。

**Goal:** 将现有单表用户系统重构为 10 表完整用户中心（账户/资料拆分 + 关注 + 帖子扩展 + 4 种互动 + 评论点赞），含统计分析、事务一致性、数据迁移。

**Architecture:** 保持现有 raw SQL + SQLite 模式（不引入 ORM），每个表一个 Store 类。新建 `backend/app/persistence/` 下各 store 文件，改造 `user_store.py` 和 `post_store.py`，新增 API 端点。统计冗余字段在事务内同步更新。

**Tech Stack:** Python 3.11+, SQLite (WAL), bcrypt, FastAPI, Pydantic

**设计文档:** `docs/usr_db.md`

---

## 可借鉴的开源仓库

### 1. Discourse（discourse/discourse）— 论坛架构黄金标准

- **`user_stats` 表**：与我们 `user_profile` 理念完全一致 —— user_id 一对一，存 `likes_given`、`likes_received`、`post_count`、`topic_count` 等冗余统计字段。写入时增量 `+1/-1`，偶尔通过 rake task 全量校准。
- **`user_actions` 表**：统一事件日志（`action_type` 枚举：like/reply/bookmark/mention 等），一行 = 一个动作。我们拆成了独立表（`user_like`、`user_collect` 等），但统一日志表是另一个可行思路。
- **一致性修复策略**：Discourse 有 `import:ensure_consistency` 后台任务，定期 `COUNT(*)` 校准冗余字段。我们在 Phase 7 可以借鉴这个模式。

**借鉴要点**：冗余统计设计、`user_stats` 与 `user` 分离、后台校准任务。

### 2. Lobsters（lobsters/lobsters）— 极简社交论坛

- **多态投票**：`votes` 表通过 `story_id` / `comment_id` 二选一来统一管理帖子和评论投票。我们拆成 `user_like` + `comment_like` 两张表，利弊不同。
- **评论树**：使用 `parent_comment_id` + `thread_id` + `depth` 三层实现嵌套评论。我们只用 `parent_comment_id` + 应用层限制一层回复，更简单。
- **热度排序**：`hotness` 公式（score + 时间衰减 + 标签加权），Wilson 置信区间排序评论。后续帖子排序可参考。

**借鉴要点**：极简 schema 设计哲学、防重复的唯一约束模式、热度计算。

### 3. fastapi-users（fastapi-users/fastapi-users）— Python 用户系统参考

- **可插拔认证**：JWT + cookie session 双模式，依赖注入 `get_current_user` / `get_current_superuser`。
- **用户管理 CRUD**：标准 FastAPI 路由模式（`/register`、`/login`、`/users/me`、`/users/{id}`）。
- **数据库适配**：支持 SQLAlchemy、MongoDB、Tortoise ORM 多种后端。

**借鉴要点**：FastAPI 依赖注入写法、用户路由组织、`UserManager` 封装模式。

### 4. tiangolo/full-stack-fastapi-template — FastAPI 项目结构

- **三层架构**：`models`（Pydantic schema）+ `crud`（数据访问）+ `api`（路由）。我们项目已有部分分层，但 `user_store.py` 混合了 SQL 和业务逻辑，可参考拆分。
- **Alembic 迁移**：用迁移脚本管理 schema 变更，而非手动 SQL。不过我们项目选型不用 Alembic（保持零依赖），改为手写迁移脚本。

**借鉴要点**：项目文件组织、Pydantic schema 与 DB model 分离。

---

## 文件结构

```
新增:
  backend/app/persistence/follow_store.py      — user_follow CRUD
  backend/app/persistence/collect_store.py     — user_collect CRUD
  backend/app/persistence/view_store.py        — user_view CRUD（含裁剪）
  backend/app/persistence/share_store.py       — user_share CRUD
  backend/app/persistence/comment_like_store.py — comment_like CRUD
  backend/app/persistence/stats.py             — 冗余字段事务更新工具
  backend/app/api/endpoints/follow.py          — 关注/取关/粉丝/关注列表 API
  backend/app/api/endpoints/collect.py         — 收藏/取消/收藏列表 API
  backend/app/api/endpoints/view.py            — 浏览记录 API
  backend/app/api/endpoints/share.py           — 转发 API
  backend/app/api/endpoints/social.py          — 聚合社交端点（可选）
  scripts/migrate_user_db.py                   — 数据迁移脚本
  tests/test_user_store.py                     — user + profile 测试
  tests/test_follow_store.py                   — follow 测试
  tests/test_post_store_extended.py            — post/comment 扩展字段测试
  tests/test_interaction_stores.py             — 互动表测试
  tests/test_stats.py                          — 统计一致性测试

改造:
  backend/app/persistence/user_store.py        — user/user_profile 拆分
  backend/app/persistence/post_store.py        — 新增字段，comment 扩展
  backend/app/api/endpoints/auth.py            — 适配新 user schema
  backend/app/api/endpoints/users.py           — 适配 user_profile
  backend/app/api/endpoints/admin_users.py     — 适配新 schema
  backend/app/api/routes.py                    — 注册新路由
  backend/app/models/schemas.py                — 新增/修改 Pydantic 模型
  backend/app/auth/jwt.py                      — 适配 user_id 命名
  backend/app/auth/admin.py                    — 适配新 user 表
  frontend/src/api/types.ts                    — 适配新 API 响应
```

---

## Phase 1: Schema 建立（DDL）

### Task 1.1: 编写迁移脚本 — 建表 DDL

**Files:**
- Create: `scripts/migrate_user_db_v2.py`
- Reference: `docs/usr_db.md` §2

- [ ] **Step 1: 写入完整 DDL 迁移脚本**

```python
"""
用户数据库 v2 迁移脚本
从单表 users → 10 表完整用户中心
运行: python scripts/migrate_user_db_v2.py
"""
import sqlite3
import os
from pathlib import Path

def get_db_path():
    # 与 config.py 的 APP_SQLITE_PATH 保持一致
    env_path = os.getenv("APP_SQLITE_PATH", "data/state/knowcarp.sqlite3")
    return Path(env_path)

def get_conn(db_path: Path):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

DDL = """
-- ============================================================
-- 用户模块
-- ============================================================

CREATE TABLE IF NOT EXISTS user_v2 (
    user_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    username    TEXT NOT NULL UNIQUE,
    password    TEXT NOT NULL,
    role        TEXT NOT NULL CHECK(role IN ('user','admin')) DEFAULT 'user',
    status      TEXT NOT NULL CHECK(status IN ('active','disabled')) DEFAULT 'active',
    created_at  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    last_login_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_user_v2_username ON user_v2(username);

CREATE TABLE IF NOT EXISTS user_profile (
    user_id       INTEGER PRIMARY KEY REFERENCES user_v2(user_id),
    nickname      TEXT NOT NULL DEFAULT '',
    avatar        TEXT DEFAULT '',
    bio           TEXT DEFAULT '',
    like_num      INTEGER NOT NULL DEFAULT 0,
    collect_num   INTEGER NOT NULL DEFAULT 0,
    post_count    INTEGER NOT NULL DEFAULT 0,
    follow_count  INTEGER NOT NULL DEFAULT 0,
    fan_count     INTEGER NOT NULL DEFAULT 0,
    updated_at    TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- ============================================================
-- 社交模块
-- ============================================================

CREATE TABLE IF NOT EXISTS user_follow (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        INTEGER NOT NULL REFERENCES user_v2(user_id),
    follow_user_id INTEGER NOT NULL REFERENCES user_v2(user_id),
    created_at     TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_follow_uid_fid ON user_follow(user_id, follow_user_id);
CREATE INDEX IF NOT EXISTS idx_follow_fid ON user_follow(follow_user_id);

-- ============================================================
-- 内容模块
-- ============================================================

CREATE TABLE IF NOT EXISTS post_v2 (
    post_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL REFERENCES user_v2(user_id),
    board         TEXT NOT NULL,
    title         TEXT NOT NULL,
    content       TEXT NOT NULL,
    view_count    INTEGER NOT NULL DEFAULT 0,
    like_count    INTEGER NOT NULL DEFAULT 0,
    collect_count INTEGER NOT NULL DEFAULT 0,
    share_count   INTEGER NOT NULL DEFAULT 0,
    comment_count INTEGER NOT NULL DEFAULT 0,
    status        TEXT NOT NULL CHECK(status IN ('published','deleted')) DEFAULT 'published',
    created_at    TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at    TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE INDEX IF NOT EXISTS idx_post_v2_user ON post_v2(user_id);
CREATE INDEX IF NOT EXISTS idx_post_v2_board ON post_v2(board);
CREATE INDEX IF NOT EXISTS idx_post_v2_created ON post_v2(created_at DESC);

CREATE TABLE IF NOT EXISTS post_comment_v2 (
    comment_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id           INTEGER NOT NULL REFERENCES post_v2(post_id),
    user_id           INTEGER NOT NULL REFERENCES user_v2(user_id),
    parent_comment_id INTEGER REFERENCES post_comment_v2(comment_id),
    content           TEXT NOT NULL,
    like_count        INTEGER NOT NULL DEFAULT 0,
    status            TEXT NOT NULL CHECK(status IN ('published','deleted')) DEFAULT 'published',
    created_at        TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE INDEX IF NOT EXISTS idx_comment_v2_post ON post_comment_v2(post_id);
CREATE INDEX IF NOT EXISTS idx_comment_v2_parent ON post_comment_v2(parent_comment_id);

-- ============================================================
-- 互动模块
-- ============================================================

CREATE TABLE IF NOT EXISTS comment_like (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES user_v2(user_id),
    comment_id INTEGER NOT NULL REFERENCES post_comment_v2(comment_id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_clike_uid_cid ON comment_like(user_id, comment_id);
CREATE INDEX IF NOT EXISTS idx_clike_cid ON comment_like(comment_id);

CREATE TABLE IF NOT EXISTS user_like_v2 (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES user_v2(user_id),
    post_id    INTEGER NOT NULL REFERENCES post_v2(post_id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_ulike_uid_pid ON user_like_v2(user_id, post_id);
CREATE INDEX IF NOT EXISTS idx_ulike_pid ON user_like_v2(post_id);

CREATE TABLE IF NOT EXISTS user_collect (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES user_v2(user_id),
    post_id    INTEGER NOT NULL REFERENCES post_v2(post_id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_collect_uid_pid ON user_collect(user_id, post_id);
CREATE INDEX IF NOT EXISTS idx_collect_pid ON user_collect(post_id);

CREATE TABLE IF NOT EXISTS user_view (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES user_v2(user_id),
    post_id    INTEGER NOT NULL REFERENCES post_v2(post_id),
    viewed_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_view_uid_pid ON user_view(user_id, post_id);

CREATE TABLE IF NOT EXISTS user_share (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES user_v2(user_id),
    post_id    INTEGER NOT NULL REFERENCES post_v2(post_id),
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_share_uid_pid ON user_share(user_id, post_id);
"""

def migrate():
    db_path = get_db_path()
    conn = get_conn(db_path)
    try:
        conn.executescript(DDL)
        conn.commit()
        print(f"[OK] 10 tables created in {db_path}")
    except Exception as e:
        conn.rollback()
        print(f"[FAIL] {e}")
        raise
    finally:
        conn.close()

if __name__ == "__main__":
    migrate()
```

- [ ] **Step 2: 执行建表**

```bash
python scripts/migrate_user_db_v2.py
```

Expected: `[OK] 10 tables created in data/state/knowcarp.sqlite3`

- [ ] **Step 3: 验证表结构**

```bash
python -c "
import sqlite3
conn = sqlite3.connect('data/state/knowcarp.sqlite3')
tables = conn.execute(\"SELECT name FROM sqlite_master WHERE type='table' AND name LIKE '%v2%' OR name IN ('user_profile','user_follow','user_collect','user_view','user_share','comment_like')\").fetchall()
for t in tables: print(t[0])
conn.close()
"
```

Expected: 输出 10 个新表名。

- [ ] **Step 4: Commit**

```bash
git add scripts/migrate_user_db_v2.py
git commit -m "feat(db): add v2 migration script with 10-table DDL"
```

---

## Phase 2: 统计工具层

### Task 2.1: 编写 stats 事务工具

**Files:**
- Create: `backend/app/persistence/stats.py`

- [ ] **Step 1: 写入 stats 工具模块**

```python
"""
冗余统计字段的事务内更新工具。

所有互动写入必须通过此模块更新关联的统计字段，保证：
1. 互动记录 INSERT/DELETE 与统计 +1/-1 在同一事务内
2. 提供校准函数用于后台修复计数偏移（参考 Discourse ensure_consistency）
"""
import sqlite3
from typing import Optional


def incr_post_like(conn: sqlite3.Connection, post_id: int) -> None:
    """帖子点赞 +1，同时给作者 profile.like_num +1"""
    conn.execute("UPDATE post_v2 SET like_count = like_count + 1 WHERE post_id = ?", (post_id,))
    row = conn.execute("SELECT user_id FROM post_v2 WHERE post_id = ?", (post_id,)).fetchone()
    if row:
        conn.execute("UPDATE user_profile SET like_num = like_num + 1, updated_at = datetime('now','localtime') WHERE user_id = ?", (row[0],))


def decr_post_like(conn: sqlite3.Connection, post_id: int) -> None:
    """帖子取消点赞 -1"""
    conn.execute("UPDATE post_v2 SET like_count = MAX(0, like_count - 1) WHERE post_id = ?", (post_id,))
    row = conn.execute("SELECT user_id FROM post_v2 WHERE post_id = ?", (post_id,)).fetchone()
    if row:
        conn.execute("UPDATE user_profile SET like_num = MAX(0, like_num - 1), updated_at = datetime('now','localtime') WHERE user_id = ?", (row[0],))


def incr_post_collect(conn: sqlite3.Connection, post_id: int) -> None:
    conn.execute("UPDATE post_v2 SET collect_count = collect_count + 1 WHERE post_id = ?", (post_id,))
    row = conn.execute("SELECT user_id FROM post_v2 WHERE post_id = ?", (post_id,)).fetchone()
    if row:
        conn.execute("UPDATE user_profile SET collect_num = collect_num + 1, updated_at = datetime('now','localtime') WHERE user_id = ?", (row[0],))


def decr_post_collect(conn: sqlite3.Connection, post_id: int) -> None:
    conn.execute("UPDATE post_v2 SET collect_count = MAX(0, collect_count - 1) WHERE post_id = ?", (post_id,))
    row = conn.execute("SELECT user_id FROM post_v2 WHERE post_id = ?", (post_id,)).fetchone()
    if row:
        conn.execute("UPDATE user_profile SET collect_num = MAX(0, collect_num - 1), updated_at = datetime('now','localtime') WHERE user_id = ?", (row[0],))


def incr_post_share(conn: sqlite3.Connection, post_id: int) -> None:
    conn.execute("UPDATE post_v2 SET share_count = share_count + 1 WHERE post_id = ?", (post_id,))


def incr_post_comment(conn: sqlite3.Connection, post_id: int) -> None:
    conn.execute("UPDATE post_v2 SET comment_count = comment_count + 1 WHERE post_id = ?", (post_id,))


def decr_post_comment(conn: sqlite3.Connection, post_id: int) -> None:
    conn.execute("UPDATE post_v2 SET comment_count = MAX(0, comment_count - 1) WHERE post_id = ?", (post_id,))


def incr_post_view(conn: sqlite3.Connection, post_id: int) -> None:
    """直接 +1，调用方自行做去重冷却"""
    conn.execute("UPDATE post_v2 SET view_count = view_count + 1 WHERE post_id = ?", (post_id,))


def incr_comment_like(conn: sqlite3.Connection, comment_id: int) -> None:
    conn.execute("UPDATE post_comment_v2 SET like_count = like_count + 1 WHERE comment_id = ?", (comment_id,))


def decr_comment_like(conn: sqlite3.Connection, comment_id: int) -> None:
    conn.execute("UPDATE post_comment_v2 SET like_count = MAX(0, like_count - 1) WHERE comment_id = ?", (comment_id,))


def incr_follow_counts(conn: sqlite3.Connection, follower_id: int, followed_id: int) -> None:
    conn.execute("UPDATE user_profile SET follow_count = follow_count + 1, updated_at = datetime('now','localtime') WHERE user_id = ?", (follower_id,))
    conn.execute("UPDATE user_profile SET fan_count = fan_count + 1, updated_at = datetime('now','localtime') WHERE user_id = ?", (followed_id,))


def decr_follow_counts(conn: sqlite3.Connection, follower_id: int, followed_id: int) -> None:
    conn.execute("UPDATE user_profile SET follow_count = MAX(0, follow_count - 1), updated_at = datetime('now','localtime') WHERE user_id = ?", (follower_id,))
    conn.execute("UPDATE user_profile SET fan_count = MAX(0, fan_count - 1), updated_at = datetime('now','localtime') WHERE user_id = ?", (followed_id,))


def incr_user_post_count(conn: sqlite3.Connection, user_id: int) -> None:
    conn.execute("UPDATE user_profile SET post_count = post_count + 1, updated_at = datetime('now','localtime') WHERE user_id = ?", (user_id,))


def decr_user_post_count(conn: sqlite3.Connection, user_id: int) -> None:
    conn.execute("UPDATE user_profile SET post_count = MAX(0, post_count - 1), updated_at = datetime('now','localtime') WHERE user_id = ?", (user_id,))


# ---- 校准函数（Discourse ensure_consistency 模式）----

def recalibrate_post_like_count(conn: sqlite3.Connection, post_id: int) -> None:
    """用 user_like_v2 实际行数校准 post_v2.like_count"""
    real = conn.execute("SELECT COUNT(*) FROM user_like_v2 WHERE post_id = ?", (post_id,)).fetchone()[0]
    conn.execute("UPDATE post_v2 SET like_count = ? WHERE post_id = ?", (real, post_id))


def recalibrate_user_profile(conn: sqlite3.Connection, user_id: int) -> None:
    """全量重算 user_profile 所有统计字段"""
    like_num = conn.execute(
        "SELECT COALESCE(SUM(p.like_count),0) FROM post_v2 p WHERE p.user_id = ? AND p.status='published'",
        (user_id,)
    ).fetchone()[0]
    collect_num = conn.execute(
        "SELECT COALESCE(SUM(p.collect_count),0) FROM post_v2 p WHERE p.user_id = ? AND p.status='published'",
        (user_id,)
    ).fetchone()[0]
    post_count = conn.execute(
        "SELECT COUNT(*) FROM post_v2 WHERE user_id = ? AND status='published'",
        (user_id,)
    ).fetchone()[0]
    follow_count = conn.execute(
        "SELECT COUNT(*) FROM user_follow WHERE user_id = ?", (user_id,)
    ).fetchone()[0]
    fan_count = conn.execute(
        "SELECT COUNT(*) FROM user_follow WHERE follow_user_id = ?", (user_id,)
    ).fetchone()[0]
    conn.execute(
        """UPDATE user_profile
           SET like_num=?, collect_num=?, post_count=?, follow_count=?, fan_count=?,
               updated_at=datetime('now','localtime')
           WHERE user_id=?""",
        (like_num, collect_num, post_count, follow_count, fan_count, user_id)
    )
```

- [ ] **Step 2: Commit**

```bash
git add backend/app/persistence/stats.py
git commit -m "feat(db): add stats utility for transactional counter updates"
```

---

## Phase 3: 用户模块改造（user + user_profile）

### Task 3.1: 重写 user_store.py

**Files:**
- Modify: `backend/app/persistence/user_store.py`
- Test: `tests/test_user_store.py`（新建）

- [ ] **Step 1: 编写测试（TDD）**

```python
# tests/test_user_store.py
import pytest
import sqlite3
import os
from pathlib import Path

# 使用临时数据库
TEST_DB = Path("data/state/test_user_v2.sqlite3")

@pytest.fixture
def conn():
    TEST_DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(TEST_DB))
    c.execute("PRAGMA foreign_keys=ON")
    # 建表
    import importlib
    spec = importlib.util.spec_from_file_location("migrate", "scripts/migrate_user_db_v2.py")
    # 简化：直接执行 DDL
    from scripts.migrate_user_db_v2 import DDL
    c.executescript(DDL)
    yield c
    c.close()
    TEST_DB.unlink(missing_ok=True)


def test_create_user_also_creates_profile(conn):
    """创建用户时同时创建 profile 行"""
    from backend.app.persistence.user_store import UserStore
    store = UserStore(conn)

    user = store.create("testuser", "password123", display_name="测试用户")
    assert user.username == "testuser"
    assert user.role == "user"
    assert user.status == "active"

    profile = store.get_profile(user.user_id)
    assert profile is not None
    assert profile.nickname == "测试用户"
    assert profile.like_num == 0
    assert profile.post_count == 0


def test_get_by_username(conn):
    from backend.app.persistence.user_store import UserStore
    store = UserStore(conn)
    store.create("alice", "pw123")
    user = store.get_by_username("alice")
    assert user is not None
    assert user.username == "alice"


def test_duplicate_username_raises(conn):
    from backend.app.persistence.user_store import UserStore
    store = UserStore(conn)
    store.create("bob", "pw123")
    with pytest.raises(ValueError, match="already exists"):
        store.create("bob", "pw456")


def test_update_profile(conn):
    from backend.app.persistence.user_store import UserStore
    store = UserStore(conn)
    user = store.create("charlie", "pw123")
    store.update_profile(user.user_id, nickname="查理", bio="hello")
    profile = store.get_profile(user.user_id)
    assert profile.nickname == "查理"
    assert profile.bio == "hello"
```

- [ ] **Step 2: 运行测试确认失败**

```bash
pytest tests/test_user_store.py -v
```

Expected: FAIL（UserStore 还是旧代码）

- [ ] **Step 3: 重写 user_store.py**

```python
"""
用户账户 + 个人资料持久化层 v2
拆分为 user_v2 表（登录字段）和 user_profile 表（展示/统计字段）
"""
import sqlite3
from dataclasses import dataclass
from typing import Optional, List, Tuple
import bcrypt


@dataclass(frozen=True)
class UserRow:
    user_id: int
    username: str
    password: str  # bcrypt hash
    role: str
    status: str
    created_at: str
    updated_at: str
    last_login_at: Optional[str]


@dataclass(frozen=True)
class ProfileRow:
    user_id: int
    nickname: str
    avatar: str
    bio: str
    like_num: int
    collect_num: int
    post_count: int
    follow_count: int
    fan_count: int
    updated_at: str


class UserStore:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    # ---- user_v2 CRUD ----

    def create(self, username: str, password: str, display_name: str = "", role: str = "user") -> UserRow:
        hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")
        try:
            cur = self.conn.execute(
                """INSERT INTO user_v2 (username, password, role)
                   VALUES (?, ?, ?)""",
                (username, hashed, role)
            )
            user_id = cur.lastrowid
            # 同步创建 profile
            self.conn.execute(
                """INSERT INTO user_profile (user_id, nickname)
                   VALUES (?, ?)""",
                (user_id, display_name or username)
            )
            self.conn.commit()
            return self.get_by_id(user_id)
        except sqlite3.IntegrityError:
            raise ValueError(f"Username '{username}' already exists")

    def get_by_id(self, user_id: int) -> Optional[UserRow]:
        row = self.conn.execute(
            "SELECT user_id, username, password, role, status, created_at, updated_at, last_login_at FROM user_v2 WHERE user_id = ?",
            (user_id,)
        ).fetchone()
        return UserRow(*row) if row else None

    def get_by_username(self, username: str) -> Optional[UserRow]:
        row = self.conn.execute(
            "SELECT user_id, username, password, role, status, created_at, updated_at, last_login_at FROM user_v2 WHERE username = ?",
            (username,)
        ).fetchone()
        return UserRow(*row) if row else None

    def update(self, user_id: int, **kwargs) -> bool:
        allowed = {"password", "role", "status"}
        updates = {k: v for k, v in kwargs.items() if k in allowed and v is not None}
        if not updates:
            return False
        if "password" in updates:
            updates["password"] = bcrypt.hashpw(updates["password"].encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        values = list(updates.values()) + [user_id]
        self.conn.execute(
            f"UPDATE user_v2 SET {set_clause}, updated_at = datetime('now','localtime') WHERE user_id = ?",
            values
        )
        self.conn.commit()
        return True

    def record_login(self, user_id: int) -> None:
        self.conn.execute(
            "UPDATE user_v2 SET last_login_at = datetime('now','localtime') WHERE user_id = ?",
            (user_id,)
        )
        self.conn.commit()

    def list(self, page: int = 1, page_size: int = 20, search: str = "",
             status: Optional[str] = None, role: Optional[str] = None) -> Tuple[List[UserRow], int]:
        where = ["1=1"]
        params = []
        if search:
            where.append("username LIKE ?")
            params.append(f"%{search}%")
        if status:
            where.append("status = ?")
            params.append(status)
        if role:
            where.append("role = ?")
            params.append(role)

        count = self.conn.execute(
            f"SELECT COUNT(*) FROM user_v2 WHERE {' AND '.join(where)}", params
        ).fetchone()[0]

        offset = (page - 1) * page_size
        rows = self.conn.execute(
            f"SELECT user_id, username, password, role, status, created_at, updated_at, last_login_at FROM user_v2 WHERE {' AND '.join(where)} ORDER BY created_at DESC LIMIT ? OFFSET ?",
            params + [page_size, offset]
        ).fetchall()
        return [UserRow(*r) for r in rows], count

    def disable(self, user_id: int) -> bool:
        self.conn.execute(
            "UPDATE user_v2 SET status = 'disabled', updated_at = datetime('now','localtime') WHERE user_id = ?",
            (user_id,)
        )
        self.conn.commit()
        return True

    # ---- user_profile CRUD ----

    def get_profile(self, user_id: int) -> Optional[ProfileRow]:
        row = self.conn.execute(
            "SELECT user_id, nickname, avatar, bio, like_num, collect_num, post_count, follow_count, fan_count, updated_at FROM user_profile WHERE user_id = ?",
            (user_id,)
        ).fetchone()
        return ProfileRow(*row) if row else None

    def update_profile(self, user_id: int, **kwargs) -> bool:
        allowed = {"nickname", "avatar", "bio"}
        updates = {k: v for k, v in kwargs.items() if k in allowed and v is not None}
        if not updates:
            return False
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        values = list(updates.values()) + [user_id]
        self.conn.execute(
            f"UPDATE user_profile SET {set_clause}, updated_at = datetime('now','localtime') WHERE user_id = ?",
            values
        )
        self.conn.commit()
        return True

    # ---- 管理员初始化（兼容旧 ensure_admin）----

    def ensure_admin(self, username: str, password: str) -> None:
        existing = self.get_by_username(username)
        if existing:
            self.update(existing.user_id, password=password, role="admin")
        else:
            self.create(username, password, display_name="管理员", role="admin")


# 模块级单例（后续由 app 生命周期注入 conn）
user_store = None

def init_user_store(conn: sqlite3.Connection) -> UserStore:
    global user_store
    user_store = UserStore(conn)
    return user_store
```

- [ ] **Step 4: 运行测试确认通过**

```bash
pytest tests/test_user_store.py -v
```

Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/persistence/user_store.py tests/test_user_store.py
git commit -m "feat(user): refactor user_store for user/profile split with TDD"
```

---

## Phase 4: 社交模块（user_follow）

### Task 4.1: 实现 follow_store.py + API

**Files:**
- Create: `backend/app/persistence/follow_store.py`
- Create: `backend/app/api/endpoints/follow.py`
- Test: `tests/test_follow_store.py`

- [ ] **Step 1: 编写 follow_store 测试**

```python
# tests/test_follow_store.py
import pytest
import sqlite3
from pathlib import Path

TEST_DB = Path("data/state/test_follow.sqlite3")

@pytest.fixture
def conn():
    TEST_DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(TEST_DB))
    c.execute("PRAGMA foreign_keys=ON")
    from scripts.migrate_user_db_v2 import DDL
    c.executescript(DDL)
    # 创建测试用户
    import bcrypt
    hashed = bcrypt.hashpw(b"pw", bcrypt.gensalt(rounds=4)).decode()
    c.execute("INSERT INTO user_v2(user_id,username,password) VALUES (1,'a',?)", (hashed,))
    c.execute("INSERT INTO user_profile(user_id,nickname) VALUES (1,'A')")
    c.execute("INSERT INTO user_v2(user_id,username,password) VALUES (2,'b',?)", (hashed,))
    c.execute("INSERT INTO user_profile(user_id,nickname) VALUES (2,'B')")
    c.commit()
    yield c
    c.close()
    TEST_DB.unlink(missing_ok=True)


def test_follow_and_unfollow(conn):
    from backend.app.persistence.follow_store import FollowStore
    store = FollowStore(conn)

    # 关注
    store.follow(user_id=1, follow_user_id=2)
    assert store.is_following(1, 2) is True

    # 粉丝数
    profile = conn.execute("SELECT fan_count FROM user_profile WHERE user_id=2").fetchone()
    assert profile[0] == 1

    # 取关
    store.unfollow(1, 2)
    assert store.is_following(1, 2) is False
    profile = conn.execute("SELECT fan_count FROM user_profile WHERE user_id=2").fetchone()
    assert profile[0] == 0


def test_duplicate_follow_ignored(conn):
    from backend.app.persistence.follow_store import FollowStore
    store = FollowStore(conn)
    store.follow(1, 2)
    store.follow(1, 2)  # 不抛异常
    followers = store.get_followers(2)
    assert len(followers) == 1


def test_following_list(conn):
    from backend.app.persistence.follow_store import FollowStore
    store = FollowStore(conn)
    store.follow(1, 2)
    following = store.get_following(1)
    assert len(following) == 1
    assert following[0]["user_id"] == 2


def test_follower_list(conn):
    from backend.app.persistence.follow_store import FollowStore
    store = FollowStore(conn)
    store.follow(1, 2)
    followers = store.get_followers(2)
    assert len(followers) == 1
    assert followers[0]["user_id"] == 1


def test_self_follow_prevented(conn):
    from backend.app.persistence.follow_store import FollowStore
    store = FollowStore(conn)
    with pytest.raises(ValueError, match="cannot follow yourself"):
        store.follow(1, 1)
```

- [ ] **Step 2: 实现 follow_store.py**

```python
import sqlite3
from typing import List, Dict
from backend.app.persistence.stats import incr_follow_counts, decr_follow_counts


class FollowStore:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def follow(self, user_id: int, follow_user_id: int) -> None:
        if user_id == follow_user_id:
            raise ValueError("Cannot follow yourself")
        try:
            self.conn.execute(
                "INSERT INTO user_follow (user_id, follow_user_id) VALUES (?, ?)",
                (user_id, follow_user_id)
            )
            incr_follow_counts(self.conn, user_id, follow_user_id)
            self.conn.commit()
        except sqlite3.IntegrityError:
            pass  # 已关注，静默忽略

    def unfollow(self, user_id: int, follow_user_id: int) -> None:
        cur = self.conn.execute(
            "DELETE FROM user_follow WHERE user_id = ? AND follow_user_id = ?",
            (user_id, follow_user_id)
        )
        if cur.rowcount > 0:
            decr_follow_counts(self.conn, user_id, follow_user_id)
            self.conn.commit()

    def is_following(self, user_id: int, follow_user_id: int) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM user_follow WHERE user_id = ? AND follow_user_id = ?",
            (user_id, follow_user_id)
        ).fetchone()
        return row is not None

    def get_following(self, user_id: int, page: int = 1, page_size: int = 20) -> List[Dict]:
        offset = (page - 1) * page_size
        rows = self.conn.execute(
            """SELECT u.user_id, u.username, p.nickname, p.avatar, f.created_at
               FROM user_follow f
               JOIN user_v2 u ON u.user_id = f.follow_user_id
               JOIN user_profile p ON p.user_id = f.follow_user_id
               WHERE f.user_id = ?
               ORDER BY f.created_at DESC LIMIT ? OFFSET ?""",
            (user_id, page_size, offset)
        ).fetchall()
        return [{"user_id": r[0], "username": r[1], "nickname": r[2], "avatar": r[3], "created_at": r[4]} for r in rows]

    def get_followers(self, user_id: int, page: int = 1, page_size: int = 20) -> List[Dict]:
        offset = (page - 1) * page_size
        rows = self.conn.execute(
            """SELECT u.user_id, u.username, p.nickname, p.avatar, f.created_at
               FROM user_follow f
               JOIN user_v2 u ON u.user_id = f.user_id
               JOIN user_profile p ON p.user_id = f.user_id
               WHERE f.follow_user_id = ?
               ORDER BY f.created_at DESC LIMIT ? OFFSET ?""",
            (user_id, page_size, offset)
        ).fetchall()
        return [{"user_id": r[0], "username": r[1], "nickname": r[2], "avatar": r[3], "created_at": r[4]} for r in rows]
```

- [ ] **Step 3: 实现 follow API 端点**

```python
# backend/app/api/endpoints/follow.py
from fastapi import APIRouter, Depends, Query, HTTPException
from backend.app.api.dependencies import get_current_user
from backend.app.persistence.follow_store import FollowStore

router = APIRouter(prefix="/social", tags=["social"])


def get_follow_store() -> FollowStore:
    from backend.app.persistence.user_store import user_store
    return FollowStore(user_store.conn)


@router.post("/follow/{target_user_id}")
def follow_user(
    target_user_id: int,
    current_user = Depends(get_current_user),
    store: FollowStore = Depends(get_follow_store)
):
    if current_user.status != "active":
        raise HTTPException(403, "Account disabled")
    store.follow(current_user.user_id, target_user_id)
    return {"ok": True}


@router.delete("/follow/{target_user_id}")
def unfollow_user(
    target_user_id: int,
    current_user = Depends(get_current_user),
    store: FollowStore = Depends(get_follow_store)
):
    store.unfollow(current_user.user_id, target_user_id)
    return {"ok": True}


@router.get("/following/{user_id}")
def list_following(
    user_id: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, le=100),
    store: FollowStore = Depends(get_follow_store)
):
    return {"items": store.get_following(user_id, page, page_size), "page": page, "page_size": page_size}


@router.get("/followers/{user_id}")
def list_followers(
    user_id: int,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, le=100),
    store: FollowStore = Depends(get_follow_store)
):
    return {"items": store.get_followers(user_id, page, page_size), "page": page, "page_size": page_size}


@router.get("/following/check/{target_user_id}")
def check_following(
    target_user_id: int,
    current_user = Depends(get_current_user),
    store: FollowStore = Depends(get_follow_store)
):
    return {"is_following": store.is_following(current_user.user_id, target_user_id)}
```

- [ ] **Step 4: 运行测试**

```bash
pytest tests/test_follow_store.py -v
```

- [ ] **Step 5: Commit**

```bash
git add backend/app/persistence/follow_store.py backend/app/api/endpoints/follow.py tests/test_follow_store.py
git commit -m "feat(social): add follow/unfollow store and API with TDD"
```

---

## Phase 5: 互动模块（collect, view, share, comment_like）

### Task 5.1: collect、view、share、comment_like store

**Files:**
- Create: `backend/app/persistence/collect_store.py`
- Create: `backend/app/persistence/view_store.py`
- Create: `backend/app/persistence/share_store.py`
- Create: `backend/app/persistence/comment_like_store.py`
- Create: `backend/app/api/endpoints/collect.py`
- Test: `tests/test_interaction_stores.py`

- [ ] **Step 1: 编写互动 store 测试**

```python
# tests/test_interaction_stores.py
import pytest
import sqlite3
from pathlib import Path
import bcrypt

TEST_DB = Path("data/state/test_interactions.sqlite3")

@pytest.fixture
def conn():
    TEST_DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(TEST_DB))
    c.execute("PRAGMA foreign_keys=ON")
    from scripts.migrate_user_db_v2 import DDL
    c.executescript(DDL)
    hashed = bcrypt.hashpw(b"pw", bcrypt.gensalt(rounds=4)).decode()
    c.execute("INSERT INTO user_v2(user_id,username,password) VALUES(1,'u1',?)", (hashed,))
    c.execute("INSERT INTO user_profile(user_id,nickname) VALUES(1,'U1')")
    c.execute("INSERT INTO post_v2(post_id,user_id,board,title,content) VALUES(1,1,'chat','Test','Hello')")
    c.execute("INSERT INTO post_comment_v2(comment_id,post_id,user_id,content) VALUES(1,1,1,'Nice')")
    c.commit()
    yield c
    c.close()
    TEST_DB.unlink(missing_ok=True)


class TestCollectStore:
    def test_collect_and_uncolllect(self, conn):
        from backend.app.persistence.collect_store import CollectStore
        store = CollectStore(conn)
        store.collect(1, 1)
        assert store.is_collected(1, 1) is True
        # 验证冗余计数
        post = conn.execute("SELECT collect_count FROM post_v2 WHERE post_id=1").fetchone()
        assert post[0] == 1
        store.uncollect(1, 1)
        assert store.is_collected(1, 1) is False
        post = conn.execute("SELECT collect_count FROM post_v2 WHERE post_id=1").fetchone()
        assert post[0] == 0

    def test_duplicate_collect(self, conn):
        from backend.app.persistence.collect_store import CollectStore
        store = CollectStore(conn)
        store.collect(1, 1)
        store.collect(1, 1)  # no error
        assert len(store.get_collections(1)) == 1


class TestViewStore:
    def test_record_view(self, conn):
        from backend.app.persistence.view_store import ViewStore
        store = ViewStore(conn)
        store.record(1, 1)
        history = store.get_history(1)
        assert len(history) == 1

    def test_revisit_updates_timestamp(self, conn):
        from backend.app.persistence.view_store import ViewStore
        store = ViewStore(conn)
        store.record(1, 1)
        first = store.get_history(1)[0]["viewed_at"]
        import time
        time.sleep(1.1)  # SQLite 秒级精度
        store.record(1, 1)
        second = store.get_history(1)[0]["viewed_at"]
        assert second != first
        assert len(store.get_history(1)) == 1  # 不新增


class TestCommentLikeStore:
    def test_like_and_unlike(self, conn):
        from backend.app.persistence.comment_like_store import CommentLikeStore
        store = CommentLikeStore(conn)
        store.like(1, 1)
        assert store.is_liked(1, 1) is True
        comment = conn.execute("SELECT like_count FROM post_comment_v2 WHERE comment_id=1").fetchone()
        assert comment[0] == 1
        store.unlike(1, 1)
        assert store.is_liked(1, 1) is False


class TestShareStore:
    def test_share(self, conn):
        from backend.app.persistence.share_store import ShareStore
        store = ShareStore(conn)
        store.share(1, 1)
        shares = store.get_shares(1)
        assert len(shares) == 1
        post = conn.execute("SELECT share_count FROM post_v2 WHERE post_id=1").fetchone()
        assert post[0] == 1
```

- [ ] **Step 2: 实现 4 个 store**

```python
# backend/app/persistence/collect_store.py
import sqlite3
from typing import List, Dict
from backend.app.persistence.stats import incr_post_collect, decr_post_collect

class CollectStore:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def collect(self, user_id: int, post_id: int) -> None:
        try:
            self.conn.execute("INSERT INTO user_collect(user_id, post_id) VALUES(?,?)", (user_id, post_id))
            incr_post_collect(self.conn, post_id)
            self.conn.commit()
        except sqlite3.IntegrityError:
            pass

    def uncollect(self, user_id: int, post_id: int) -> None:
        cur = self.conn.execute("DELETE FROM user_collect WHERE user_id=? AND post_id=?", (user_id, post_id))
        if cur.rowcount > 0:
            decr_post_collect(self.conn, post_id)
            self.conn.commit()

    def is_collected(self, user_id: int, post_id: int) -> bool:
        row = self.conn.execute("SELECT 1 FROM user_collect WHERE user_id=? AND post_id=?", (user_id, post_id)).fetchone()
        return row is not None

    def get_collections(self, user_id: int, page: int = 1, page_size: int = 20) -> List[Dict]:
        offset = (page - 1) * page_size
        rows = self.conn.execute(
            """SELECT p.post_id, p.title, p.board, p.user_id, c.created_at
               FROM user_collect c JOIN post_v2 p ON p.post_id = c.post_id
               WHERE c.user_id=? ORDER BY c.created_at DESC LIMIT ? OFFSET ?""",
            (user_id, page_size, offset)
        ).fetchall()
        return [{"post_id": r[0], "title": r[1], "board": r[2], "author_user_id": r[3], "collected_at": r[4]} for r in rows]
```

```python
# backend/app/persistence/view_store.py
import sqlite3
from typing import List, Dict

MAX_VIEWS_PER_USER = 100

class ViewStore:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def record(self, user_id: int, post_id: int) -> None:
        cur = self.conn.execute(
            "UPDATE user_view SET viewed_at = datetime('now','localtime') WHERE user_id=? AND post_id=?",
            (user_id, post_id)
        )
        if cur.rowcount == 0:
            self.conn.execute(
                "INSERT INTO user_view(user_id, post_id) VALUES(?,?)", (user_id, post_id)
            )
        # 裁剪
        count = self.conn.execute("SELECT COUNT(*) FROM user_view WHERE user_id=?", (user_id,)).fetchone()[0]
        if count > MAX_VIEWS_PER_USER:
            self.conn.execute(
                """DELETE FROM user_view WHERE id IN (
                   SELECT id FROM user_view WHERE user_id=? ORDER BY viewed_at ASC LIMIT ?
                )""",
                (user_id, count - MAX_VIEWS_PER_USER)
            )
        self.conn.commit()

    def get_history(self, user_id: int, limit: int = 20) -> List[Dict]:
        rows = self.conn.execute(
            """SELECT p.post_id, p.title, p.board, v.viewed_at
               FROM user_view v JOIN post_v2 p ON p.post_id = v.post_id
               WHERE v.user_id=? AND p.status='published'
               ORDER BY v.viewed_at DESC LIMIT ?""",
            (user_id, limit)
        ).fetchall()
        return [{"post_id": r[0], "title": r[1], "board": r[2], "viewed_at": r[3]} for r in rows]
```

```python
# backend/app/persistence/share_store.py
import sqlite3
from typing import List, Dict
from backend.app.persistence.stats import incr_post_share

class ShareStore:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def share(self, user_id: int, post_id: int) -> None:
        try:
            self.conn.execute("INSERT INTO user_share(user_id, post_id) VALUES(?,?)", (user_id, post_id))
            incr_post_share(self.conn, post_id)
            self.conn.commit()
        except sqlite3.IntegrityError:
            pass

    def get_shares(self, user_id: int, page: int = 1, page_size: int = 20) -> List[Dict]:
        offset = (page - 1) * page_size
        rows = self.conn.execute(
            """SELECT p.post_id, p.title, p.board, s.created_at
               FROM user_share s JOIN post_v2 p ON p.post_id = s.post_id
               WHERE s.user_id=? ORDER BY s.created_at DESC LIMIT ? OFFSET ?""",
            (user_id, page_size, offset)
        ).fetchall()
        return [{"post_id": r[0], "title": r[1], "board": r[2], "shared_at": r[3]} for r in rows]
```

```python
# backend/app/persistence/comment_like_store.py
import sqlite3
from backend.app.persistence.stats import incr_comment_like, decr_comment_like

class CommentLikeStore:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def like(self, user_id: int, comment_id: int) -> None:
        try:
            self.conn.execute("INSERT INTO comment_like(user_id, comment_id) VALUES(?,?)", (user_id, comment_id))
            incr_comment_like(self.conn, comment_id)
            self.conn.commit()
        except sqlite3.IntegrityError:
            pass

    def unlike(self, user_id: int, comment_id: int) -> None:
        cur = self.conn.execute("DELETE FROM comment_like WHERE user_id=? AND comment_id=?", (user_id, comment_id))
        if cur.rowcount > 0:
            decr_comment_like(self.conn, comment_id)
            self.conn.commit()

    def is_liked(self, user_id: int, comment_id: int) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM comment_like WHERE user_id=? AND comment_id=?", (user_id, comment_id)
        ).fetchone()
        return row is not None
```

- [ ] **Step 3: 运行测试**

```bash
pytest tests/test_interaction_stores.py -v
```

- [ ] **Step 4: Commit**

```bash
git add backend/app/persistence/collect_store.py backend/app/persistence/view_store.py backend/app/persistence/share_store.py backend/app/persistence/comment_like_store.py tests/test_interaction_stores.py
git commit -m "feat(interactions): add collect/view/share/comment_like stores with TDD"
```

---

## Phase 6: 帖子 + 评论改造

### Task 6.1: 扩展 post_store.py

**Files:**
- Modify: `backend/app/persistence/post_store.py`
- Test: `tests/test_post_store_extended.py`

核心改动：
1. 读写 `post_v2` 表（新增 board、collect_count、share_count、comment_count、status、updated_at）
2. 读写 `post_comment_v2` 表（新增 parent_comment_id、like_count、status）
3. 评论支持软删除、支持回复
4. 发帖时调用 `incr_user_post_count`

因 post_store.py 现有代码较多，此处标注关键改动点而非完整重写：

- [ ] **关键改动 1 — post 写入适配新字段**

```python
def create_post(self, user_id: int, title: str, content: str, board: str) -> dict:
    cur = self.conn.execute(
        """INSERT INTO post_v2 (user_id, board, title, content)
           VALUES (?, ?, ?, ?)""",
        (user_id, board, title, content)
    )
    post_id = cur.lastrowid
    # 更新用户发帖数
    from backend.app.persistence.stats import incr_user_post_count
    incr_user_post_count(self.conn, user_id)
    self.conn.commit()
    return self.get_post(post_id)
```

- [ ] **关键改动 2 — comment 写入支持回复和 like_count**

```python
def create_comment(self, post_id: int, user_id: int, content: str, parent_comment_id: int = None) -> dict:
    # 应用层强制一层回复
    if parent_comment_id is not None:
        parent = self.conn.execute(
            "SELECT parent_comment_id FROM post_comment_v2 WHERE comment_id=?", (parent_comment_id,)
        ).fetchone()
        if parent and parent[0] is not None:
            raise ValueError("Cannot reply to a reply (only one level of nesting supported)")

    cur = self.conn.execute(
        """INSERT INTO post_comment_v2 (post_id, user_id, content, parent_comment_id)
           VALUES (?, ?, ?, ?)""",
        (post_id, user_id, content, parent_comment_id)
    )
    comment_id = cur.lastrowid
    from backend.app.persistence.stats import incr_post_comment
    incr_post_comment(self.conn, post_id)
    self.conn.commit()
    return self.get_comment(comment_id)
```

- [ ] **关键改动 3 — 软删除 comment**

```python
def delete_comment(self, comment_id: int) -> bool:
    cur = self.conn.execute(
        "UPDATE post_comment_v2 SET status='deleted' WHERE comment_id=? AND status='published'",
        (comment_id,)
    )
    if cur.rowcount > 0:
        row = self.conn.execute("SELECT post_id FROM post_comment_v2 WHERE comment_id=?", (comment_id,)).fetchone()
        from backend.app.persistence.stats import decr_post_comment
        decr_post_comment(self.conn, row[0])
        self.conn.commit()
        return True
    return False
```

- [ ] **Commit**

```bash
git add backend/app/persistence/post_store.py tests/test_post_store_extended.py
git commit -m "feat(post): extend post/comment schema with v2 fields, replies, soft-delete"
```

---

## Phase 7: API 层适配 + 路由注册

### Task 7.1: 适配现有 API 端点 + 注册新路由

**Files:**
- Modify: `backend/app/api/routes.py`
- Modify: `backend/app/api/endpoints/auth.py`
- Modify: `backend/app/api/endpoints/users.py`
- Modify: `backend/app/models/schemas.py`

- [ ] **Step 1: routes.py 注册新路由**

```python
# 在 backend/app/api/routes.py 中添加
from backend.app.api.endpoints import follow, collect

api_router.include_router(follow.router)
api_router.include_router(collect.router)
```

- [ ] **Step 2: schemas.py 新增 Pydantic 模型**

```python
# 新增
class UserProfileResponse(BaseModel):
    user_id: int
    nickname: str
    avatar: str
    bio: str
    like_num: int
    collect_num: int
    post_count: int
    follow_count: int
    fan_count: int

class FollowItem(BaseModel):
    user_id: int
    username: str
    nickname: str
    avatar: str
    created_at: str

class FollowListResponse(BaseModel):
    items: list[FollowItem]
    page: int
    page_size: int
```

- [ ] **Step 3: auth.py 适配 user.user_id**

注册/登录返回中，`user_id` 字段从 `id` 改为 `user_id`。

- [ ] **Step 4: Commit**

```bash
git add backend/app/api/routes.py backend/app/api/endpoints/auth.py backend/app/api/endpoints/users.py backend/app/models/schemas.py
git commit -m "feat(api): wire up new routes and adapt schemas for user v2"
```

---

## Phase 8: 数据迁移

### Task 8.1: 旧数据迁到新表

**Files:**
- Modify: `scripts/migrate_user_db_v2.py`（追加迁移逻辑）

```python
def migrate_data(conn: sqlite3.Connection) -> None:
    """将旧 users 表数据迁移到 user_v2 + user_profile"""
    old_users = conn.execute("SELECT id, username, password, display_name, avatar, role, bio, status, created_at, updated_at FROM users").fetchall()
    if not old_users:
        print("[SKIP] No data in old users table")
        return

    for u in old_users:
        uid, uname, pwd, dname, av, role, bio, status, cat, uat = u
        conn.execute(
            "INSERT OR IGNORE INTO user_v2(user_id, username, password, role, status, created_at, updated_at) VALUES(?,?,?,?,?,?,?)",
            (uid, uname, pwd, role, status, cat, uat)
        )
        conn.execute(
            "INSERT OR IGNORE INTO user_profile(user_id, nickname, avatar, bio) VALUES(?,?,?,?)",
            (uid, dname or uname, av or '', bio or '')
        )

    # 迁移旧 posts 表
    old_posts = conn.execute("SELECT post_id, user_id, title, content, view_count, like_count, created_at FROM posts").fetchall()
    for p in old_posts:
        pid, uid, title, content, vc, lc, cat = p
        conn.execute(
            "INSERT OR IGNORE INTO post_v2(post_id, user_id, board, title, content, view_count, like_count, created_at) VALUES(?,?,?,?,?,?,?,?)",
            (pid, uid, 'chat', title, content, vc, lc, cat)
        )

    # 迁移旧 comments 表
    old_comments = conn.execute("SELECT comment_id, post_id, user_id, content, created_at FROM comments").fetchall()
    for c in old_comments:
        cid, pid, uid, content, cat = c
        conn.execute(
            "INSERT OR IGNORE INTO post_comment_v2(comment_id, post_id, user_id, content, created_at) VALUES(?,?,?,?,?)",
            (cid, pid, uid, content, cat)
        )

    # 迁移旧 post_likes → user_like_v2
    old_likes = conn.execute("SELECT user_id, post_id, created_at FROM post_likes").fetchall()
    for l in old_likes:
        uid, pid, cat = l
        conn.execute(
            "INSERT OR IGNORE INTO user_like_v2(user_id, post_id, created_at) VALUES(?,?,?)",
            (uid, pid, cat)
        )

    # 迁移旧 comment_likes
    old_clikes = conn.execute("SELECT user_id, comment_id FROM comment_likes").fetchall()
    for cl in old_clikes:
        uid, cid = cl
        conn.execute(
            "INSERT OR IGNORE INTO comment_like(user_id, comment_id) VALUES(?,?)",
            (uid, cid)
        )

    conn.commit()
    print(f"[OK] Migrated {len(old_users)} users, {len(old_posts)} posts, {len(old_comments)} comments, {len(old_likes)} likes, {len(old_clikes)} comment likes")
```

- [ ] **Commit**

```bash
git add scripts/migrate_user_db_v2.py
git commit -m "feat(migration): add old-to-v2 data migration logic"
```

---

## Phase 9: 一致性校准脚本（参考 Discourse ensure_consistency）

### Task 9.1: 校准工具

```python
# 追加到 backend/app/persistence/stats.py

def recalibrate_all(conn: sqlite3.Connection) -> dict:
    """全量校准所有冗余统计字段，返回修复计数"""
    fixes = {"posts": 0, "profiles": 0, "comments": 0}

    # 校准所有帖子的 like_count
    posts = conn.execute("SELECT post_id FROM post_v2").fetchall()
    for (pid,) in posts:
        real = conn.execute("SELECT COUNT(*) FROM user_like_v2 WHERE post_id=?", (pid,)).fetchone()[0]
        current = conn.execute("SELECT like_count FROM post_v2 WHERE post_id=?", (pid,)).fetchone()[0]
        if real != current:
            conn.execute("UPDATE post_v2 SET like_count=? WHERE post_id=?", (real, pid))
            fixes["posts"] += 1

        # collect_count
        real = conn.execute("SELECT COUNT(*) FROM user_collect WHERE post_id=?", (pid,)).fetchone()[0]
        current = conn.execute("SELECT collect_count FROM post_v2 WHERE post_id=?", (pid,)).fetchone()[0]
        if real != current:
            conn.execute("UPDATE post_v2 SET collect_count=? WHERE post_id=?", (real, pid))
            fixes["posts"] += 1

        # comment_count
        real = conn.execute("SELECT COUNT(*) FROM post_comment_v2 WHERE post_id=? AND status='published'", (pid,)).fetchone()[0]
        current = conn.execute("SELECT comment_count FROM post_v2 WHERE post_id=?", (pid,)).fetchone()[0]
        if real != current:
            conn.execute("UPDATE post_v2 SET comment_count=? WHERE post_id=?", (real, pid))
            fixes["posts"] += 1

    # 校准所有 user_profile
    users = conn.execute("SELECT user_id FROM user_v2").fetchall()
    for (uid,) in users:
        recalibrate_user_profile(conn, uid)
        fixes["profiles"] += 1

    # 校准评论 like_count
    comments = conn.execute("SELECT comment_id FROM post_comment_v2").fetchall()
    for (cid,) in comments:
        real = conn.execute("SELECT COUNT(*) FROM comment_like WHERE comment_id=?", (cid,)).fetchone()[0]
        current = conn.execute("SELECT like_count FROM post_comment_v2 WHERE comment_id=?", (cid,)).fetchone()[0]
        if real != current:
            conn.execute("UPDATE post_comment_v2 SET like_count=? WHERE comment_id=?", (real, cid))
            fixes["comments"] += 1

    conn.commit()
    return fixes
```

---

## Phase 10: 前端适配

### Task 10.1: 更新 TypeScript 类型和 API 调用

**Files:**
- Modify: `frontend/src/api/types.ts`
- Modify: `frontend/src/api/authApi.ts`
- Modify: `frontend/src/features/auth/authStore.ts`
- Modify: `frontend/src/features/admin/UserManagement.tsx`

关键改动：`id` → `user_id`，`display_name` → `nickname`（从 profile 获取），新增 `UserProfile` 类型。

---

## 实施顺序总结

| Phase | 内容 | 状态 |
|-------|------|------|
| 1 | DDL 建表 | ✅ 已实现（幂等迁移器 `scripts/migrate_user_db.py`） |
| 2 | stats 事务工具 | ✅ 已实现（`stats.py` + 校准函数） |
| 3 | user + profile 改造 | ✅ 已实现（`user_store.py` 含自愈迁移） |
| 4 | follow 关注系统 | ✅ 已实现（`follow_store.py` + API） |
| 5 | collect/view/share/comment_like | ✅ 已实现（4 store + `_ensure_schema` 自愈） |
| 6 | post + comment 扩展 | ✅ 已实现（`post_store.py` DDL + ALTER TABLE） |
| 7 | API 适配 + 路由注册 | ✅ 已实现（4 新端点 + schemas + routes） |
| 8 | 数据迁移 | ✅ 已实现（幂等迁移器，空库+旧库双场景） |
| 9 | 一致性校准 | ✅ 已实现（`recalibrate_all` 等） |
| 10 | 前端适配 | ⚠️ 类型已添加，UI 组件待后续补齐 |
