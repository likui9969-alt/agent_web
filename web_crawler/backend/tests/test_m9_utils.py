"""M9 工具层单元测试。

覆盖 URL 工具与 HTML 清洗的核心边界场景。
"""

from __future__ import annotations

import sys
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from tools.html_cleaner import clean_html_for_output, preprocess_html
from tools.url_utils import (
    clean_url_list,
    dedup_urls,
    extract_root_url_from_text,
    get_domain,
    get_root_url,
    is_same_domain,
    is_valid_url,
    normalize_url,
    should_skip_url,
    to_absolute_url,
)


def test_normalize_url():
    """标准化应统一协议/域名大小写，保留 path/query/fragment。"""
    assert normalize_url("  HTTPS://EXAMPLE.COM/Path  ") == "https://example.com/Path"
    assert normalize_url("http://example.com/?A=1&B=2") == "http://example.com/?A=1&B=2"
    assert normalize_url("http://example.com/page#section") == "http://example.com/page#section"
    assert normalize_url("") == ""


def test_is_valid_url():
    """合法性校验只接受 http/https 且含 host。"""
    assert is_valid_url("https://example.com") is True
    assert is_valid_url("http://example.com/path") is True
    assert is_valid_url("ftp://example.com") is False
    assert is_valid_url("example.com") is False
    assert is_valid_url("javascript:void(0)") is False
    assert is_valid_url("") is False


def test_should_skip_url():
    """辅助链接、JS 伪协议、文件下载应被跳过。"""
    assert should_skip_url("javascript:void(0)") is True
    assert should_skip_url("mailto:a@b.com") is True
    assert should_skip_url("/about.html", "查看更多") is True
    assert should_skip_url("/news.pdf") is True
    assert should_skip_url("/about.html", "关于我们") is False


def test_to_absolute_url():
    """相对路径补全与绝对 URL 原样返回。"""
    assert to_absolute_url("http://example.com/dir/page.html", "/img.jpg") == "http://example.com/img.jpg"
    assert to_absolute_url("http://example.com/dir/page.html", "other.html") == "http://example.com/dir/other.html"
    assert to_absolute_url("http://example.com", "https://other.com/") == "https://other.com/"
    assert to_absolute_url("http://example.com", "") == ""


def test_dedup_urls():
    """去重并保持顺序。"""
    assert dedup_urls(["http://a.com", "http://A.COM", "http://b.com", "http://a.com"]) == [
        "http://a.com",
        "http://b.com",
    ]


def test_clean_url_list():
    """清洗列表应完成绝对化、去重、过滤。"""
    urls = ["/about.html", "javascript:void(0)", "http://example.com/about.html", "../contact.html"]
    result = clean_url_list(urls, "http://example.com/dir/page.html")
    assert "http://example.com/about.html" in result
    assert "http://example.com/contact.html" in result
    assert "javascript:void(0)" not in result
    assert len(result) == len(set(result))


def test_extract_root_url_from_text():
    """从自然语言中提取官网 URL。"""
    text = "请帮我抓取 https://www.example.com/about.html 的内容，谢谢。"
    assert extract_root_url_from_text(text) == "https://www.example.com/about.html"
    assert extract_root_url_from_text("") is None
    assert extract_root_url_from_text("没有网址") is None


def test_domain_helpers():
    """域名提取与比较。"""
    assert get_domain("https://WWW.Example.COM/path") == "www.example.com"
    assert get_root_url("http://example.com/path") == "http://example.com"
    assert is_same_domain("https://www.example.com", "http://www.example.com") is True
    assert is_same_domain("https://a.example.com", "https://b.example.com") is False
    assert is_same_domain("https://example.com", "https://other.com") is False


def test_preprocess_html_removes_script_and_noise():
    """预处理应删除脚本、样式、导航、页脚等噪音。"""
    html = """
    <html><head><style>.a{}</style></head><body>
      <nav>首页 | 关于</nav>
      <script>alert(1)</script>
      <h1>正文</h1>
      <p>河南邦农种业有限公司成立于2010年。</p>
      <footer>版权所有</footer>
    </body></html>
    """
    result = preprocess_html(html, "http://example.com/page.html")
    assert "<script>" not in result
    assert "<style>" not in result
    assert "<nav>" not in result
    assert "<footer>" not in result
    assert "正文" in result


def test_preprocess_html_image_absolute_and_lazy():
    """预处理应识别懒加载图片并绝对化路径。"""
    html = """
    <html><body>
      <img data-src="/lazy.jpg" src="placeholder.png">
      <img src="/normal.jpg">
    </body></html>
    """
    result = preprocess_html(html, "http://example.com/dir/page.html")
    assert "http://example.com/lazy.jpg" in result
    assert "placeholder.png" not in result
    assert "http://example.com/normal.jpg" in result


def test_clean_html_for_output_basic():
    """清洗输出保留标题、正文、图片，删除导航。"""
    html = """
    <html><body>
      <nav>首页 | 关于</nav>
      <h1>公司简介</h1>
      <p>河南邦农种业有限公司成立于2010年，专注于种子研发、生产和销售。</p>
      <img src=\"/company.jpg\" width=\"100\">
    </body></html>
    """
    result, warnings = clean_html_for_output(html, "http://example.com/page.html")
    assert "公司简介" in result
    assert "河南邦农种业" in result
    assert "http://example.com/company.jpg" in result
    assert "<nav>" not in result
    assert 'width="100"' not in result
    assert len(warnings) == 0


def test_clean_html_for_output_illegal_script():
    """检测到 eval/alert 等非法脚本应拒绝处理。"""
    html = "<html><body><script>alert('xss')</script><h1>标题</h1></body></html>"
    result, warnings = clean_html_for_output(html, "http://example.com/page.html")
    assert "无法处理非法内容" in result
    assert any("非法脚本" in w for w in warnings)


def test_clean_html_for_output_remove_duplicate_title():
    """重复标题应只保留第一个。"""
    html = """
    <html><body>
      <h1>公司简介</h1>
      <p>正文内容超过二十个字所以应该居中显示。</p>
      <h1>公司简介</h1>
      <p>另一段内容。</p>
    </body></html>
    """
    result, _ = clean_html_for_output(html, "http://example.com/page.html")
    assert result.count("公司简介") == 1


def test_clean_html_for_output_remove_duplicate_image():
    """重复图片应保留后出现的一张。"""
    html = """
    <html><body>
      <h1>图集</h1>
      <img src="http://example.com/a.jpg">
      <img src="http://example.com/a.jpg">
      <img src="http://example.com/b.jpg">
    </body></html>
    """
    result, _ = clean_html_for_output(html, "http://example.com/page.html")
    assert result.count("a.jpg") == 1
    assert result.count("b.jpg") == 1


def test_detect_illegal_content():
    """detect_illegal_content 应识别 eval/alert 等危险脚本。"""
    from tools.html_cleaner import detect_illegal_content
    assert detect_illegal_content("<script>alert('xss')</script>") is not None
    assert detect_illegal_content("<script>eval('1+1')</script>") is not None
    assert detect_illegal_content("<p>正常内容</p>") is None


if __name__ == "__main__":
    print("\n=== M9 工具层单元测试 ===\n")
    test_normalize_url()
    test_is_valid_url()
    test_should_skip_url()
    test_to_absolute_url()
    test_dedup_urls()
    test_clean_url_list()
    test_extract_root_url_from_text()
    test_domain_helpers()
    test_preprocess_html_removes_script_and_noise()
    test_preprocess_html_image_absolute_and_lazy()
    test_clean_html_for_output_basic()
    test_clean_html_for_output_illegal_script()
    test_clean_html_for_output_remove_duplicate_title()
    test_clean_html_for_output_remove_duplicate_image()
    test_detect_illegal_content()
    print("\n=== M9 工具层测试完成 ===")
