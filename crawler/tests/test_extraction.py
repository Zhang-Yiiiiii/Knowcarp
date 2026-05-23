"""Tests for content extraction from WeChat and Tieba HTML."""
from bs4 import BeautifulSoup
from crawler.sites.wechat import WechatCrawler
from crawler.sites.tieba import TiebaCrawler


WECHAT_HTML = """
<html><head><title>测试文章</title>
<meta property="og:title" content="OG测试标题" />
</head><body>
<div id="activity-name">WeChat活动标题</div>
<div id="js_content">
  <p>这是第一段内容</p>
  <p>这是第二段内容</p>
  <span style="display:none">隐藏内容</span>
</div>
<script>var ct="1778896800"</script>
</body></html>
"""

TIEBA_HTML = """
<html><body>
<li class="list_item post_list_item j_post_l">
  楼主 只看楼主 这是楼主的帖子内容 操作 收藏 回复 举报
</li>
<li class="list_item post_list_item j_post_l">
  回复者 这是第一条回复 操作 收藏 回复 举报
</li>
<li class="list_item post_list_item j_post_l">
  回复者 这是第一条回复 操作 收藏 回复 举报
</li>
</body></html>
"""


class TestWechatExtraction:
    def test_title_from_tag(self):
        c = WechatCrawler.__new__(WechatCrawler)
        soup = BeautifulSoup(WECHAT_HTML, "lxml")
        title = c._extract_title(soup)
        assert "WeChat活动标题" in title

    def test_content_removes_hidden(self):
        c = WechatCrawler.__new__(WechatCrawler)
        soup = BeautifulSoup(WECHAT_HTML, "lxml")
        content = c._extract_content(soup)
        assert "第一段内容" in content
        assert "第二段内容" in content
        assert "隐藏内容" not in content

    def test_extract_returns_tuple(self):
        c = WechatCrawler.__new__(WechatCrawler)
        title, content = c.extract(WECHAT_HTML, "http://test.url")
        assert title == "WeChat活动标题"
        assert len(content) > 0


class TestTiebaExtraction:
    def test_dedup_posts(self):
        c = TiebaCrawler.__new__(TiebaCrawler)
        soup = BeautifulSoup(TIEBA_HTML, "lxml")
        content = c._extract_content(soup)
        # 3 posts but 2 unique
        assert content.count("---") == 1  # 2 posts, 1 separator

    def test_strips_ui_noise(self):
        c = TiebaCrawler.__new__(TiebaCrawler)
        soup = BeautifulSoup(TIEBA_HTML, "lxml")
        content = c._extract_content(soup)
        assert "操作" not in content
        assert "收藏" not in content
        assert "举报" not in content
        assert "只看楼主" not in content

    def test_title_returns_empty(self):
        c = TiebaCrawler.__new__(TiebaCrawler)
        soup = BeautifulSoup(TIEBA_HTML, "lxml")
        assert c._extract_title(soup) == ""
