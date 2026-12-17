using System.Text.Json;
using BimAiStudio.RevitEngine.Core.Models;
using BimAiStudio.RevitEngine.Core.Utils;
using Xunit;

namespace BimAiStudio.RevitEngine.Core.Tests;

public class CoreLogicTests
{
    [Fact]
    public void MmToFeet_And_Back_IsExactWithinTolerance()
    {
        var feet = UnitConverter.MmToFeet(4800.0);
        var back = UnitConverter.FeetToMm(feet);
        Assert.InRange(Math.Abs(back - 4800.0), 0.0, 1e-9);
    }

    [Fact]
    public void SectionNameResolver_GeneratesExpectedTypeNames()
    {
        var rcCol = SectionNameResolver.BuildTypeName("column", new SectionDto { Shape = "rectangular", WidthMm = 500, DepthMm = 600 });
        var steelBeam = SectionNameResolver.BuildTypeName("beam", new SectionDto { Shape = "h_steel", DepthMm = 400, WidthMm = 200, WebThicknessMm = 8, FlangeThicknessMm = 12 });

        Assert.Equal("BimAI_RC_Col_500x600", rcCol);
        Assert.Equal("BimAI_Steel_Beam_H400x200x8x12", steelBeam);
    }

    [Fact]
    public void SyncPlanner_ProtectsAgainstDuplicatesAndDetectsUpdates()
    {
        var desired = new Dictionary<string, string>
        {
            ["col_1"] = "hash_a",
            ["col_2"] = "hash_b_new",
            ["col_3"] = "hash_c",
        };
        var existing = new Dictionary<string, string>
        {
            ["col_1"] = "hash_a",
            ["col_2"] = "hash_b_old",
            ["col_old"] = "hash_x",
        };

        var plan = SyncPlanner.Plan(desired, existing, deleteMissing: true);
        Assert.Equal(SyncAction.Skip, plan.Single(p => p.BusinessId == "col_1").Action);
        Assert.Equal(SyncAction.Update, plan.Single(p => p.BusinessId == "col_2").Action);
        Assert.Equal(SyncAction.Create, plan.Single(p => p.BusinessId == "col_3").Action);
        Assert.Equal(SyncAction.Delete, plan.Single(p => p.BusinessId == "col_old").Action);
    }

    [Fact]
    public void ApplyBatchRequest_RoundTripsJsonContract()
    {
        const string json = """
        {
          "project_id": "demo",
          "run_id": "run_001",
          "atomic": true,
          "levels": [{"business_id":"lvl_1","name":"±0.000","elevation_mm":0,"payload_hash":"h1"}],
          "grids": [],
          "columns": [],
          "beams": []
        }
        """;

        var req = JsonSerializer.Deserialize<ApplyBatchRequest>(json);
        Assert.NotNull(req);
        Assert.True(req!.Atomic);
        Assert.Single(req.Levels);
        Assert.Equal("±0.000", req.Levels[0].Name);
    }
}
