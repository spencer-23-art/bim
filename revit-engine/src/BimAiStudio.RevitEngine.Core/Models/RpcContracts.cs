using System.Text.Json.Serialization;

namespace BimAiStudio.RevitEngine.Core.Models;

public sealed class Point2DDto
{
    [JsonPropertyName("x_mm")]
    public double XMm { get; set; }

    [JsonPropertyName("y_mm")]
    public double YMm { get; set; }
}

public sealed class Point3DDto
{
    [JsonPropertyName("x_mm")]
    public double XMm { get; set; }

    [JsonPropertyName("y_mm")]
    public double YMm { get; set; }

    [JsonPropertyName("z_mm")]
    public double ZMm { get; set; }
}

public sealed class SectionDto
{
    [JsonPropertyName("shape")]
    public string Shape { get; set; } = "rectangular";

    [JsonPropertyName("width_mm")]
    public double? WidthMm { get; set; }

    [JsonPropertyName("depth_mm")]
    public double? DepthMm { get; set; }

    [JsonPropertyName("diameter_mm")]
    public double? DiameterMm { get; set; }

    [JsonPropertyName("web_thickness_mm")]
    public double? WebThicknessMm { get; set; }

    [JsonPropertyName("flange_thickness_mm")]
    public double? FlangeThicknessMm { get; set; }
}

public sealed class LevelDto
{
    [JsonPropertyName("business_id")]
    public string BusinessId { get; set; } = string.Empty;

    [JsonPropertyName("name")]
    public string Name { get; set; } = string.Empty;

    [JsonPropertyName("elevation_mm")]
    public double ElevationMm { get; set; }

    [JsonPropertyName("payload_hash")]
    public string PayloadHash { get; set; } = string.Empty;
}

public sealed class GridDto
{
    [JsonPropertyName("business_id")]
    public string BusinessId { get; set; } = string.Empty;

    [JsonPropertyName("name")]
    public string Name { get; set; } = string.Empty;

    [JsonPropertyName("start_mm")]
    public Point2DDto StartMm { get; set; } = new();

    [JsonPropertyName("end_mm")]
    public Point2DDto EndMm { get; set; } = new();

    [JsonPropertyName("payload_hash")]
    public string PayloadHash { get; set; } = string.Empty;
}

public sealed class ColumnDto
{
    [JsonPropertyName("business_id")]
    public string BusinessId { get; set; } = string.Empty;

    [JsonPropertyName("code")]
    public string Code { get; set; } = string.Empty;

    [JsonPropertyName("center_mm")]
    public Point2DDto CenterMm { get; set; } = new();

    [JsonPropertyName("section")]
    public SectionDto Section { get; set; } = new();

    [JsonPropertyName("rotation_deg")]
    public double RotationDeg { get; set; }

    [JsonPropertyName("base_level")]
    public string BaseLevel { get; set; } = string.Empty;

    [JsonPropertyName("top_level")]
    public string TopLevel { get; set; } = string.Empty;

    [JsonPropertyName("base_offset_mm")]
    public double BaseOffsetMm { get; set; }

    [JsonPropertyName("top_offset_mm")]
    public double TopOffsetMm { get; set; }

    [JsonPropertyName("material")]
    public string Material { get; set; } = "C30";

    [JsonPropertyName("payload_hash")]
    public string PayloadHash { get; set; } = string.Empty;
}

public sealed class BeamDto
{
    [JsonPropertyName("business_id")]
    public string BusinessId { get; set; } = string.Empty;

    [JsonPropertyName("code")]
    public string Code { get; set; } = string.Empty;

    [JsonPropertyName("start_mm")]
    public Point2DDto StartMm { get; set; } = new();

    [JsonPropertyName("end_mm")]
    public Point2DDto EndMm { get; set; } = new();

    [JsonPropertyName("section")]
    public SectionDto Section { get; set; } = new();

    [JsonPropertyName("reference_level")]
    public string ReferenceLevel { get; set; } = string.Empty;

    [JsonPropertyName("z_offset_mm")]
    public double ZOffsetMm { get; set; }

    [JsonPropertyName("end_z_offset_mm")]
    public double? EndZOffsetMm { get; set; }

    [JsonPropertyName("material")]
    public string Material { get; set; } = "C30";

    [JsonPropertyName("payload_hash")]
    public string PayloadHash { get; set; } = string.Empty;
}

public sealed class WallOpeningDto
{
    [JsonPropertyName("code")]
    public string Code { get; set; } = string.Empty;

    [JsonPropertyName("offset_from_start_mm")]
    public double OffsetFromStartMm { get; set; }

    [JsonPropertyName("width_mm")]
    public double WidthMm { get; set; }

    [JsonPropertyName("sill_height_mm")]
    public double SillHeightMm { get; set; }

    [JsonPropertyName("height_mm")]
    public double HeightMm { get; set; }
}

public sealed class WallDto
{
    [JsonPropertyName("business_id")]
    public string BusinessId { get; set; } = string.Empty;

    [JsonPropertyName("code")]
    public string Code { get; set; } = string.Empty;

    [JsonPropertyName("start_mm")]
    public Point2DDto StartMm { get; set; } = new();

    [JsonPropertyName("end_mm")]
    public Point2DDto EndMm { get; set; } = new();

    [JsonPropertyName("arc_mid_mm")]
    public Point2DDto? ArcMidMm { get; set; }

    [JsonPropertyName("thickness_mm")]
    public double ThicknessMm { get; set; }

    [JsonPropertyName("base_level")]
    public string BaseLevel { get; set; } = string.Empty;

    [JsonPropertyName("top_level")]
    public string TopLevel { get; set; } = string.Empty;

    [JsonPropertyName("base_offset_mm")]
    public double BaseOffsetMm { get; set; }

    [JsonPropertyName("top_offset_mm")]
    public double TopOffsetMm { get; set; }

    [JsonPropertyName("end_top_offset_mm")]
    public double? EndTopOffsetMm { get; set; }

    [JsonPropertyName("openings")]
    public List<WallOpeningDto>? Openings { get; set; }

    [JsonPropertyName("structural")]
    public bool Structural { get; set; } = true;

    [JsonPropertyName("material")]
    public string Material { get; set; } = "C30";

    [JsonPropertyName("payload_hash")]
    public string PayloadHash { get; set; } = string.Empty;
}

public sealed class SlabDto
{
    [JsonPropertyName("business_id")]
    public string BusinessId { get; set; } = string.Empty;

    [JsonPropertyName("code")]
    public string Code { get; set; } = string.Empty;

    [JsonPropertyName("boundary_mm")]
    public List<Point2DDto> BoundaryMm { get; set; } = new();

    [JsonPropertyName("opening_loops_mm")]
    public List<List<Point2DDto>>? OpeningLoopsMm { get; set; }

    [JsonPropertyName("thickness_mm")]
    public double ThicknessMm { get; set; }

    [JsonPropertyName("reference_level")]
    public string ReferenceLevel { get; set; } = string.Empty;

    [JsonPropertyName("z_offset_mm")]
    public double ZOffsetMm { get; set; }

    [JsonPropertyName("end_z_offset_mm")]
    public double? EndZOffsetMm { get; set; }

    [JsonPropertyName("slope_start_mm")]
    public Point2DDto? SlopeStartMm { get; set; }

    [JsonPropertyName("slope_end_mm")]
    public Point2DDto? SlopeEndMm { get; set; }

    [JsonPropertyName("slope_ratio")]
    public double? SlopeRatio { get; set; }

    [JsonPropertyName("conical_slope_drop_mm")]
    public double? ConicalSlopeDropMm { get; set; }

    [JsonPropertyName("material")]
    public string Material { get; set; } = "C30";

    [JsonPropertyName("payload_hash")]
    public string PayloadHash { get; set; } = string.Empty;
}

public sealed class FoundationDto
{
    [JsonPropertyName("business_id")]
    public string BusinessId { get; set; } = string.Empty;

    [JsonPropertyName("code")]
    public string Code { get; set; } = string.Empty;

    [JsonPropertyName("center_mm")]
    public Point2DDto CenterMm { get; set; } = new();

    [JsonPropertyName("width_mm")]
    public double WidthMm { get; set; }

    [JsonPropertyName("length_mm")]
    public double LengthMm { get; set; }

    [JsonPropertyName("thickness_mm")]
    public double ThicknessMm { get; set; }

    [JsonPropertyName("level_name")]
    public string LevelName { get; set; } = string.Empty;

    [JsonPropertyName("elevation_offset_mm")]
    public double ElevationOffsetMm { get; set; }

    [JsonPropertyName("rotation_deg")]
    public double RotationDeg { get; set; }

    [JsonPropertyName("material")]
    public string Material { get; set; } = "C30";

    [JsonPropertyName("payload_hash")]
    public string PayloadHash { get; set; } = string.Empty;
}

public sealed class StairFlightDto
{
    [JsonPropertyName("business_id")]
    public string BusinessId { get; set; } = string.Empty;

    [JsonPropertyName("code")]
    public string Code { get; set; } = string.Empty;

    [JsonPropertyName("start_mm")]
    public Point2DDto StartMm { get; set; } = new();

    [JsonPropertyName("end_mm")]
    public Point2DDto EndMm { get; set; } = new();

    [JsonPropertyName("width_mm")]
    public double WidthMm { get; set; } = 1100.0;

    [JsonPropertyName("base_level")]
    public string BaseLevel { get; set; } = string.Empty;

    [JsonPropertyName("base_offset_mm")]
    public double BaseOffsetMm { get; set; }

    [JsonPropertyName("rise_mm")]
    public double RiseMm { get; set; }

    [JsonPropertyName("step_count")]
    public int StepCount { get; set; } = 10;

    [JsonPropertyName("waist_thickness_mm")]
    public double WaistThicknessMm { get; set; } = 150.0;

    [JsonPropertyName("material")]
    public string Material { get; set; } = "STAIR_C30";

    [JsonPropertyName("payload_hash")]
    public string PayloadHash { get; set; } = string.Empty;
}

public sealed class RailingDto
{
    [JsonPropertyName("business_id")]
    public string BusinessId { get; set; } = string.Empty;

    [JsonPropertyName("code")]
    public string Code { get; set; } = string.Empty;

    [JsonPropertyName("points_3d_mm")]
    public List<Point3DDto> Points3dMm { get; set; } = new();

    [JsonPropertyName("height_mm")]
    public double HeightMm { get; set; } = 1100.0;

    [JsonPropertyName("material")]
    public string Material { get; set; } = "RAILING_STEEL";

    [JsonPropertyName("payload_hash")]
    public string PayloadHash { get; set; } = string.Empty;
}

public sealed class EquipmentPrimitiveDto
{
    [JsonPropertyName("shape")]
    public string Shape { get; set; } = "box";

    [JsonPropertyName("part_role")]
    public string PartRole { get; set; } = "body";

    [JsonPropertyName("material")]
    public string Material { get; set; } = string.Empty;

    [JsonPropertyName("center_mm")]
    public Point3DDto? CenterMm { get; set; }

    [JsonPropertyName("size_x_mm")]
    public double? SizeXMm { get; set; }

    [JsonPropertyName("size_y_mm")]
    public double? SizeYMm { get; set; }

    [JsonPropertyName("size_z_mm")]
    public double? SizeZMm { get; set; }

    [JsonPropertyName("top_size_x_mm")]
    public double? TopSizeXMm { get; set; }

    [JsonPropertyName("top_size_y_mm")]
    public double? TopSizeYMm { get; set; }

    [JsonPropertyName("yaw_deg")]
    public double YawDeg { get; set; }

    [JsonPropertyName("pitch_deg")]
    public double PitchDeg { get; set; }

    [JsonPropertyName("start_mm")]
    public Point3DDto? StartMm { get; set; }

    [JsonPropertyName("end_mm")]
    public Point3DDto? EndMm { get; set; }

    [JsonPropertyName("radius_mm")]
    public double? RadiusMm { get; set; }

    [JsonPropertyName("radius_end_mm")]
    public double? RadiusEndMm { get; set; }

    [JsonPropertyName("height_mm")]
    public double? HeightMm { get; set; }

    [JsonPropertyName("axis_z")]
    public double AxisZ { get; set; } = 1.0;

    [JsonPropertyName("base_points_mm")]
    public List<Point2DDto>? BasePointsMm { get; set; }

    [JsonPropertyName("z_bottom_mm")]
    public double? ZBottomMm { get; set; }

    [JsonPropertyName("z_top_mm")]
    public double? ZTopMm { get; set; }

    [JsonPropertyName("path_points_mm")]
    public List<Point3DDto>? PathPointsMm { get; set; }

    [JsonPropertyName("bend_radius_mm")]
    public double? BendRadiusMm { get; set; }
}

public sealed class EquipmentBrepPartDto
{
    [JsonPropertyName("step_path")]
    public string StepPath { get; set; } = string.Empty;

    [JsonPropertyName("material")]
    public string Material { get; set; } = string.Empty;

    [JsonPropertyName("part_role")]
    public string PartRole { get; set; } = "body";

    [JsonPropertyName("origin_mm")]
    public Point3DDto? OriginMm { get; set; }

    [JsonPropertyName("yaw_deg")]
    public double YawDeg { get; set; }

    [JsonPropertyName("mirror_x")]
    public bool MirrorX { get; set; }
}

public sealed class EquipmentNozzleDto
{
    [JsonPropertyName("tag")]
    public string Tag { get; set; } = string.Empty;

    [JsonPropertyName("dn_mm")]
    public double DnMm { get; set; }

    [JsonPropertyName("position_mm")]
    public Point3DDto PositionMm { get; set; } = new();

    [JsonPropertyName("direction")]
    public List<double> Direction { get; set; } = new() { 1.0, 0.0, 0.0 };

    [JsonPropertyName("length_mm")]
    public double LengthMm { get; set; } = 180.0;

    [JsonPropertyName("connected_pipe")]
    public string ConnectedPipe { get; set; } = string.Empty;
}

public sealed class EquipmentDto
{
    [JsonPropertyName("business_id")]
    public string BusinessId { get; set; } = string.Empty;

    [JsonPropertyName("code")]
    public string Code { get; set; } = string.Empty;

    [JsonPropertyName("name")]
    public string Name { get; set; } = string.Empty;

    [JsonPropertyName("equipment_type")]
    public string EquipmentType { get; set; } = string.Empty;

    [JsonPropertyName("zone")]
    public string Zone { get; set; } = string.Empty;

    [JsonPropertyName("spec")]
    public string Spec { get; set; } = string.Empty;

    [JsonPropertyName("material")]
    public string Material { get; set; } = "EQUIP_SS304";

    [JsonPropertyName("anchor_mm")]
    public Point3DDto AnchorMm { get; set; } = new();

    [JsonPropertyName("primitives")]
    public List<EquipmentPrimitiveDto> Primitives { get; set; } = new();

    [JsonPropertyName("nozzles")]
    public List<EquipmentNozzleDto> Nozzles { get; set; } = new();

    [JsonPropertyName("brep_parts")]
    public List<EquipmentBrepPartDto>? BrepParts { get; set; }

    [JsonPropertyName("keep_nozzles")]
    public bool KeepNozzles { get; set; }

    [JsonPropertyName("payload_hash")]
    public string PayloadHash { get; set; } = string.Empty;
}

public sealed class ApplyBatchRequest
{
    [JsonPropertyName("project_id")]
    public string ProjectId { get; set; } = string.Empty;

    [JsonPropertyName("run_id")]
    public string RunId { get; set; } = string.Empty;

    [JsonPropertyName("atomic")]
    public bool Atomic { get; set; } = false;

    [JsonPropertyName("levels")]
    public List<LevelDto> Levels { get; set; } = new();

    [JsonPropertyName("grids")]
    public List<GridDto> Grids { get; set; } = new();

    [JsonPropertyName("columns")]
    public List<ColumnDto> Columns { get; set; } = new();

    [JsonPropertyName("beams")]
    public List<BeamDto> Beams { get; set; } = new();

    [JsonPropertyName("walls")]
    public List<WallDto> Walls { get; set; } = new();

    [JsonPropertyName("slabs")]
    public List<SlabDto> Slabs { get; set; } = new();

    [JsonPropertyName("foundations")]
    public List<FoundationDto> Foundations { get; set; } = new();

    [JsonPropertyName("stairs")]
    public List<StairFlightDto> Stairs { get; set; } = new();

    [JsonPropertyName("railings")]
    public List<RailingDto> Railings { get; set; } = new();

    [JsonPropertyName("equipments")]
    public List<EquipmentDto> Equipments { get; set; } = new();
}

public sealed class ElementApplyResult
{
    [JsonPropertyName("business_id")]
    public string BusinessId { get; set; } = string.Empty;

    [JsonPropertyName("element_kind")]
    public string ElementKind { get; set; } = string.Empty;

    [JsonPropertyName("status")]
    public string Status { get; set; } = string.Empty; // created | updated | skipped | failed

    [JsonPropertyName("revit_element_id")]
    public string? RevitElementId { get; set; }

    [JsonPropertyName("revit_unique_id")]
    public string? RevitUniqueId { get; set; }

    [JsonPropertyName("payload_hash")]
    public string PayloadHash { get; set; } = string.Empty;

    [JsonPropertyName("message")]
    public string Message { get; set; } = string.Empty;
}

public sealed class ApplyBatchResponse
{
    [JsonPropertyName("success")]
    public bool Success { get; set; }

    [JsonPropertyName("run_id")]
    public string RunId { get; set; } = string.Empty;

    [JsonPropertyName("results")]
    public List<ElementApplyResult> Results { get; set; } = new();

    [JsonPropertyName("warnings")]
    public List<string> Warnings { get; set; } = new();

    [JsonPropertyName("error")]
    public string? Error { get; set; }
}

public sealed class DeleteElementsRequest
{
    [JsonPropertyName("business_ids")]
    public List<string> BusinessIds { get; set; } = new();
}

public sealed class RollbackRunRequest
{
    [JsonPropertyName("run_id")]
    public string RunId { get; set; } = string.Empty;
}

public sealed class SaveDocumentRequest
{
    [JsonPropertyName("file_path")]
    public string FilePath { get; set; } = string.Empty;

    [JsonPropertyName("overwrite")]
    public bool Overwrite { get; set; } = true;
}

public sealed class NewDocumentRequest
{
    [JsonPropertyName("template_path")]
    public string? TemplatePath { get; set; }

    [JsonPropertyName("output_rvt_path")]
    public string OutputRvtPath { get; set; } = string.Empty;

    [JsonPropertyName("overwrite")]
    public bool Overwrite { get; set; } = true;
}

public sealed class ExportIfcRequest
{
    [JsonPropertyName("output_ifc_path")]
    public string OutputIfcPath { get; set; } = string.Empty;

    [JsonPropertyName("ifc_version")]
    public string IfcVersion { get; set; } = "IFC4";

    [JsonPropertyName("overwrite")]
    public bool Overwrite { get; set; } = true;
}

public sealed class ExportFamilyItemDto
{
    [JsonPropertyName("master_key")]
    public string MasterKey { get; set; } = string.Empty;

    [JsonPropertyName("family_name")]
    public string FamilyName { get; set; } = string.Empty;

    [JsonPropertyName("type_name")]
    public string TypeName { get; set; } = "标准型";

    [JsonPropertyName("output_rfa_path")]
    public string OutputRfaPath { get; set; } = string.Empty;

    [JsonPropertyName("category_group")]
    public string CategoryGroup { get; set; } = string.Empty;

    [JsonPropertyName("model_no")]
    public string ModelNo { get; set; } = string.Empty;

    [JsonPropertyName("description")]
    public string Description { get; set; } = string.Empty;

    [JsonPropertyName("manufacturer")]
    public string Manufacturer { get; set; } = "云天化BIM CadQuery化工设备库";

    [JsonPropertyName("translate_mm")]
    public Point3DDto? TranslateMm { get; set; }

    [JsonPropertyName("brep_parts")]
    public List<EquipmentBrepPartDto> BrepParts { get; set; } = new();
}

public sealed class ExportFamiliesRequest
{
    [JsonPropertyName("seed_rfa_path")]
    public string? SeedRfaPath { get; set; }

    [JsonPropertyName("overwrite")]
    public bool Overwrite { get; set; } = true;

    [JsonPropertyName("items")]
    public List<ExportFamilyItemDto> Items { get; set; } = new();
}

public sealed class ExportFamilyResultDto
{
    [JsonPropertyName("master_key")]
    public string MasterKey { get; set; } = string.Empty;

    [JsonPropertyName("output_rfa_path")]
    public string OutputRfaPath { get; set; } = string.Empty;

    [JsonPropertyName("status")]
    public string Status { get; set; } = string.Empty;

    [JsonPropertyName("solid_count")]
    public int SolidCount { get; set; }

    [JsonPropertyName("file_size_bytes")]
    public long FileSizeBytes { get; set; }

    [JsonPropertyName("error")]
    public string? Error { get; set; }
}

public sealed class ExportFamiliesResponse
{
    [JsonPropertyName("success")]
    public bool Success { get; set; }

    [JsonPropertyName("exported_count")]
    public int ExportedCount { get; set; }

    [JsonPropertyName("failed_count")]
    public int FailedCount { get; set; }

    [JsonPropertyName("seed_rfa_path")]
    public string SeedRfaPath { get; set; } = string.Empty;

    [JsonPropertyName("results")]
    public List<ExportFamilyResultDto> Results { get; set; } = new();
}

public sealed class InspectedElementDto
{
    [JsonPropertyName("business_id")]
    public string BusinessId { get; set; } = string.Empty;

    [JsonPropertyName("element_kind")]
    public string ElementKind { get; set; } = string.Empty;

    [JsonPropertyName("code")]
    public string Code { get; set; } = string.Empty;

    [JsonPropertyName("revit_element_id")]
    public string RevitElementId { get; set; } = string.Empty;

    [JsonPropertyName("revit_unique_id")]
    public string RevitUniqueId { get; set; } = string.Empty;

    [JsonPropertyName("elevation_mm")]
    public double? ElevationMm { get; set; }

    [JsonPropertyName("start_mm")]
    public Point2DDto? StartMm { get; set; }

    [JsonPropertyName("end_mm")]
    public Point2DDto? EndMm { get; set; }

    [JsonPropertyName("center_mm")]
    public Point2DDto? CenterMm { get; set; }

    [JsonPropertyName("width_mm")]
    public double? WidthMm { get; set; }

    [JsonPropertyName("depth_mm")]
    public double? DepthMm { get; set; }

    [JsonPropertyName("thickness_mm")]
    public double? ThicknessMm { get; set; }

    [JsonPropertyName("length_mm")]
    public double? LengthMm { get; set; }

    [JsonPropertyName("family_name")]
    public string? FamilyName { get; set; }

    [JsonPropertyName("type_name")]
    public string? TypeName { get; set; }
}

public sealed class InspectModelResponse
{
    [JsonPropertyName("document_title")]
    public string DocumentTitle { get; set; } = string.Empty;

    [JsonPropertyName("document_path")]
    public string DocumentPath { get; set; } = string.Empty;

    [JsonPropertyName("elements")]
    public List<InspectedElementDto> Elements { get; set; } = new();
}

public sealed class OpenDocumentRequest
{
    [JsonPropertyName("file_path")]
    public string FilePath { get; set; } = string.Empty;
}

public sealed class LinkCoordinationModelRequest
{
    [JsonPropertyName("file_path")]
    public string FilePath { get; set; } = string.Empty;

    [JsonPropertyName("hide_categories")]
    public List<string> HideCategories { get; set; } = new();

    [JsonPropertyName("hide_category_prefixes")]
    public List<string> HideCategoryPrefixes { get; set; } = new();

    [JsonPropertyName("offset_mm")]
    public List<double>? OffsetMm { get; set; }

    [JsonPropertyName("rotation_deg")]
    public double RotationDeg { get; set; }

    [JsonPropertyName("preserve_colors")]
    public bool PreserveColors { get; set; } = true;
}
