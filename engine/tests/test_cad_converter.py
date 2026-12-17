from pathlib import Path
from bim_ai_studio.cad.converter import convert_dwg_to_dxf
from bim_ai_studio.config import StudioConfig


def test_converter_missing_dwg_raises(tmp_path: Path):
    import pytest

    with pytest.raises(FileNotFoundError):
        convert_dwg_to_dxf(tmp_path / "nonexistent.dwg")


def test_converter_reuses_cache_for_small_real_dwg(tmp_path: Path):
    cfg = StudioConfig(cache_dir=tmp_path / "cache")
    dwg = cfg.drawings_dir / "云天化-地坑顶增加除尘基础、厂房内部增加设备基础9.10(1).dwg"
    assert dwg.exists()
    res1 = convert_dwg_to_dxf(dwg, config=cfg)
    assert res1.success is True
    assert res1.cached is False
    assert Path(res1.output_dxf).exists()

    res2 = convert_dwg_to_dxf(dwg, config=cfg)
    assert res2.success is True
    assert res2.cached is True
    assert res2.output_dxf == res1.output_dxf
