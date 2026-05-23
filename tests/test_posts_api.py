"""Tests for the minimal post HTTP API."""

from pathlib import Path
import os
import sys

from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))

from app.api.dependencies import get_post_store
from app.config import Settings
from app.main import app
from app.persistence.post_store import PostStore


def _client(tmp_path: Path) -> TestClient:
    old_sqlite_path = os.environ.pop("APP_SQLITE_PATH", None)
    try:
        config = Settings(_env_file=None, APP_SQLITE_PATH=tmp_path / "knowcarp.sqlite3")
    finally:
        if old_sqlite_path is not None:
            os.environ["APP_SQLITE_PATH"] = old_sqlite_path
    store = PostStore(config)
    app.dependency_overrides[get_post_store] = lambda: store
    return TestClient(app)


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


def test_post_detail_returns_404_for_missing_post(tmp_path) -> None:
    """未知帖子详情返回 404。"""

    response = _client(tmp_path).get("/posts/not-found")

    assert response.status_code == 404


def test_like_and_unlike_post_are_idempotent_per_user(tmp_path) -> None:
    """同一用户重复点赞不重复计数，取消点赞后恢复未点赞状态。"""

    client = _client(tmp_path)
    client.get("/reco/recommendations?user_id=user-1")
    post_id = "post-library-seat"

    first_like = client.post(f"/posts/{post_id}/like?user_id=user-1")
    second_like = client.post(f"/posts/{post_id}/like?user_id=user-1")
    unlike = client.delete(f"/posts/{post_id}/like?user_id=user-1")
    second_unlike = client.delete(f"/posts/{post_id}/like?user_id=user-1")

    assert first_like.status_code == 200
    assert second_like.status_code == 200
    assert unlike.status_code == 200
    assert second_unlike.status_code == 200
    assert second_like.json()["like_count"] == first_like.json()["like_count"]
    assert second_like.json()["liked_by_me"] is True
    assert unlike.json()["like_count"] == first_like.json()["like_count"] - 1
    assert unlike.json()["liked_by_me"] is False
    assert second_unlike.json()["like_count"] == unlike.json()["like_count"]


def test_like_requires_user_id(tmp_path) -> None:
    """点赞必须带稳定 user_id。"""

    client = _client(tmp_path)
    post_id = client.get("/reco/recommendations").json()["items"][0]["post_id"]

    response = client.post(f"/posts/{post_id}/like")

    assert response.status_code == 422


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
    first = next(item for item in body["items"] if item["comment_id"] == "comment-library-seat-1")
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
        "/posts/post-library-seat/comments?user_id=user-1&sort=default"
    ).json()["items"]
    loaded_count = sum(1 + len(item["replies"]) for item in comments)

    assert feed_item["comment_count"] == loaded_count


def test_seed_comments_include_xiaohongshu_style_nested_discussion(tmp_path) -> None:
    """示例评论包含小红书风格主评论和嵌套回复。"""

    client = _client(tmp_path)
    client.get("/reco/recommendations?user_id=user-1")

    comments = client.get(
        "/posts/post-library-seat/comments?user_id=user-1&sort=latest"
    ).json()["items"]

    first = next(item for item in comments if item["comment_id"] == "comment-matchmaking-1")
    assert first["author_name"] == "研一吃瓜群众"
    assert first["content"] == "这条件写得好认真哈哈哈，感觉室友本人应该挺靠谱，蹲一个后续。"
    assert first["replies"][0]["author_name"] == "楼主"
    assert first["replies"][0]["content"] == "是真的靠谱，我只是负责把关，不包分配成功哈哈。"
    assert any(item["content"] == "看到喜欢小动物和狗党直接加分，圈子简单也很加分。" for item in comments)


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
        f"/posts/{post_id}/comments?user_id=user-2",
        json={"content": "最新但低赞的评论"},
    ).json()
    for index in range(3, 24):
        client.post(
            f"/posts/{post_id}/comments/{old['comment_id']}/like?user_id=user-{index}"
        )

    default_items = client.get(
        f"/posts/{post_id}/comments?user_id=user-1&sort=default"
    ).json()["items"]
    latest_items = client.get(
        f"/posts/{post_id}/comments?user_id=user-1&sort=latest"
    ).json()["items"]

    assert default_items[0]["comment_id"] == old["comment_id"]
    assert latest_items[0]["comment_id"] == latest["comment_id"]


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
        f"/posts/{post_id}/comments?user_id=user-2",
        json={"content": "回复主评论", "parent_comment_id": comment["comment_id"]},
    )
    nested_response = client.post(
        f"/posts/{post_id}/comments?user_id=user-3",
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
        f"/posts/{post_id}/comments/{comment['comment_id']}/like?user_id=user-2"
    )
    second_like = client.post(
        f"/posts/{post_id}/comments/{comment['comment_id']}/like?user_id=user-2"
    )
    unlike = client.delete(
        f"/posts/{post_id}/comments/{comment['comment_id']}/like?user_id=user-2"
    )
    second_unlike = client.delete(
        f"/posts/{post_id}/comments/{comment['comment_id']}/like?user_id=user-2"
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
    """评论写操作要求 user_id，未知帖子或评论返回明确错误。"""

    client = _client(tmp_path)
    post_id = client.get("/reco/recommendations?user_id=user-1").json()["items"][0][
        "post_id"
    ]

    missing_user = client.post(
        f"/posts/{post_id}/comments",
        json={"content": "缺少用户"},
    )
    missing_post = client.post(
        "/posts/not-found/comments?user_id=user-1",
        json={"content": "未知帖子"},
    )
    missing_comment = client.post(
        f"/posts/{post_id}/comments/not-found/like?user_id=user-1"
    )

    assert missing_user.status_code == 422
    assert missing_post.status_code == 404
    assert missing_comment.status_code == 404
