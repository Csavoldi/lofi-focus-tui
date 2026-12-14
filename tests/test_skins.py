"""Tests for the hardened .wsz skin archive parser (Winamp skin plan, Task 1).

All fixtures synthesize .wsz archives in memory — per the locked design
decision, the repo ships no skin assets of any kind.
"""

from __future__ import annotations

import io
import zipfile

import pytest

from lofi_focus_tui.skins import parser
from lofi_focus_tui.skins.palette import (
    VisPalette,
    build_palette,
    build_vis,
    contrast_ratio,
    ensure_contrast,
    hex_of,
    relative_luminance,
    rgb_of,
)
from lofi_focus_tui.skins.parser import (
    DEFAULT_BG,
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
from lofi_focus_tui.tui.themes import THEMES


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


def test_parse_viscolor_tolerates_trailing_commas_and_crlf():
    """Real .wsz packs (e.g. VADER1.wsz) carry trailing commas and CRLF;
    every line must still parse instead of silently falling back."""
    rows = ["0,128,255,", "0,128,255,"]                      # bg, grid
    rows += [f"{2 + i},{3 + i},{4 + i}," for i in range(16)]  # 2..17 spectrum top->bottom
    rows += [f"{20 + i},{21 + i},{22 + i}," for i in range(5)]  # 18..22 scope
    rows += ["255,255,255,"]                                  # 23 peak
    text = "\r\n".join(rows) + "\r\n"
    colors = parse_viscolor(text)
    assert colors.bg == (0, 128, 255)
    assert colors.grid == (0, 128, 255)
    # line 2 is the TOP stop; spectrum is stored bottom-to-top
    assert colors.spectrum[-1] == (2, 3, 4)
    assert colors.spectrum[0] == (17, 18, 19)
    assert colors.scope == tuple((20 + i, 21 + i, 22 + i) for i in range(5))
    assert colors.peak == (255, 255, 255)


def test_parse_viscolor_still_rejects_garbage():
    colors = parse_viscolor("not,a,color\n300,0,0\n1,2\n")
    assert colors.bg == DEFAULT_BG
    assert colors.spectrum == DEFAULT_SPECTRUM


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


# --- palette: WCAG contrast -------------------------------------------------


def test_relative_luminance_anchors():
    assert relative_luminance((0, 0, 0)) == 0.0
    assert relative_luminance((255, 255, 255)) == pytest.approx(1.0)


def test_contrast_ratio_anchors():
    assert contrast_ratio((255, 255, 255), (0, 0, 0)) == pytest.approx(21.0)
    assert contrast_ratio((10, 20, 30), (10, 20, 30)) == pytest.approx(1.0)


def test_hex_helpers_roundtrip():
    assert hex_of((255, 0, 4)) == "#ff0004"
    assert rgb_of("#FF0004") == (255, 0, 4)
    assert rgb_of("ff0004") == (255, 0, 4)
    assert rgb_of("nonsense") is None
    assert rgb_of(None) is None


def test_ensure_contrast_keeps_legible_pair_untouched():
    fg = (232, 226, 210)
    assert ensure_contrast(fg, (18, 18, 24)) == fg


def test_ensure_contrast_lightens_dark_foreground_on_dark_bg():
    out = ensure_contrast((40, 40, 40), (0, 0, 0))
    assert out != (40, 40, 40)
    assert contrast_ratio(out, (0, 0, 0)) >= 4.5


def test_ensure_contrast_darkens_bright_foreground_on_bright_bg():
    out = ensure_contrast((240, 240, 240), (255, 255, 255))
    assert out != (240, 240, 240)
    assert contrast_ratio(out, (255, 255, 255)) >= 4.5


def test_ensure_contrast_identical_fg_bg_still_reachable():
    out = ensure_contrast((128, 128, 128), (128, 128, 128))
    assert out != (128, 128, 128)
    assert contrast_ratio(out, (128, 128, 128)) >= 4.5


# --- palette: pledit mapping --------------------------------------------------


def test_palette_maps_pledit_fields():
    pledit = parse_pledit(FULL_PLEDIT)
    palette = build_palette(pledit, None, THEMES["city_pop"])
    assert palette.bg == "#000000"
    assert palette.panel_bg == "#445566"
    assert palette.selected_bg == "#880000"
    assert palette.value == "#ffffff"  # Normal, already legible on black
    assert palette.accent == "#00ff00"  # Current doubles as accent + ok
    assert palette.ok == "#00ff00"
    assert palette.label == "dim"  # non-hex theme label kept as-is
    assert rgb_of(palette.desc) is not None
    assert contrast_ratio(rgb_of(palette.desc), (0, 0, 0)) >= 4.5


def test_palette_repairs_illegible_skin_colors():
    pledit = parse_pledit("[Text]\nNormal=0A0A0A\nCurrent=050505\nNormalBG=020202\n")
    palette = build_palette(pledit, None, THEMES["city_pop"])
    bg = rgb_of(palette.bg)
    assert palette.bg == "#020202"
    assert palette.value != "#0a0a0a"
    assert contrast_ratio(rgb_of(palette.value), bg) >= 4.5
    assert contrast_ratio(rgb_of(palette.accent), bg) >= 4.5


def test_palette_info_uses_mb_fg_and_repairs_it():
    pledit = parse_pledit(FULL_PLEDIT)
    palette = build_palette(pledit, None, THEMES["city_pop"])
    # MbFG #112233 is too dark on the black NormalBG; it gets lightened.
    assert palette.info != "#112233"
    assert contrast_ratio(rgb_of(palette.info), (0, 0, 0)) >= 4.5
    assert palette.error == "#d46a6a"  # base theme error already legible


def test_palette_without_skin_data_is_base_theme_unchanged():
    base = THEMES["neon_tokyo"]
    palette = build_palette(None, None, base)
    assert palette.value == base.value
    assert palette.accent == base.accent
    assert palette.label == base.label
    assert palette.bg is None
    assert palette.panel_bg is None
    assert palette.selected_bg is None


def test_palette_empty_pledit_falls_back_to_base():
    pledit = parse_pledit("[Text]\nFont=Verdana 8\n")
    palette = build_palette(pledit, None, THEMES["city_pop"])
    assert palette.value == THEMES["city_pop"].value
    assert palette.bg is None


def test_palette_without_normal_bg_assumes_dark_terminal():
    pledit = parse_pledit("[Text]\nNormal=101010\nCurrent=202020\n")
    palette = build_palette(pledit, None, THEMES["city_pop"])
    assert palette.bg is None
    assert palette.value != "#101010"
    assert contrast_ratio(rgb_of(palette.value), (0, 0, 0)) >= 4.5


# --- palette: bitmap fallback --------------------------------------------------


def _bmp_bytes(width=275, height=116, bg=(20, 20, 25), patch=None):
    pytest.importorskip("PIL")
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (width, height), bg)
    if patch is not None:
        ImageDraw.Draw(img).rectangle(patch[0], fill=patch[1])
    buffer = io.BytesIO()
    img.save(buffer, format="BMP")
    return buffer.getvalue()


def test_palette_samples_main_bmp_when_pledit_missing():
    blob = make_wsz({"MAIN.BMP": _bmp_bytes(patch=([80, 30, 179, 69], (200, 180, 120)))})
    archive = load_wsz(blob)
    palette = build_palette(None, archive.files, THEMES["city_pop"])
    assert palette.bg == "#141419"  # modal color of main.bmp
    assert rgb_of(palette.value) is not None
    assert contrast_ratio(rgb_of(palette.value), rgb_of(palette.bg)) >= 4.5
    assert palette.selected_bg is None


def test_palette_bitmap_fallback_survives_corrupt_bmp():
    archive = load_wsz(make_wsz({"main.bmp": b"definitely not a bmp"}))
    palette = build_palette(None, archive.files, THEMES["city_pop"])
    assert palette.bg is None
    assert palette.value == THEMES["city_pop"].value


# --- vis palette ---------------------------------------------------------------


def test_build_vis_normalizes_hex_and_bottom_to_top_order():
    colors = SkinColors(
        bg=(1, 2, 3),
        grid=(4, 5, 6),
        spectrum=tuple((i, i, i) for i in range(16)),
        scope=tuple((200 + i, 0, 0) for i in range(5)),
        peak=(9, 9, 9),
    )
    vis = build_vis(colors)
    assert vis.bg == "#010203"
    assert vis.grid == "#040506"
    assert vis.spectrum[0] == "#000000"  # bottom stop
    assert vis.spectrum[15] == "#0f0f0f"
    assert vis.scope[4] == "#cc0000"
    assert vis.peak == "#090909"
    payload = vis.to_json()
    assert len(payload["spectrum"]) == 16
    assert len(payload["scope"]) == 5
    assert payload["grid"] == "#040506"


def test_build_vis_grid_defaults_to_classic_303030():
    # Skins without a usable viscolor.txt line 2 keep the classic Winamp
    # grid grey; the default must survive both construction paths.
    assert build_vis(SkinColors()).grid == "#303030"
    assert build_vis(SkinColors()).to_json()["grid"] == "#303030"
    palette = VisPalette(
        bg="#000000", peak="#ffffff", spectrum=("#000000",) * 16, scope=("#00ff00",) * 5
    )
    assert palette.grid == "#303030"
    assert palette.to_json()["grid"] == "#303030"


def test_full_skin_payload_shape():
    blob = make_wsz(
        {
            "VisColor.txt": FULL_VISCOLOR.encode(),
            "Pledit.TXT": FULL_PLEDIT.encode(),
        }
    )
    archive = load_wsz(blob)
    palette = build_palette(archive.pledit, archive.files, THEMES["city_pop"])
    vis = build_vis(archive.vis)
    payload = {"palette": palette.to_json(), "vis": vis.to_json()}
    assert payload["palette"]["bg"] == "#000000"
    assert payload["palette"]["value"] == "#ffffff"
    assert len(payload["vis"]["spectrum"]) == 16
    assert payload["vis"]["spectrum"][0] == "#111213"  # bottom stop = file line 17
    # viscolor.txt line 2 ("1,2,3") is the grid dots color.
    assert payload["vis"]["grid"] == "#010203"


# --- final-review fixes: panel/selected backgrounds and oversized imports ----


def test_palette_normalizes_fgs_against_panel_and_selected_bgs():
    # Dark NormalBG but light MbBG/SelectedBG: the UI paints value/accent/desc
    # on panel_bg (clock, pills, header bar) and rows on selected_bg, so those
    # pairs must clear WCAG AA too — not just the NormalBG reference.
    pledit = parse_pledit(
        "[Text]\nNormal=FF00FF\nCurrent=00FF00\nNormalBG=101010\n"
        "MbBG=E0E0E0\nSelectedBG=D0D0D0\n"
    )
    palette = build_palette(pledit, None, THEMES["city_pop"])
    panel = rgb_of(palette.panel_bg)
    selected = rgb_of(palette.selected_bg)
    assert panel is not None and selected is not None
    # value/desc render on the header bar + clock, accent on the header,
    # label on the pills — all four go through ensure_contrast_all, so these
    # three (label is a theme name here) must clear AA on every surface.
    for field in ("value", "accent", "desc"):
        fg = rgb_of(getattr(palette, field))
        assert fg is not None
        assert contrast_ratio(fg, panel) >= 4.5, f"{field} unreadable on panel_bg"
        assert (
            contrast_ratio(fg, selected) >= 4.5
        ), f"{field} unreadable on selected_bg"


def test_oversized_local_file_is_rejected_before_reading(tmp_path, monkeypatch):
    # The 5MB compressed cap must fail fast: stat the file, reject, never read.
    big = tmp_path / "huge.wsz"
    big.write_bytes(b"\x00" * (parser.MAX_COMPRESSED_BYTES + 1))
    read_calls: list = []
    real_read_bytes = parser.Path.read_bytes

    def spy(self):
        read_calls.append(self)
        return real_read_bytes(self)

    monkeypatch.setattr(parser.Path, "read_bytes", spy)
    with pytest.raises(SkinParseError, match="compressed size"):
        parser.load_wsz(big)
    assert read_calls == [], "oversized file was read into memory before the cap check"
