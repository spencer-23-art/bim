# 化工设备标准原型与 91 套 Revit 族库索引（12 大类）

本套件内置仓库目录 `rfa-library/` 下的 **91 套已通过 Revit 2027 实测验证的工业机械设备 `.rfa` 族**，以及对应参数化 CadQuery 生成器（位于 `engine/src/bim_ai_studio/cadquery_models/`）。新项目立项后先逐台查此表，能复用直接参数实例化，有差异时微调对应 builder 参数即可。

| 分类目录（`rfa-library/`） | 数量 | 覆盖典型设备与 Master Key | 对应 CadQuery 模块 |
| :--- | :---: | :--- | :--- |
| `01_风机设备` | 5 | `C10101` 离心风机(含GY10117变径), `fan_c10102/04/05`, `fan_axial_bt35` (BT35轴流风机) | `centrifugal_fan.py`, `pipe_connectors.py`, `vessels_and_reactors.py` |
| `02_除尘设备` | 3 | `dust_d10101` (KHHM72-10), `dust_d10102` (KHHM72-6), `dust_d10103` (KHHM84-12+19m螺旋) | `hoppers_and_dust.py`, `pipe_connectors.py` |
| `03_容器反应洗涤` | 12 | `scrubber_t10101a/b` (FRP洗涤塔+双环平台/排气筒), `reactor_r10101..03`, `vessel_v10113_header`, `vessel_v10114`, `vessel_v10117_18`, `vessel_v10119`, `vessel_roof_water_tank`, `dosing_w10118`, `dosing_m10121` | `vessels_and_reactors.py` |
| `04_滚筒筛分冷却` | 8 | `drum_m10116_cooler` (Ø2.4x28m冷却机), `drum_m10120_coater` (Ø2.2x10.5+1.5m包膜机), `trommel_m10117_7450`, `trommel_m10118_9450`, `screen_vib_lgps` (高频振网筛), `screen_gyratory_m10119`, `cooler_bulk_e10101`, `cooler_evap_t10102` | `rotary_and_process.py` |
| `05_破碎除铁乳化` | 4 | `crusher_twin_roll` (齿辊破碎机), `crusher_vertical_cage` (立式笼破), `separator_inline_700` (除铁器), `emulsifier_skid_22kw` (乳化机撬块) | `rotary_and_process.py` |
| `06_斗式提升机` | 8 | `elev_pit_ne30`, `elev_l10115_127m`, `elev_l10116_122m`, `elev_l10117_118m` (TGD高塔百米斗提), `elev_l10121_26m`, `elev_l10122_32m`, `elev_l10123_28m`, `elev_l10127_14m` | `handling_and_special.py` |
| `07_刮板皮带螺旋输送机` | 15 | `conv_l10109..11` (36m/38m/23m混合刮板), `conv_l10118/19_9m` (塔上刮板), `conv_l10120_28m` (斜出料皮带), `conv_l10125_20m5`, `conv_l10126_14m5`, `conv_l10128_19m`, `conv_l10129a_4m/b_6m`, `feeder_quick_500`, `screw_wls400_5m_w/e`, `screw_l10124_133` | `handling_and_special.py` |
| `08_计量秤与失重秤` | 8 | `weigh_belt_4400_r`, `weigh_belt_3790_l`, `weigh_belt_2900_l/r` (双带计量秤), `liw_w10113_trace`, `liw_w10116_powder`, `weigh_w10114_return`, `weigh_w10115_product` | `handling_and_special.py` |
| `09_料仓与料斗` | 8 | `hopper_pit_2900a/b`, `2800b`, `2700b`, `2600b`, `2400b` (坑顶下料斗+钢格栅), `hopper_v10115_finished` (成品仓), `hopper_v10116_return` (返料仓) | `hoppers_and_dust.py` |
| `10_泵起重包装及专用设备` | 10 | `pump_p10101_02`, `pump_p10103`, `hoist_2t_monorail/trolley`, `winch_a10106`, `granulator_a10109` (造粒机), `scraper_a10110` (双层刮料机), `passenger_elev_a10111`, `packaging_cjd50`, `bridge_crane_30t_28m` | `handling_and_special.py`, `rotary_and_process.py`, `bridge_crane.py` |
| `11_工艺特殊管件与管托` | 2 | `pipe_shoe_j3_800_440` (`TG-10114` 管托), `pipe_shoe_j3_800_340` (`TG-10114a` 管托) | `pipe_connectors.py` |
| `12_厂房配套构件与标识` | 8 | `plant_gutter_north_h/l`, `plant_gutter_south`, `plant_downspout_dn150_high/low`, `plant_ladder_wt2a_480`, `plant_ladder_wt3c_144`, `tower_logo_yth` | `plant_drainage.py`, `handling_and_special.py`, `tower_signage.py` |

> **跨项目零 CadQuery 复用铁律（91 族库直用 + 新建/改尺寸 100% 走 `text-to-cad`）**：表里文件名开头的 `C10101` / `M10116` / `L10115` 仅是原型来源编号，**新项目位号全变不受影响**。统一运行 `scripts/match_equipment_library.py` 按中文设备名称与同义词自动匹配：尺寸一致直接加载 `rfa-library/` 对应 `.rfa`；凡需改尺寸（如滚筒长度、斗提高度不同）或新非标/缺族设备，**100% 用 `text-to-cad`（`build123d` + `run_b123d.py` + `export_b123d_to_master.py`）重绘真 BRep 并入库新 `.rfa`**（上表右列模块仅作历史尺寸与避坑参数参考蓝本，不再运行 CadQuery）。
