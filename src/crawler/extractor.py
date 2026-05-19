import re
import logging
from bs4 import BeautifulSoup, Tag

logger = logging.getLogger(__name__)

# Tags/elements to strip before extraction
_REMOVE_TAGS = [
    "script", "style", "nav", "footer", "header",
    "noscript", "iframe", "form", "select", "input", "button",
]

# CSS class/id keywords that indicate non-content regions
_NOISE_PATTERNS = re.compile(
    r"(nav|footer|header|sidebar|side-bar|comment|advertisement|ad-|menu|toolbar"
    r"|breadcrumb|pagination|share|social|related|recommend|hotlink|popup"
    r"|copyright|search-box|login|register)",
    re.IGNORECASE,
)


class ContentExtractor:
    """Extract readable main content from HTML pages."""

    @staticmethod
    def extract(html: str, url: str = "") -> dict:
        """Return {title, text, links} from raw HTML."""
        soup = BeautifulSoup(html, "lxml")

        title = ContentExtractor._extract_title(soup)
        ContentExtractor._remove_noise(soup)
        text = ContentExtractor._extract_text(soup)
        links = ContentExtractor._extract_links(soup, url)

        return {
            "title": title,
            "text": text,
            "links": links,
        }

    @staticmethod
    def _extract_title(soup: BeautifulSoup) -> str:
        if soup.title and soup.title.string:
            return soup.title.string.strip()
        h1 = soup.find("h1")
        if h1:
            return h1.get_text(strip=True)
        return ""

    @staticmethod
    def _remove_noise(soup: BeautifulSoup):
        # Remove script/style/nav/footer etc.
        for tag_name in _REMOVE_TAGS:
            for t in soup.find_all(tag_name):
                t.decompose()

        # Remove elements with noise class/id
        for attr in ("class", "id"):
            for tag in soup.find_all(attrs={attr: True}):
                value = " ".join(tag.get(attr, [])) if isinstance(tag.get(attr), list) else tag.get(attr, "")
                if _NOISE_PATTERNS.search(value):
                    tag.decompose()

    @staticmethod
    def _extract_text(soup: BeautifulSoup) -> str:
        """Get clean body text, collapsing whitespace."""
        body = soup.find("body")
        root = body if body else soup
        text = root.get_text(separator="\n", strip=True)
        # Collapse multiple blank lines
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()

    @staticmethod
    def _extract_links(soup: BeautifulSoup, base_url: str) -> list[str]:
        """Extract all unique absolute links from the page."""
        links: set[str] = set()
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if href.startswith("javascript:") or href.startswith("#"):
                continue
            from urllib.parse import urljoin
            full = urljoin(base_url, href)
            # Keep only http/https
            if full.startswith(("http://", "https://")):
                links.add(full)
        return sorted(links)
