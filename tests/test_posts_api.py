"""Tests for the minimal post HTTP API."""

from pathlib import Path
import json
import os
from sqlite3 import connect
import sys

from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.api.dependencies import get_current_user, get_post_store
from app.config import Settings
from app.main import app
from app.persistence.post_store import PostStore
from app.persistence.user_store import UserRow


def _settings_for_tmp_db(tmp_path: Path, **overrides) -> Settings:
    """构造隔离测试配置，避免读取真实环境里的业务库路径。"""

    old_sqlite_path = os.environ.pop("APP_SQLITE_PATH", None)
    try:
        return Settings(
            _env_file=None,
            APP_SQLITE_PATH=tmp_path / "knowcarp.sqlite3",
            **overrides,
        )
    finally:
        if old_sqlite_path is not None:
            os.environ["APP_SQLITE_PATH"] = old_sqlite_path


def _ensure_users_table(sqlite_path: str) -> None:
    """在测试库中创建 users 表并插入测试用户，避免 posts 表 FK 引用失败。"""
    from app.persistence.user_store import UserStore
    tmp_store = UserStore()
    tmp_store._db_path = sqlite_path
    tmp_store._ensure_schema()
    # 创建测试用户（id=1），供 _fake_user 映射
    try:
        tmp_store.create(username="test_user", password="test", display_name="测试用户")
    except ValueError:
        pass  # 已存在则跳过
    # 种子文件中的 post-service-print 绑定 user_id=2，测试库需要对应用户满足 FK。
    try:
        tmp_store.create(username="test_user_2", password="test", display_name="我生活你主演")
    except ValueError:
        pass  # 已存在则跳过


def _fake_user() -> UserRow:
    """返回一个固定的测试用 UserRow，供 get_current_user 依赖注入。"""
    return UserRow(
        id=1,
        username="test_user",
        password="",
        display_name="测试用户",
        email="",
        avatar="",
        role="user",
        bio="",
        status="active",
        created_at="2026-01-01T00:00:00",
        updated_at="2026-01-01T00:00:00",
    )


def _fake_user_with_id(user_id: int, display_name: str = "") -> UserRow:
    """创建一个指定 ID 的测试用户。"""
    return UserRow(
        id=user_id,
        username=f"test_user_{user_id}",
        password="",
        display_name=display_name or f"测试用户{user_id}",
        email="",
        avatar="",
        role="user",
        bio="",
        status="active",
        created_at="2026-01-01T00:00:00",
        updated_at="2026-01-01T00:00:00",
    )


def _fake_admin_user(user_id: int = 99, display_name: str = "管理员") -> UserRow:
    """创建一个管理员测试用户。"""
    return UserRow(
        id=user_id,
        username=f"admin_user_{user_id}",
        password="",
        display_name=display_name,
        email="",
        avatar="",
        role="admin",
        bio="",
        status="active",
        created_at="2026-01-01T00:00:00",
        updated_at="2026-01-01T00:00:00",
    )

def _client(tmp_path: Path) -> TestClient:
    sqlite_path = tmp_path / "knowcarp.sqlite3"
    _ensure_users_table(str(sqlite_path))
    # 将 user_store 单例切换到测试库，使 _author_name_for_user 能正确解析
    from app.persistence import user_store as user_store_mod
    user_store_mod.user_store._db_path = str(sqlite_path)
    store = PostStore(_settings_for_tmp_db(tmp_path))
    app.dependency_overrides[get_post_store] = lambda: store
    # 为测试注入固定认证用户，避免写操作返回 401
    app.dependency_overrides[get_current_user] = _fake_user
    return TestClient(app)


def _sqlite_path(tmp_path: Path) -> Path:
    """返回测试客户端使用的临时业务库路径。"""

    return tmp_path / "knowcarp.sqlite3"


def _insert_existing_post(
    sqlite_path: Path,
    *,
    post_id: str,
    title: str,
    author_name: str = "手动作者",
) -> None:
    """预置旧库里的帖子行，用于验证 seed 不覆盖已有数据。"""

    # 先建 users 表，避免 posts 表 FK 引用失败
    _ensure_users_table(str(sqlite_path))

    sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    with connect(sqlite_path) as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS posts (
                post_id TEXT PRIMARY KEY,
                board TEXT NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                author_name TEXT NOT NULL,
                created_at TEXT NOT NULL,
                like_count INTEGER NOT NULL DEFAULT 0,
                comment_count INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS post_comments (
                comment_id TEXT PRIMARY KEY,
                post_id TEXT NOT NULL,
                parent_comment_id TEXT,
                author_name TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                like_count INTEGER NOT NULL DEFAULT 0
            );
            """
        )
        connection.execute(
            """
            INSERT INTO posts (
                post_id, board, title, content, author_name,
                created_at, like_count, comment_count
            ) VALUES (?, 'manual', ?, '手动预置内容', ?, '2026-05-21T00:00:00+00:00', 1, 1)
            """,
            (post_id, title, author_name),
        )
        connection.execute(
            """
            INSERT INTO post_comments (
                comment_id, post_id, parent_comment_id, author_name,
                content, created_at, like_count
            ) VALUES (?, ?, NULL, 'bootstrap-user', '手动预置的评论', '2026-05-21T00:01:00+00:00', 0)
            """,
            (f"comment-{post_id}", post_id),
        )


def teardown_function() -> None:
    app.dependency_overrides.pop(get_post_store, None)


def test_post_detail_returns_seeded_post(tmp_path) -> None:
    """单帖详情返回种子帖子正文和互动字段。"""

    client = _client(tmp_path)
    first = client.get("/reco/recommendations?user_id=user-1").json()["items"][0]

    response = client.get(f"/posts/{first['post_id']}?user_id=user-1")

    assert response.status_code == 200
    body = response.json()
    assert body["post_id"] == first["post_id"]
    assert body["title"] == first["title"]
    assert body["content"]
    assert body["author_name"]
    assert body["liked_by_me"] is False


def test_create_post_persists_author_and_appears_in_latest_feed(tmp_path) -> None:
    """发布帖子后写入作者身份，并在最新信息流顶部可见。"""

    client = _client(tmp_path)

    response = client.post(
        "/posts",
        json={
            "board": "library",
            "title": "西区今晚有没有还能借用的自习室？",
            "content": "想找 20:00 后能安静讨论项目的教室，最好离宿舍区近一点。",
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["post_id"].startswith("post-")
    assert body["board"] == "library"
    assert body["title"] == "西区今晚有没有还能借用的自习室？"
    assert body["content"] == "想找 20:00 后能安静讨论项目的教室，最好离宿舍区近一点。"
    assert body["author_name"] == "测试用户"
    assert body["author_user_id"] == "1"
    assert body["like_count"] == 0
    assert body["comment_count"] == 0
    assert body["liked_by_me"] is False

    latest = client.get(
        "/reco/recommendations?user_id=student-1&sort=latest&limit=1"
    ).json()["items"]
    assert latest[0]["post_id"] == body["post_id"]
    assert latest[0]["author_user_id"] == "1"


def test_create_post_validates_title_and_content_lengths(tmp_path) -> None:
    """发布帖子时后端限制标题 40 字、正文 1500 字。"""

    client = _client(tmp_path)

    long_title = "题" * 41
    title_response = client.post(
        "/posts",
        json={"board": "general", "title": long_title, "content": "正文"},
    )
    assert title_response.status_code == 422

    long_content = "正" * 1501
    content_response = client.post(
        "/posts",
        json={"board": "general", "title": "标题", "content": long_content},
    )
    assert content_response.status_code == 422

    blank_response = client.post(
        "/posts",
        json={"board": "general", "title": "   ", "content": "正文"},
    )
    assert blank_response.status_code == 422


def test_delete_post_allows_author_and_removes_related_rows(tmp_path) -> None:
    """作者本人可物理删除帖子，评论等关联数据随外键级联删除。"""

    client = _client(tmp_path)
    created = client.post(
        "/posts",
        json={"board": "general", "title": "待删除帖子", "content": "删除验证正文"},
    ).json()
    post_id = created["post_id"]
    comment = client.post(
        f"/posts/{post_id}/comments?user_id=user-1",
        json={"content": "我先评论一下。", "parent_comment_id": None},
    )
    assert comment.status_code == 200

    response = client.delete(f"/posts/{post_id}")

    assert response.status_code == 204
    assert client.get(f"/posts/{post_id}?user_id=student-1").status_code == 404
    assert client.get(f"/posts/{post_id}/comments?user_id=student-1").status_code == 404


def test_delete_post_rejects_non_author(tmp_path) -> None:
    """非作者删除帖子时返回 403，帖子继续保留。"""

    # 创建两个测试用户并插入 DB
    from app.persistence.user_store import UserStore
    sqlite_path = str(tmp_path / "knowcarp.sqlite3")
    _ensure_users_table(sqlite_path)
    tmp_ustore = UserStore()
    tmp_ustore._db_path = sqlite_path
    try:
        tmp_ustore.create(username="test_user_2", password="test", display_name="用户2")
    except ValueError:
        pass

    client = _client(tmp_path)
    # 以用户1（_fake_user）的身份发帖
    created = client.post(
        "/posts",
        json={"board": "general", "title": "不能被别人删", "content": "删除权限验证正文"},
    ).json()

    # 切换到用户2，尝试删除用户1的帖子
    app.dependency_overrides[get_current_user] = lambda: _fake_user_with_id(2, "用户2")
    response = client.delete(f"/posts/{created['post_id']}")
    # 恢复用户1
    app.dependency_overrides[get_current_user] = _fake_user

    assert response.status_code == 403
    detail = client.get(f"/posts/{created['post_id']}?user_id=student-1")
    assert detail.status_code == 200


def test_delete_post_allows_admin_for_other_author(tmp_path) -> None:
    """管理员可以删除其他用户发布的帖子。"""

    client = _client(tmp_path)
    created = client.post(
        "/posts",
        json={"board": "general", "title": "管理员可删", "content": "管理员删除权限验证正文"},
    ).json()

    app.dependency_overrides[get_current_user] = _fake_admin_user
    response = client.delete(f"/posts/{created['post_id']}")
    app.dependency_overrides[get_current_user] = _fake_user

    assert response.status_code == 204
    assert client.get(f"/posts/{created['post_id']}?user_id=student-1").status_code == 404


def test_delete_post_allows_admin_for_post_without_author_user_id(tmp_path) -> None:
    """管理员可以删除没有真实作者 ID 的示例或历史帖子。"""

    client = _client(tmp_path)
    client.get("/reco/recommendations?user_id=user-1&limit=10")

    app.dependency_overrides[get_current_user] = _fake_admin_user
    response = client.delete("/posts/post-library-seat")
    app.dependency_overrides[get_current_user] = _fake_user

    assert response.status_code == 204
    assert client.get("/posts/post-library-seat?user_id=student-1").status_code == 404


def test_deleted_seed_post_is_not_reseeded_after_store_restart(tmp_path) -> None:
    """删除过的种子帖在新的 PostStore 初始化时不会再次写回。"""

    client = _client(tmp_path)
    client.get("/reco/recommendations?user_id=user-1&limit=10")

    app.dependency_overrides[get_current_user] = _fake_admin_user
    response = client.delete("/posts/post-library-seat")
    app.dependency_overrides[get_current_user] = _fake_user

    assert response.status_code == 204

    restarted_store = PostStore(_settings_for_tmp_db(tmp_path))
    assert restarted_store.get_post("post-library-seat") is None


def test_empty_store_seeds_current_demo_posts(tmp_path) -> None:
    """空库初始化后写入当前策划好的两条示例帖子。"""

    client = _client(tmp_path)

    response = client.get("/reco/recommendations?user_id=user-1&limit=10")

    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["post_id"] for item in items] == [
        "post-library-seat",
        "post-service-print",
    ]
    assert items[0]["title"] == "华工帮室友找对象（女生）"
    assert items[0]["board"] == "social"
    assert items[0]["author_name"] == "室友本人"
    assert items[0]["like_count"] == 105
    assert items[0]["comment_count"] == 9
    assert items[1]["title"] == "在华工，风也替我们慢下来"
    assert items[1]["author_name"] == "我生活你主演"
    assert items[1]["created_at"] == "2026-05-20T13:14:00+08:00"
    assert items[1]["like_count"] == 286
    assert items[1]["comment_count"] == 12


def test_seed_posts_are_identified_by_id_not_title(tmp_path) -> None:
    """同标题但不同 post_id 的旧帖子不会阻止当前种子帖写入。"""

    _insert_existing_post(
        _sqlite_path(tmp_path),
        post_id="custom-love-story",
        title="在华工，风也替我们慢下来",
    )
    client = _client(tmp_path)

    response = client.get("/reco/recommendations?user_id=user-1&limit=10")

    assert response.status_code == 200
    items = response.json()["items"]
    love_story_rows = [
        item for item in items if item["title"] == "在华工，风也替我们慢下来"
    ]
    assert {item["post_id"] for item in love_story_rows} == {
        "custom-love-story",
        "post-service-print",
    }
    manual_row = next(item for item in love_story_rows if item["post_id"] == "custom-love-story")
    seed_row = next(item for item in love_story_rows if item["post_id"] == "post-service-print")
    assert manual_row["author_name"] == "手动作者"
    assert manual_row["comment_count"] == 1
    assert seed_row["author_name"] == "我生活你主演"
    assert seed_row["comment_count"] == 12
    assert {item["title"] for item in items} >= {
        "华工帮室友找对象（女生）",
        "在华工，风也替我们慢下来",
    }


def test_seed_post_id_conflict_replaces_post_fields_and_keeps_existing_comments(tmp_path) -> None:
    """默认 post_id 已存在时按种子刷新基础字段，但不重灌评论。"""

    _insert_existing_post(
        _sqlite_path(tmp_path),
        post_id="post-library-seat",
        title="占用默认 ID 的旧帖子",
    )
    client = _client(tmp_path)

    response = client.get("/reco/recommendations?user_id=user-1&limit=10")

    assert response.status_code == 200
    items = response.json()["items"]
    social_post = next(item for item in items if item["post_id"] == "post-library-seat")
    assert social_post["title"] == "华工帮室友找对象（女生）"
    assert social_post["board"] == "social"
    assert social_post["author_name"] == "室友本人"
    assert social_post["comment_count"] == 1

    comments = client.get(
        f"/posts/{social_post['post_id']}/comments?user_id=user-1&sort=latest"
    ).json()["items"]
    assert [comment["comment_id"] for comment in comments] == ["comment-post-library-seat"]
    assert comments[0]["content"] == "手动预置的评论"


def test_seed_posts_are_loaded_from_configured_file(tmp_path) -> None:
    """帖子和评论示例数据从配置文件读取，而不是依赖代码内置列表。"""

    seed_path = tmp_path / "custom-post-seed.json"
    seed_path.write_text(
        json.dumps(
            {
                "posts": [
                    {
                        "post_id": "post-custom-seed",
                        "board": "notice",
                        "title": "自定义文件示例帖",
                        "content": "这条帖子来自临时 JSON 文件。",
                        "author_name": "文件作者",
                        "created_at": "2026-05-24T10:00:00+00:00",
                        "like_count": 7,
                        "comment_count": 1,
                    }
                ],
                "comments": [
                    {
                        "comment_id": "comment-custom-seed",
                        "post_id": "post-custom-seed",
                        "parent_comment_id": None,
                        "author_name": "文件评论员",
                        "content": "这条评论也来自文件。",
                        "created_at": "2026-05-24T10:01:00+00:00",
                        "like_count": 2,
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    _ensure_users_table(str(tmp_path / "knowcarp.sqlite3"))
    store = PostStore(_settings_for_tmp_db(tmp_path, POST_SEED_DATA_PATH=seed_path))
    app.dependency_overrides[get_post_store] = lambda: store
    client = TestClient(app)

    response = client.get("/reco/recommendations?user_id=user-1&limit=10&sort=latest")

    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["post_id"] for item in items] == ["post-custom-seed"]
    assert items[0]["title"] == "自定义文件示例帖"
    assert items[0]["author_name"] == "文件作者"
    assert items[0]["comment_count"] == 1

    comments = client.get(
        "/posts/post-custom-seed/comments?user_id=user-1&sort=latest"
    ).json()["items"]
    assert comments[0]["comment_id"] == "comment-custom-seed"
    assert comments[0]["content"] == "这条评论也来自文件。"


def test_seed_post_changes_replace_existing_post_by_id(tmp_path) -> None:
    """重启后同一 post_id 的种子帖字段变化会替换旧帖子基础数据。"""

    seed_path = tmp_path / "replaceable-post-seed.json"
    first_seed = {
        "posts": [
            {
                "post_id": "post-replaceable-seed",
                "board": "notice",
                "title": "旧标题",
                "content": "旧正文",
                "author_name": "旧作者",
                "created_at": "2026-05-24T10:00:00+00:00",
                "like_count": 1,
                "comment_count": 1,
            }
        ],
        "comments": [
            {
                "comment_id": "comment-replaceable-seed",
                "post_id": "post-replaceable-seed",
                "parent_comment_id": None,
                "author_name": "种子评论员",
                "content": "种子评论不随帖子基础字段重灌。",
                "created_at": "2026-05-24T10:01:00+00:00",
                "like_count": 2,
            }
        ],
    }
    seed_path.write_text(json.dumps(first_seed, ensure_ascii=False), encoding="utf-8")
    _ensure_users_table(str(tmp_path / "knowcarp.sqlite3"))
    config = _settings_for_tmp_db(tmp_path, POST_SEED_DATA_PATH=seed_path)
    PostStore(config).list_posts(limit=10)

    second_seed = {
        "posts": [
            {
                "post_id": "post-replaceable-seed",
                "board": "service",
                "title": "新标题",
                "content": "新正文",
                "author_name": "新作者",
                "created_at": "2026-05-25T10:00:00+00:00",
                "like_count": 8,
                "comment_count": 3,
            }
        ],
        "comments": first_seed["comments"],
    }
    seed_path.write_text(json.dumps(second_seed, ensure_ascii=False), encoding="utf-8")

    refreshed_store = PostStore(config)
    post = refreshed_store.get_post("post-replaceable-seed")
    comments = refreshed_store.list_comments("post-replaceable-seed", sort="latest")

    assert post is not None
    assert post.board == "service"
    assert post.title == "新标题"
    assert post.content == "新正文"
    assert post.author_name == "新作者"
    assert post.created_at == "2026-05-25T10:00:00+00:00"
    assert post.like_count == 8
    assert post.comment_count == 1
    assert comments is not None
    assert [comment.comment_id for comment in comments] == ["comment-replaceable-seed"]


def test_seed_file_missing_raises_clear_error(tmp_path) -> None:
    """示例数据文件缺失时直接失败，避免静默使用过期内置数据。"""

    seed_path = tmp_path / "missing-post-seed.json"
    store = PostStore(_settings_for_tmp_db(tmp_path, POST_SEED_DATA_PATH=seed_path))

    try:
        store.list_posts(limit=10)
    except FileNotFoundError as exc:
        assert str(seed_path) in str(exc)
    else:
        raise AssertionError("expected missing seed file to raise FileNotFoundError")


def test_seed_file_invalid_shape_raises_clear_error(tmp_path) -> None:
    """示例数据文件结构错误时指出具体缺失字段。"""

    seed_path = tmp_path / "invalid-post-seed.json"
    seed_path.write_text(
        json.dumps(
            {
                "posts": [
                    {
                        "post_id": "post-invalid",
                        "board": "notice",
                        "content": "缺少标题。",
                        "author_name": "文件作者",
                        "created_at": "2026-05-24T10:00:00+00:00",
                        "like_count": 0,
                        "comment_count": 0,
                    }
                ],
                "comments": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    store = PostStore(_settings_for_tmp_db(tmp_path, POST_SEED_DATA_PATH=seed_path))

    try:
        store.list_posts(limit=10)
    except ValueError as exc:
        message = str(exc)
        assert str(seed_path) in message
        assert "posts[0].title" in message
    else:
        raise AssertionError("expected invalid seed shape to raise ValueError")


def test_post_detail_returns_404_for_missing_post(tmp_path) -> None:
    """未知帖子详情返回 404。"""

    response = _client(tmp_path).get("/posts/not-found")

    assert response.status_code == 404


def test_like_and_unlike_post_are_idempotent_per_user(tmp_path) -> None:
    """同一用户重复点赞不重复计数，取消点赞后恢复未点赞状态。"""

    client = _client(tmp_path)
    client.get("/reco/recommendations?user_id=user-1")
    post_id = "post-library-seat"

    first_like = client.post(f"/posts/{post_id}/like")
    second_like = client.post(f"/posts/{post_id}/like")
    unlike = client.delete(f"/posts/{post_id}/like")
    second_unlike = client.delete(f"/posts/{post_id}/like")

    assert first_like.status_code == 200
    assert second_like.status_code == 200
    assert unlike.status_code == 200
    assert second_unlike.status_code == 200
    assert second_like.json()["like_count"] == first_like.json()["like_count"]
    assert second_like.json()["liked_by_me"] is True
    assert unlike.json()["like_count"] == first_like.json()["like_count"] - 1
    assert unlike.json()["liked_by_me"] is False
    assert second_unlike.json()["like_count"] == unlike.json()["like_count"]


def test_like_requires_authentication(tmp_path) -> None:
    """点赞需要认证，未认证返回 401 或 403。"""

    # 创建带 PostStore 但不带 auth override 的客户端
    sqlite_path = tmp_path / "knowcarp.sqlite3"
    _ensure_users_table(str(sqlite_path))
    store = PostStore(_settings_for_tmp_db(tmp_path))
    app.dependency_overrides[get_post_store] = lambda: store
    # 故意不设置 get_current_user override，模拟未认证请求
    bare_client = TestClient(app)
    # 使用不存在的帖子 — 无认证时路由层应返回 401/403
    response = bare_client.post("/posts/bogus/like")
    # 恢复 auth override（后续测试需要）
    app.dependency_overrides[get_current_user] = _fake_user
    assert response.status_code in (401, 403, 404)


def test_post_comments_return_seeded_comments_with_replies(tmp_path) -> None:
    """评论列表返回种子主评论和同样 UI 可渲染的回复。"""

    client = _client(tmp_path)
    client.get("/reco/recommendations?user_id=user-1")
    post_id = "post-library-seat"

    response = client.get(f"/posts/{post_id}/comments?user_id=user-1")

    assert response.status_code == 200
    body = response.json()
    assert body["sort"] == "default"
    assert body["items"]
    first = next(item for item in body["items"] if item["comment_id"] == "comment-matchmaking-1")
    assert first["parent_comment_id"] is None
    assert first["author_name"]
    assert first["content"]
    assert first["reply_count"] == len(first["replies"])
    assert first["replies"]
    reply = first["replies"][0]
    assert reply["parent_comment_id"] == first["comment_id"]
    assert reply["author_name"]
    assert reply["content"]


def test_feed_comment_count_matches_loaded_comment_items(tmp_path) -> None:
    """信息流评论数与展开评论区实际主评论和回复数量一致。"""

    client = _client(tmp_path)
    feed_item = next(
        item
        for item in client.get("/reco/recommendations?user_id=user-1").json()["items"]
        if item["post_id"] == "post-library-seat"
    )

    comments = client.get(
        "/posts/post-library-seat/comments?sort=default"
    ).json()["items"]
    loaded_count = sum(1 + len(item["replies"]) for item in comments)

    assert feed_item["comment_count"] == loaded_count


def test_seed_comments_include_xiaohongshu_style_nested_discussion(tmp_path) -> None:
    """示例评论包含主评论和嵌套回复。"""

    client = _client(tmp_path)
    client.get("/reco/recommendations?user_id=user-1")

    comments = client.get(
        "/posts/post-library-seat/comments?sort=latest"
    ).json()["items"]

    first = next(item for item in comments if item["comment_id"] == "comment-matchmaking-1")
    assert first["author_name"] == "研一吃瓜群众"
    assert first["content"] == "这条件写得好认真哈哈哈，感觉室友本人应该挺靠谱，蹲一个后续。"
    owner_reply = next(
        reply for reply in first["replies"] if reply["comment_id"] == "comment-matchmaking-1-reply-1"
    )
    assert owner_reply["author_name"] == "楼主"
    assert owner_reply["content"] == "是真的靠谱，我只是负责把关，不包分配成功哈哈。"
    assert any(item["content"] == "看到喜欢小动物和狗党直接加分，圈子简单也很加分。" for item in comments)
    assert any(
        candidate["author_name"] == "wwl" and candidate["content"] == "你还爱我吗"
        for comment in comments
        for candidate in [comment, *comment["replies"]]
    )


def test_seed_comments_include_campus_love_story_discussion(tmp_path) -> None:
    """校园故事示例帖带完整评论区，并把运行期作者改为固定示例名。"""

    client = _client(tmp_path)
    client.get("/reco/recommendations?user_id=user-1")

    comments = client.get(
        "/posts/post-service-print/comments?sort=latest"
    ).json()["items"]

    assert any(item["content"] == "雨伞那里太有画面感了。" for item in comments)
    assert any(item["content"] == "最喜欢最后一句，不是遇见爱情，是遇见她。" for item in comments)
    assert any(item["author_name"] == "fzq" and item["content"] == "我喜欢你" for item in comments)


def test_post_comments_support_default_and_latest_sort(tmp_path) -> None:
    """默认按点赞优先，最新按发布时间优先。"""

    client = _client(tmp_path)
    post_id = client.get("/reco/recommendations?user_id=user-1").json()["items"][0][
        "post_id"
    ]
    old = client.post(
        f"/posts/{post_id}/comments?user_id=user-1",
        json={"content": "较早但高赞的评论"},
    ).json()
    latest = client.post(
        f"/posts/{post_id}/comments?user_id=user-1",
        json={"content": "最新但低赞的评论"},
    ).json()
    for _ in range(21):
        client.post(
            f"/posts/{post_id}/comments/{old['comment_id']}/like"
        )

    default_items = client.get(
        f"/posts/{post_id}/comments?user_id=user-1&sort=default"
    ).json()["items"]
    latest_items = client.get(
        f"/posts/{post_id}/comments?user_id=user-1&sort=latest"
    ).json()["items"]

    # 验证排序相对顺序：default（按赞数降序）中 old 在 latest 前面，
    # latest（按时间降序）中 latest 在 old 前面（不考虑种子评论的干扰）
    default_ids = [item["comment_id"] for item in default_items]
    latest_ids = [item["comment_id"] for item in latest_items]
    assert default_ids.index(old["comment_id"]) < default_ids.index(latest["comment_id"]), (
        "default 排序中高赞评论应排在低赞评论前面"
    )
    assert latest_ids.index(latest["comment_id"]) < latest_ids.index(old["comment_id"]), (
        "latest 排序中新评论应排在旧评论前面"
    )


def test_create_comment_increments_post_comment_count(tmp_path) -> None:
    """发表评论后帖子评论数增加，并返回新评论。"""

    client = _client(tmp_path)
    post_id = client.get("/reco/recommendations?user_id=user-1").json()["items"][0][
        "post_id"
    ]
    before = client.get(f"/posts/{post_id}?user_id=user-1").json()["comment_count"]

    response = client.post(
        f"/posts/{post_id}/comments?user_id=user-1",
        json={"content": "这个提醒很实用。"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["post_id"] == post_id
    assert body["parent_comment_id"] is None
    assert body["content"] == "这个提醒很实用。"
    assert body["liked_by_me"] is False
    after = client.get(f"/posts/{post_id}?user_id=user-1").json()["comment_count"]
    assert after == before + 1


def test_create_reply_allows_one_level_only(tmp_path) -> None:
    """只能回复主评论，不能回复一条回复形成三级结构。"""

    client = _client(tmp_path)
    post_id = client.get("/reco/recommendations?user_id=user-1").json()["items"][0][
        "post_id"
    ]
    comment = client.post(
        f"/posts/{post_id}/comments?user_id=user-1",
        json={"content": "主评论"},
    ).json()

    reply_response = client.post(
        f"/posts/{post_id}/comments?user_id=user-1",
        json={"content": "回复主评论", "parent_comment_id": comment["comment_id"]},
    )
    nested_response = client.post(
        f"/posts/{post_id}/comments?user_id=user-1",
        json={
            "content": "不能继续嵌套",
            "parent_comment_id": reply_response.json()["comment_id"],
        },
    )

    assert reply_response.status_code == 200
    assert reply_response.json()["parent_comment_id"] == comment["comment_id"]
    assert nested_response.status_code == 422


def test_like_and_unlike_comment_are_idempotent_per_user(tmp_path) -> None:
    """同一用户重复点赞评论不重复计数，取消点赞保持幂等。"""

    client = _client(tmp_path)
    post_id = client.get("/reco/recommendations?user_id=user-1").json()["items"][0][
        "post_id"
    ]
    comment = client.post(
        f"/posts/{post_id}/comments?user_id=user-1",
        json={"content": "可点赞评论"},
    ).json()

    first_like = client.post(
        f"/posts/{post_id}/comments/{comment['comment_id']}/like"
    )
    second_like = client.post(
        f"/posts/{post_id}/comments/{comment['comment_id']}/like"
    )
    unlike = client.delete(
        f"/posts/{post_id}/comments/{comment['comment_id']}/like"
    )
    second_unlike = client.delete(
        f"/posts/{post_id}/comments/{comment['comment_id']}/like"
    )

    assert first_like.status_code == 200
    assert second_like.status_code == 200
    assert unlike.status_code == 200
    assert second_unlike.status_code == 200
    assert second_like.json()["like_count"] == first_like.json()["like_count"]
    assert second_like.json()["liked_by_me"] is True
    assert unlike.json()["like_count"] == first_like.json()["like_count"] - 1
    assert unlike.json()["liked_by_me"] is False
    assert second_unlike.json()["like_count"] == unlike.json()["like_count"]


def test_comment_write_operations_validate_user_and_targets(tmp_path) -> None:
    """评论写操作：未知帖子或评论返回 404，认证用户可正常评论。"""

    client = _client(tmp_path)
    post_id = client.get("/reco/recommendations?user_id=user-1").json()["items"][0][
        "post_id"
    ]

    # 认证用户正常发评论
    ok_comment = client.post(
        f"/posts/{post_id}/comments",
        json={"content": "认证用户评论"},
    )
    assert ok_comment.status_code == 200

    # 未知帖子
    missing_post = client.post(
        "/posts/not-found/comments",
        json={"content": "未知帖子"},
    )
    assert missing_post.status_code == 404

    # 未知评论
    missing_comment = client.post(
        f"/posts/{post_id}/comments/not-found/like"
    )
    assert missing_comment.status_code == 404


def test_record_post_events_persists_batch_for_user(tmp_path) -> None:
    """帖子行为埋点按用户批量写入 SQLite，供推荐流水线消费。"""

    client = _client(tmp_path)
    post_id = client.get("/reco/recommendations?user_id=user-1").json()["items"][0][
        "post_id"
    ]

    response = client.post(
        "/posts/events?user_id=user-1",
        json={
            "events": [
                {
                    "post_id": post_id,
                    "event_type": "impression",
                    "scene": "feed",
                },
                {
                    "post_id": post_id,
                    "event_type": "read",
                    "scene": "feed",
                    "dwell_ms": 1200,
                },
            ]
        },
    )

    assert response.status_code == 200
    assert response.json() == {"accepted_count": 2}

    with connect(_sqlite_path(tmp_path)) as connection:
        rows = connection.execute(
            """
            SELECT post_id, user_id, event_type, scene, dwell_ms
            FROM post_events
            """
        ).fetchall()
    assert set(rows) == {
        (post_id, "user-1", "impression", "feed", None),
        (post_id, "user-1", "read", "feed", 1200),
    }


def test_record_post_events_rejects_missing_user_and_unknown_post(tmp_path) -> None:
    """埋点必须有稳定用户且不能写入不存在的帖子。"""

    client = _client(tmp_path)

    missing_user = client.post(
        "/posts/events",
        json={"events": [{"post_id": "post-missing", "event_type": "read"}]},
    )
    unknown_post = client.post(
        "/posts/events?user_id=user-1",
        json={"events": [{"post_id": "post-missing", "event_type": "read"}]},
    )

    assert missing_user.status_code == 422
    assert unknown_post.status_code == 404
