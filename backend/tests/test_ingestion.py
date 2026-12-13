import pytest
from app.ingestion.chunking import chunk_pages, clean_text
from app.ingestion.parsers import parse_document, UnsupportedFileType


def test_txt_parsing():
    assert parse_document("a.txt", b"hello") == [(1, "hello")]


def test_unsupported_type():
    with pytest.raises(UnsupportedFileType):
        parse_document("a.exe", b"x")


def test_clean_text_normalizes():
    assert clean_text("a  b\r\n\n\n\nc\x00") == "a b\n\nc"


def test_chunks_preserve_page_and_section():
    pages = [(1, "1. Introduction\n" + "word " * 400), (2, "Second page body " * 50)]
    chunks = chunk_pages(pages, chunk_size=300, overlap=50)
    assert len(chunks) > 3
    assert {c.page for c in chunks} == {1, 2}
    assert chunks[0].section == "1. Introduction"
    assert all(len(c.text) <= 300 for c in chunks)
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))


def test_invalid_overlap():
    with pytest.raises(ValueError):
        chunk_pages([(1, "x")], chunk_size=100, overlap=100)


def test_sections_are_per_chunk_not_per_page():
    text = "1. Alpha\nalpha body text here.\n2. Beta\nbeta body text here."
    chunks = chunk_pages([(1, text)], chunk_size=200, overlap=20)
    by_section = {c.section: c.text for c in chunks}
    assert set(by_section) == {"1. Alpha", "2. Beta"}
    assert "beta" not in by_section["1. Alpha"] and "alpha" not in by_section["2. Beta"]
