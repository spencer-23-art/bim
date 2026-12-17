import json

from bim_ai_studio.mcp_server.server import create_mcp_server


def test_mcp_server_registers_thin_control_tools(golden_frame_dxf, golden_levels_json, tmp_path):
    mcp = create_mcp_server()
    tools = mcp._tool_manager._tools
    expected = {
        "tool_convert_dwg_to_dxf",
        "tool_list_cad_sheets",
        "tool_extract_structural_model",
        "tool_validate_structural_model",
        "tool_revit_health",
        "tool_revit_apply_model",
        "tool_revit_rollback_run",
        "tool_verify_cad_bim_consistency",
        "tool_revit_save_document",
    }
    assert expected.issubset(set(tools.keys()))

    sheets_json = tools["tool_list_cad_sheets"].fn(str(golden_frame_dxf))
    sheets = json.loads(sheets_json)
    assert len(sheets) == 1

    model_out = tmp_path / "mcp_model.json"
    ext_res = json.loads(
        tools["tool_extract_structural_model"].fn(
            str(golden_frame_dxf),
            str(golden_levels_json),
            str(model_out),
            project_id="mcp_demo",
        )
    )
    assert ext_res["columns"] == 12
    assert ext_res["unconfirmed_items"] == 1
