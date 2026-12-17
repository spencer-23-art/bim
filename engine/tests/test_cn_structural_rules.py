from bim_ai_studio.rules.cn_structural import (
    is_valid_axis_label,
    parse_beam_tag,
    parse_column_tag,
    parse_elevation_text,
)


def test_parse_22g101_beam_tags():
    b1 = parse_beam_tag("WKL7(3) 400x700")
    assert b1 is not None
    assert b1.code == "WKL7"
    assert b1.span_count == 3
    assert b1.section is not None
    assert b1.section.width_mm == 400.0
    assert b1.section.depth_mm == 700.0

    b2 = parse_beam_tag("KL3(4A) 350×700 (-0.050)")
    assert b2 is not None
    assert b2.cantilever_flag == "A"
    assert b2.elevation_offset_mm == -50.0

    b3 = parse_beam_tag("GL1 H400x200x8x12")
    assert b3 is not None
    assert b3.material == "STEEL"
    assert b3.section is not None and b3.section.shape == "h_steel"

    # Reject design-note clauses
    assert parse_beam_tag("当编号为KL的楼层框架梁的端部支座为柱时应按WKL要求执行。") is None

    b4 = parse_beam_tag("JLL3(梁顶标高-1.100)")
    assert b4 is not None
    assert b4.code == "JLL3"
    assert b4.absolute_top_elevation_mm == -1100.0


def test_parse_column_and_elevation_and_axis():
    c1 = parse_column_tag("GZ1")
    assert c1 is not None and c1.code == "GZ1"
    assert parse_column_tag("GL1与GZ1弱轴方向刚接节点详图") is None

    assert parse_elevation_text("%%P0.000") == 0.0
    assert parse_elevation_text("柱顶标高1.200") == 1200.0
    assert parse_elevation_text("4.3.10 起重机械安装拆卸作业前") is None

    assert is_valid_axis_label("A") is True
    assert is_valid_axis_label("3a") is True
    assert is_valid_axis_label("O") is False
