"""화면 스모크 테스트: 목록, 상세, 작성 화면이 뜨는지 확인합니다."""


def test_home_shows_feed_with_author_tags_and_date(client):
    html = client.get("/").get_data(as_text=True)
    for text in ["지금 꼭 봐야 할 소식", "인기 소식", "오늘의 시장 분위기",
                 "관심 코인", "투자 조언이 아닙니다", "AI 도우미",
                 "#ETF", "student03", "12.11 14:30"]:
        assert text in html, text
    # 홈 단순화(12-12): 마켓 사이드바와 키워드 롤링 바는 홈에서 뺐습니다.
    assert "키워드로 보는 이슈" not in html and "market-list" not in html


def test_detail_page_hides_image_when_post_has_none(client):
    html = client.get("/posts/3").get_data(as_text=True)
    assert "이미지 자리" not in html and "detail-image" not in html


def test_detail_page_shows_comments_and_ai_button(client):
    res = client.get("/posts/3")
    html = res.get_data(as_text=True)
    assert res.status_code == 200
    assert "커뮤니티 반응" in html and "요약 보기" in html and "투자 조언이 아닙니다" in html


def test_detail_page_404(client):
    assert client.get("/posts/9999").status_code == 404


def test_write_page_has_form_and_ai_check_button(client):
    html = client.get("/posts/new").get_data(as_text=True)
    assert 'name="title"' in html and 'name="tags"' in html and "AI로 점검" in html


def test_pages_load_astryx_theme_before_own_css(client):
    """Astryx 테마 CSS가 우리 style.css보다 먼저 와야 우리 규칙이 이깁니다."""
    html = client.get("/").get_data(as_text=True)
    assert 'data-astryx-theme="neutral"' in html
    assert html.index("vendor/astryx/theme-neutral.css") < html.index("css/style.css")
    assert client.get("/static/vendor/astryx/theme-neutral.css").status_code == 200


def test_pages_show_coinbrief_logo_and_favicon(client):
    html = client.get("/").get_data(as_text=True)
    assert "<title>CoinBrief</title>" in html and "img/logo.svg" in html and "img/logo-mark.svg" in html
    assert client.get("/static/img/logo.svg").status_code == 200
