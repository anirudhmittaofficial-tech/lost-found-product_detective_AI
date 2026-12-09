import io
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import agents
import security


class DummyUpload:
    """Minimal file-like object mimicking Streamlit UploadedFile."""

    def __init__(self, name: str, data: bytes):
        self.name = name
        self._data = data

    def getvalue(self) -> bytes:
        return self._data


def test_fake_jpg_containing_plain_text_is_rejected():
    fake = DummyUpload("photo.jpg", b"this is just plain text, not a jpeg")
    ok, msg, data, mime, _ = security.validate_upload(fake)
    assert ok is False
    assert "invalid" in msg.lower()
    assert data is None


def test_real_jpeg_and_png_headers_accepted():
    jpg = DummyUpload("real.jpg", b"\xff\xd8\xff\xe0\x00\x10JFIF")
    ok_j, _, _, mime_j, _ = security.validate_upload(jpg)
    assert ok_j is True
    assert mime_j == "image/jpeg"

    png = DummyUpload("real.png", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
    ok_p, _, _, mime_p, _ = security.validate_upload(png)
    assert ok_p is True
    assert mime_p == "image/png"


def test_oversized_6mb_and_empty_file_rejected():
    big = DummyUpload("big.jpg", b"\xff\xd8\xff" + b"0" * (6 * 1024 * 1024))
    ok_big, msg_big, _, _, _ = security.validate_upload(big)
    assert ok_big is False
    assert "5 mb" in msg_big.lower()

    empty = DummyUpload("empty.png", b"")
    ok_emp, msg_emp, _, _, _ = security.validate_upload(empty)
    assert ok_emp is False
    assert "empty" in msg_emp.lower()


def test_name_containing_script_tag_is_rejected():
    assert security.has_html_tags("<script>alert(1)</script>") is True
    assert security.has_html_tags("Alex Morgan") is False


def test_clean_text_trims_and_truncates():
    raw = "   hello\x00world\x07   "
    cleaned = security.clean_text(raw, 5)
    assert cleaned == "hello"


def test_sensitive_items_detected():
    assert security.is_sensitive({"category": "Other"}, "black wallet") is True
    assert security.is_sensitive({"category": "ID"}, "Aadhar card") is True
    assert security.is_sensitive({"category": "Electronics"}, "blue water bottle") is False


def test_tag_item_caching_calls_gemini_once_for_same_image(monkeypatch):
    agents._tag_item_cached.clear()
    mock_model = MagicMock()
    mock_resp = MagicMock()
    mock_resp.text = json.dumps(
        {
            "category": "Electronics",
            "color": "black",
            "brand": "Sony",
            "unique_marks": "",
            "contents": "",
            "public_description": "Black headphones",
        }
    )
    mock_model.generate_content.return_value = mock_resp
    monkeypatch.setattr(agents, "_get_model", lambda: mock_model)

    img_bytes = b"\xff\xd8\xff\xe0same-image-bytes"
    res1 = agents.tag_item(img_bytes, "image/jpeg")
    res2 = agents.tag_item(img_bytes, "image/jpeg")

    assert res1 == res2
    assert mock_model.generate_content.call_count == 1
