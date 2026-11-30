from greentrak import theme


def test_outside_text_is_escaped_in_every_component():
    evil = '<script>alert("x")</script>'
    pieces = [
        theme.company_title(evil, [evil]),
        theme.rag_card(evil, "RED", [evil]),
        theme.verdict_card("SUPPORTED", evil, evil),
        theme.note_card(evil),
        theme.share_bar(evil, 0.5, "#fff", evil),
        theme.stat_card(evil, evil, "#fff"),
        theme.run_header(3, evil, evil, [evil]),
        theme.step_card(evil, evil, evil),
    ]
    for html in pieces:
        assert "<script>" not in html


def test_bar_width_is_clamped():
    assert "width:100.0%" in theme.share_bar("x", 4.2, "#fff")
    assert "width:0.0%" in theme.share_bar("x", -1, "#fff")


def test_brand_present():
    assert "GreenTrak" in theme.hero() and "by OSH Ventures" in theme.hero()


def test_logo_is_embedded_when_present_and_text_fallback_otherwise(tmp_path):
    assert theme.logo_data_uri(str(tmp_path)) == ""      # nothing in an empty folder
    theme.logo_data_uri.cache_clear()
    (tmp_path / "osh-ventures-logo.png").write_bytes(b"\x89PNG fake")
    uri = theme.logo_data_uri(str(tmp_path))
    assert uri.startswith("data:image/png;base64,")
    theme.logo_data_uri.cache_clear()


def test_shipped_logo_file_exists_and_is_used_in_the_hero():
    theme.logo_data_uri.cache_clear()
    assert theme.ASSETS_DIR.joinpath("osh-ventures-logo.png").is_file()
    assert "data:image/png;base64," in theme.hero()
    assert 'alt="OSH Ventures"' in theme.sidebar_brand()


def test_rating_colours_are_distinct():
    assert len(set(theme.RAG_COLOURS.values())) == 4
