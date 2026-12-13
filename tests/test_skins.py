"""Tests for the hardened .wsz skin archive parser (Winamp skin plan, Task 1).

All fixtures synthesize .wsz archives in memory — per the locked design
decision, the repo ships no skin assets of any kind.
"""

from __future__ import annotations

import io
import zipfile

import pytest

from lofi_focus_tui.skins import parser
from lofi_focus_tui.skins.parser import (
    DEFAULT_PEAK,
    DEFAULT_SCOPE,
    DEFAULT_SPECTRUM,
    PleditText,
    SkinColors,
    SkinParseError,
    load_wsz,
    parse_pledit,
    parse_viscolor,
)


def make_wsz(files: dict[str, bytes]) -> bytes:
    """Build an in-memory .wsz archive from a name->content mapping."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def viscolor_line(index: int) -> str:
    return f"{index},{index + 1},{index + 2}"


FULL_VISCOLOR = "\n".join(viscolor_line(i) for i in range(24))

FULL_PLEDIT = (
    "[Text]\n"
    "Normal=FFFFFF\n"
    "Current=#00FF00\n"
    "NormalBG=000000\n"
    "SelectedBG=880000\n"
    "MbFG=112233\n"
    "MbBG=445566\n"
    "Font=Verdana 8\n"
)


# --- viscolor.txt -----------------------------------------------------------


def test_viscolor_full_file_maps_top_to_bottom_gradient():
    vis = parse_viscolor(FULL_VISCOLOR)
    assert vis.bg == (0, 1, 2)
    assert vis.grid == (1, 2, 3)
    assert vis.peak == (23, 24, 25)
    assert vis.scope[0] == (18, 19, 20)
    assert vis.scope[4] == (22, 23, 24)
    # The file stores the 16-stop gradient top-to-bottom (line 2 = top,
    # line 17 = bottom); SkinColors.spectrum is normalized bottom-to-top.
    assert vis.spectrum[15] == (2, 3, 4)
    assert vis.spectrum[0] == (17, 18, 19)
    assert len(vis.spectrum) == 16
    assert len(vis.scope) == 5


def test_viscolor_strips_comments_and_whitespace():
    text = "\n".join(
        [
            "  10, 20, 30  // analyzer bg",
            "40,50,60 ; grid",
            *[viscolor_line(i) for i in range(2, 18)],
            *[viscolor_line(i) for i in range(18, 23)],
            viscolor_line(23),
        ]
    )
    vis = parse_viscolor(text)
    assert vis.bg == (10, 20, 30)
    assert vis.grid == (40, 50, 60)


def test_viscolor_truncated_file_pads_classic_defaults():
    lines = [viscolor_line(i) for i in range(10)]
    vis = parse_viscolor("\n".join(lines))
    assert vis.bg == (0, 1, 2)  # parsed prefix survives
    # Missing lines fall back to the classic green-to-red defaults.
    assert vis.spectrum[0] == DEFAULT_SPECTRUM[0]
    assert vis.peak == DEFAULT_PEAK
    assert tuple(vis.scope) == tuple(DEFAULT_SCOPE)


def test_viscolor_missing_file_is_all_defaults():
    vis = parse_viscolor(None)
    assert vis == SkinColors()
    assert vis.spectrum[0] == (0, 255, 0)  # classic green at the bottom
    assert vis.spectrum[15] == (255, 0, 0)  # red at the top


def test_viscolor_malformed_lines_fall_back_per_line():
    lines = [viscolor_line(i) for i in range(24)]
    lines[0] = "10,20"  # wrong field count
    lines[1] = "a,b,c"  # non-numeric
    lines[2] = "300,-1,5"  # out of range
    vis = parse_viscolor("\n".join(lines))
    assert vis.bg == SkinColors().bg
    assert vis.grid == SkinColors().grid
    assert vis.spectrum[15] == DEFAULT_SPECTRUM[15]  # line 2 was malformed
    assert vis.spectrum[14] == (3, 4, 5)  # line 3 parsed fine


def test_viscolor_extra_lines_are_ignored():
    text = FULL_VISCOLOR + "\n99,99,99\n100,100,100"
    vis = parse_viscolor(text)
    assert vis.bg == (0, 1, 2)
    assert vis.peak == (23, 24, 25)


def test_viscolor_handles_crlf():
    vis = parse_viscolor(FULL_VISCOLOR.replace("\n", "\r\n"))
    assert vis.bg == (0, 1, 2)
    assert vis.peak == (23, 24, 25)


# --- pledit.txt --------------------------------------------------------------


def test_pledit_parses_text_section():
    pledit = parse_pledit(FULL_PLEDIT)
    assert pledit.normal == "#ffffff"
    assert pledit.current == "#00ff00"
    assert pledit.normal_bg == "#000000"
    assert pledit.selected_bg == "#880000"
    assert pledit.mb_fg == "#112233"
    assert pledit.mb_bg == "#445566"
    assert pledit.font == "Verdana 8"


def test_pledit_handles_crlf_and_missing_hash():
    text = FULL_PLEDIT.replace("\n", "\r\n").replace("#00FF00", "00FF00")
    pledit = parse_pledit(text)
    assert pledit.current == "#00ff00"


def test_pledit_missing_keys_are_none():
    pledit = parse_pledit("[Text]\nNormal=ABCDEF\n")
    assert pledit.normal == "#abcdef"
    assert pledit.current is None
    assert pledit.font is None


def test_pledit_invalid_hex_is_ignored():
    pledit = parse_pledit("[Text]\nNormal=XYZXYZ\nCurrent=12345\n")
    assert pledit.normal is None
    assert pledit.current is None


def test_pledit_strips_utf8_bom():
    pledit = parse_pledit("\ufeff[Text]\nNormal=ABCDEF\n")
    assert pledit.normal == "#abcdef"


def test_pledit_missing_file_is_empty():
    pledit = parse_pledit(None)
    assert pledit == PleditText()


# --- archive loading & security ----------------------------------------------


def test_load_wsz_empty_archive_is_valid():
    skin = load_wsz(make_wsz({}))
    assert skin.files == {}
    assert skin.vis == SkinColors()
    assert skin.pledit is None


def test_load_wsz_resolves_members_case_insensitively():
    blob = make_wsz(
        {
            "MAIN.BMP": b"\x00\x01",
            "VisColor.txt": FULL_VISCOLOR.encode(),
            "Pledit.TXT": FULL_PLEDIT.encode(),
        }
    )
    skin = load_wsz(blob)
    assert set(skin.files) == {"main.bmp", "viscolor.txt", "pledit.txt"}
    assert skin.vis.bg == (0, 1, 2)
    assert skin.pledit is not None
    assert skin.pledit.normal == "#ffffff"


def test_load_wsz_unwraps_nested_top_level_folder():
    blob = make_wsz(
        {
            "Cool Skin/viscolor.txt": FULL_VISCOLOR.encode(),
            "Cool Skin/pledit.txt": FULL_PLEDIT.encode(),
        }
    )
    skin = load_wsz(blob)
    assert "viscolor.txt" in skin.files
    assert skin.vis.bg == (0, 1, 2)


def test_load_wsz_prefers_root_member_on_duplicate_basename():
    blob = make_wsz(
        {
            "sub/viscolor.txt": b"5,5,5\n" + FULL_VISCOLOR.encode(),
            "viscolor.txt": FULL_VISCOLOR.encode(),
        }
    )
    skin = load_wsz(blob)
    assert skin.vis.bg == (0, 1, 2)  # root-level member wins


def test_load_wsz_rejects_non_zip():
    with pytest.raises(SkinParseError):
        load_wsz(b"this is definitely not a zip archive")


def test_load_wsz_rejects_truncated_zip():
    blob = make_wsz({"viscolor.txt": FULL_VISCOLOR.encode()})
    with pytest.raises(SkinParseError):
        load_wsz(blob[:-20])


def test_load_wsz_rejects_too_many_entries(monkeypatch):
    monkeypatch.setattr(parser, "MAX_FILE_COUNT", 5)
    blob = make_wsz({f"f{i}.txt": b"x" for i in range(6)})
    with pytest.raises(SkinParseError):
        load_wsz(blob)


def test_load_wsz_rejects_oversized_uncompressed(monkeypatch):
    monkeypatch.setattr(parser, "MAX_UNCOMPRESSED_BYTES", 100)
    blob = make_wsz({"big.txt": b"\x00" * 300})
    with pytest.raises(SkinParseError):
        load_wsz(blob)


def test_load_wsz_rejects_oversized_compressed_bytes(monkeypatch):
    monkeypatch.setattr(parser, "MAX_COMPRESSED_BYTES", 10)
    blob = make_wsz({"big.txt": b"\x00" * 300})
    assert len(blob) > 10
    with pytest.raises(SkinParseError):
        load_wsz(blob)


def test_load_wsz_rejects_oversized_compressed_path(tmp_path, monkeypatch):
    monkeypatch.setattr(parser, "MAX_COMPRESSED_BYTES", 10)
    path = tmp_path / "skin.wsz"
    path.write_bytes(make_wsz({"big.txt": b"\x00" * 300}))
    with pytest.raises(SkinParseError):
        load_wsz(path)


def test_load_wsz_skips_traversal_and_absolute_members():
    blob = make_wsz(
        {
            "../evil.txt": b"nope",
            "/etc/evil.txt": b"nope",
            "C:\\evil.txt": b"nope",
            "viscolor.txt": FULL_VISCOLOR.encode(),
        }
    )
    skin = load_wsz(blob)
    assert set(skin.files) == {"viscolor.txt"}
    assert len(skin.warnings) == 3
    assert skin.vis.bg == (0, 1, 2)


def test_load_wsz_skips_disallowed_and_nested_wsz_members():
    blob = make_wsz(
        {
            "skin.exe": b"MZ",
            "readme.nfo": b"text",
            "inner.wsz": b"PK",
            "viscolor.txt": FULL_VISCOLOR.encode(),
        }
    )
    skin = load_wsz(blob)
    assert set(skin.files) == {"viscolor.txt"}
    assert len(skin.warnings) == 3


def test_load_wsz_accepts_path_input(tmp_path):
    path = tmp_path / "skin.wsz"
    path.write_bytes(make_wsz({"viscolor.txt": FULL_VISCOLOR.encode()}))
    skin = load_wsz(path)
    assert skin.source == path
    assert skin.vis.bg == (0, 1, 2)
