"""notification_store 单元测试：建表、创建、去重、已读、分页。"""

import os
import sys
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "backend"))


@pytest.fixture
def nstore():
    """返回指向隔离临时库的 NotificationStore。"""
    from app.persistence.notification_store import NotificationStore
    from app.config import Settings
    import tempfile

    db_path = Path(tempfile.mkdtemp()) / "test_notif.sqlite3"
    # 使用临时 settings
    os.environ["APP_SQLITE_PATH"] = str(db_path)
    store = NotificationStore()
    # 覆盖 db_path 指向测试库
    store._db_path = str(db_path)
    return store


class TestCreateNotification:
    def test_create_returns_id(self, nstore):
        nid = nstore.create(
            recipient_user_id=2,
            sender_user_id=1,
            type="like",
            post_id="post-1",
            title="张三 赞了你的帖子",
            content='"测试帖"',
        )
        assert nid is not None
        assert nid > 0

    def test_self_notification_creates_record(self, nstore):
        """自己给自己点赞也创建通知（不再跳过）。"""
        nid = nstore.create(
            recipient_user_id=1,
            sender_user_id=1,
            type="like",
            post_id="post-1",
            title="自己赞自己",
            content="test",
        )
        assert nid is not None

    def test_duplicate_like_within_24h_updates_timestamp(self, nstore):
        """同一 sender 对同一 post 的同类型通知 24h 内去重。"""
        first = nstore.create(
            recipient_user_id=2, sender_user_id=1, type="like",
            post_id="post-1", title="赞", content="x",
        )
        second = nstore.create(
            recipient_user_id=2, sender_user_id=1, type="like",
            post_id="post-1", title="赞 again", content="y",
        )
        assert first == second  # 返回同一 ID

    def test_duplicate_collect_within_24h_dedup(self, nstore):
        first = nstore.create(
            recipient_user_id=2, sender_user_id=1, type="collect",
            post_id="post-1", title="收藏", content="x",
        )
        second = nstore.create(
            recipient_user_id=2, sender_user_id=1, type="collect",
            post_id="post-1", title="收藏 again", content="y",
        )
        assert first == second

    def test_comment_notifications_no_dedup(self, nstore):
        """评论通知不去重，每条评论独立。"""
        first = nstore.create(
            recipient_user_id=2, sender_user_id=1, type="comment",
            post_id="post-1", title="评论", content="第一条",
        )
        second = nstore.create(
            recipient_user_id=2, sender_user_id=1, type="comment",
            post_id="post-1", title="评论", content="第二条",
        )
        assert first is not None
        assert second is not None
        assert first != second

    def test_different_post_no_dedup(self, nstore):
        """不同帖子不触发去重。"""
        first = nstore.create(
            recipient_user_id=2, sender_user_id=1, type="like",
            post_id="post-1", title="赞", content="x",
        )
        second = nstore.create(
            recipient_user_id=2, sender_user_id=1, type="like",
            post_id="post-2", title="赞", content="y",
        )
        assert first != second

    def test_system_notification_works(self, nstore):
        nid = nstore.create(
            recipient_user_id=2, sender_user_id=0, type="system",
            title="系统通知", content="维护提醒",
        )
        assert nid is not None


class TestGetNotifications:
    def test_list_returns_items_for_user(self, nstore):
        nstore.create(
            recipient_user_id=2, sender_user_id=1, type="like",
            post_id="post-1", title="赞", content="x",
        )
        items = nstore.get_notifications(2)
        assert len(items) == 1
        assert items[0].type == "like"

    def test_list_empty_for_no_notifications(self, nstore):
        items = nstore.get_notifications(999)
        assert items == []

    def test_list_filtered_by_type(self, nstore):
        nstore.create(recipient_user_id=2, sender_user_id=1, type="like",
                      post_id="p1", title="赞", content="x")
        nstore.create(recipient_user_id=2, sender_user_id=1, type="comment",
                      post_id="p1", title="评论", content="y")
        items = nstore.get_notifications(2, type_filter="like")
        assert len(items) == 1
        assert items[0].type == "like"

    def test_list_paginated(self, nstore):
        for i in range(5):
            nstore.create(recipient_user_id=2, sender_user_id=1, type="like",
                          post_id=f"p{i}", title=f"赞{i}", content="x")
        page1 = nstore.get_notifications(2, page=1, page_size=2)
        page2 = nstore.get_notifications(2, page=2, page_size=2)
        assert len(page1) == 2
        assert len(page2) == 2
        # page1 + page2 无交集
        ids_page1 = {n.id for n in page1}
        ids_page2 = {n.id for n in page2}
        assert ids_page1.isdisjoint(ids_page2)


class TestMarkRead:
    def test_mark_single_read(self, nstore):
        nid = nstore.create(
            recipient_user_id=2, sender_user_id=1, type="like",
            post_id="post-1", title="赞", content="x",
        )
        assert nstore.mark_read(nid, 2) is True
        # 验证 is_read 已更新
        items = nstore.get_notifications(2)
        assert items[0].is_read is True

    def test_mark_read_wrong_user_returns_false(self, nstore):
        nid = nstore.create(
            recipient_user_id=2, sender_user_id=1, type="like",
            post_id="post-1", title="赞", content="x",
        )
        assert nstore.mark_read(nid, 999) is False

    def test_mark_read_nonexistent_returns_false(self, nstore):
        assert nstore.mark_read(99999, 2) is False

    def test_mark_all_read(self, nstore):
        for i in range(3):
            nstore.create(
                recipient_user_id=2, sender_user_id=1, type="like",
                post_id=f"p{i}", title=f"赞{i}", content="x",
            )
        count = nstore.mark_all_read(2)
        assert count == 3
        assert nstore.get_unread_count(2) == 0

    def test_mark_all_read_only_own(self, nstore):
        nstore.create(recipient_user_id=2, sender_user_id=1, type="like",
                      post_id="p1", title="用户2的", content="x")
        nstore.create(recipient_user_id=3, sender_user_id=1, type="like",
                      post_id="p1", title="用户3的", content="x")
        nstore.mark_all_read(2)
        # 只清用户2的未读
        assert nstore.get_unread_count(2) == 0
        assert nstore.get_unread_count(3) == 1


class TestUnreadCount:
    def test_unread_count_reflects_new_and_read(self, nstore):
        nstore.create(recipient_user_id=2, sender_user_id=1, type="like",
                      post_id="p1", title="赞", content="x")
        nstore.create(recipient_user_id=2, sender_user_id=1, type="comment",
                      post_id="p1", title="评论", content="y")
        assert nstore.get_unread_count(2) == 2
        nstore.mark_all_read(2)
        assert nstore.get_unread_count(2) == 0
