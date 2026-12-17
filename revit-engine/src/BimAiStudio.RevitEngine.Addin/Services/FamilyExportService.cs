using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Electrical;
using Autodesk.Revit.DB.Mechanical;
using Autodesk.Revit.DB.Plumbing;
using Autodesk.Revit.UI;
using BimAiStudio.RevitEngine.Addin.Core;
using BimAiStudio.RevitEngine.Addin.Utils;
using BimAiStudio.RevitEngine.Core.Models;
using BimAiStudio.RevitEngine.Core.Utils;

namespace BimAiStudio.RevitEngine.Addin.Services;

public static class FamilyExportService
{
    private static readonly string[] DefaultSeedCandidates =
    {
        @"C:\ProgramData\Autodesk\RVT 2027\Libraries\English\US\Mechanical\Architectural\Water-Side Components\Boilers\M_Boiler.rfa",
        @"C:\ProgramData\Autodesk\RVT 2027\Libraries\English\US\Mechanical\Architectural\Air-Side Components\Furnaces\M_Furnace.rfa",
    };

    private static string ResolveSeedRfaPath(string? requestedSeedPath)
    {
        if (!string.IsNullOrWhiteSpace(requestedSeedPath) && File.Exists(requestedSeedPath))
        {
            return requestedSeedPath;
        }

        foreach (var candidate in DefaultSeedCandidates)
        {
            if (File.Exists(candidate))
            {
                return candidate;
            }
        }

        const string mechRoot = @"C:\ProgramData\Autodesk\RVT 2027\Libraries\English\US\Mechanical\Architectural";
        if (Directory.Exists(mechRoot))
        {
            var found = Directory.EnumerateFiles(mechRoot, "M_*.rfa", SearchOption.AllDirectories).FirstOrDefault();
            if (!string.IsNullOrEmpty(found))
            {
                return found;
            }
        }

        throw new FileNotFoundException("No Revit 2027 Metric Mechanical Equipment seed .rfa file was found.");
    }

    public static ExportFamiliesResponse ExportFamilies(UIApplication uiApp, ExportFamiliesRequest req)
    {
        var seedPath = ResolveSeedRfaPath(req.SeedRfaPath);
        var results = new List<ExportFamilyResultDto>();
        int exportedCount = 0;
        int failedCount = 0;

        foreach (var item in req.Items)
        {
            var res = new ExportFamilyResultDto
            {
                MasterKey = item.MasterKey,
                OutputRfaPath = item.OutputRfaPath,
            };

            if (string.IsNullOrWhiteSpace(item.OutputRfaPath))
            {
                res.Status = "failed";
                res.Error = "output_rfa_path is empty.";
                failedCount++;
                results.Add(res);
                continue;
            }

            var outDir = Path.GetDirectoryName(item.OutputRfaPath);
            if (!string.IsNullOrEmpty(outDir))
            {
                Directory.CreateDirectory(outDir);
            }

            if (!req.Overwrite && File.Exists(item.OutputRfaPath))
            {
                res.Status = "skipped";
                res.FileSizeBytes = new FileInfo(item.OutputRfaPath).Length;
                results.Add(res);
                continue;
            }

            Document? famDoc = null;
            try
            {
                famDoc = uiApp.Application.OpenDocumentFile(seedPath);
                if (!famDoc.IsFamilyDocument)
                {
                    throw new InvalidOperationException($"Seed '{seedPath}' is not a valid Revit family document.");
                }

                int solidCount = 0;
                var swallower = new FailureSwallower();
                using (var tx = new Transaction(famDoc, $"Export RFA {item.MasterKey}"))
                {
                    tx.Start();
                    FailureSwallower.Attach(tx, swallower);

                    EnsureMechanicalEquipmentCategory(famDoc);
                    PurgeSeedGeometry(famDoc);

                    var matCache = new Dictionary<string, ElementId>(StringComparer.OrdinalIgnoreCase);
                    var syncedMatIds = new HashSet<ElementId>();
                    var xf = BuildTranslation(item.TranslateMm);

                    foreach (var part in item.BrepParts)
                    {
                        if (string.IsNullOrWhiteSpace(part.StepPath) || !File.Exists(part.StepPath))
                        {
                            continue;
                        }

                        var matKey = MaterialHelper.SanitizeTag(string.IsNullOrWhiteSpace(part.Material) ? "EQUIP_SS304" : part.Material);
                        if (!matCache.TryGetValue(matKey, out var matId))
                        {
                            matId = MaterialHelper.EnsureMaterial(famDoc, matKey);
                            matCache[matKey] = matId;
                        }
                        var targetMat = matId != ElementId.InvalidElementId ? famDoc.GetElement(matId) as Material : null;

                        using var importer = new ShapeImporter();
#if NET10_0_OR_GREATER
                        importer.InputFormat = ShapeImporterSourceFormat.STEP;
#else
                        importer.InputFormat = ShapeImporterSourceFormat.Auto;
#endif
                        importer.SetDefaultLengthUnit(ImportUnit.Millimeter);
                        var geoms = importer.Convert(famDoc, Path.GetFullPath(part.StepPath));
                        if (geoms is null)
                        {
                            continue;
                        }

                        foreach (var g in geoms)
                        {
                            if (g is not Solid s || s.Volume <= 1e-9)
                            {
                                continue;
                            }

                            var sOut = xf.IsIdentity ? s : SolidUtils.CreateTransformed(s, xf);
                            SyncStepMaterialAppearance(famDoc, sOut, targetMat, syncedMatIds);

                            var ff = FreeFormElement.Create(famDoc, sOut);
                            var matParam = ff.get_Parameter(BuiltInParameter.MATERIAL_ID_PARAM);
                            if (matParam is not null && !matParam.IsReadOnly)
                            {
                                matParam.Set(matId);
                            }
                            solidCount++;
                        }
                    }

                    if (solidCount == 0)
                    {
                        throw new InvalidOperationException($"Master '{item.MasterKey}' produced zero valid solids.");
                    }

                    ConfigureFamilyTypeAndMetadata(famDoc, item);
                    tx.Commit();
                }

                var saveOpts = new SaveAsOptions
                {
                    OverwriteExistingFile = true,
                    Compact = true,
                };
                famDoc.SaveAs(item.OutputRfaPath, saveOpts);

                res.Status = "exported";
                res.SolidCount = solidCount;
                res.FileSizeBytes = File.Exists(item.OutputRfaPath) ? new FileInfo(item.OutputRfaPath).Length : 0;
                exportedCount++;
            }
            catch (Exception ex)
            {
                res.Status = "failed";
                res.Error = ex.Message;
                failedCount++;
            }
            finally
            {
                try
                {
                    famDoc?.Close(false);
                }
                catch
                {
                }
            }

            results.Add(res);
        }

        return new ExportFamiliesResponse
        {
            Success = failedCount == 0,
            ExportedCount = exportedCount,
            FailedCount = failedCount,
            SeedRfaPath = seedPath,
            Results = results,
        };
    }

    private static void EnsureMechanicalEquipmentCategory(Document famDoc)
    {
        var mechCat = famDoc.Settings.Categories.get_Item(BuiltInCategory.OST_MechanicalEquipment);
        if (mechCat is not null && famDoc.OwnerFamily is not null && famDoc.OwnerFamily.FamilyCategory?.Id != mechCat.Id)
        {
            famDoc.OwnerFamily.FamilyCategory = mechCat;
        }
    }

    private static void PurgeSeedGeometry(Document famDoc)
    {
        var toDelete = new FilteredElementCollector(famDoc)
            .WhereElementIsNotElementType()
            .Where(e =>
                e is GenericForm
                || e is FreeFormElement
                || e is FamilyInstance
                || e is ConnectorElement
                || e is Dimension
                || e is CurveElement
                || e is ImportInstance
                || e is DirectShape
                || e is MEPSystem)
            .Select(e => e.Id)
            .ToList();

        foreach (var id in toDelete)
        {
            try
            {
                if (famDoc.GetElement(id) is { } el && !el.Pinned)
                {
                    famDoc.Delete(id);
                }
            }
            catch
            {
                // Some seed sub-elements auto-delete with parent forms or carry locked built-in constraints.
            }
        }
    }

    private static Transform BuildTranslation(Point3DDto? translateMm)
    {
        if (translateMm is null)
        {
            return Transform.Identity;
        }
        return Transform.CreateTranslation(new XYZ(
            UnitConverter.MmToFeet(translateMm.XMm),
            UnitConverter.MmToFeet(translateMm.YMm),
            UnitConverter.MmToFeet(translateMm.ZMm)));
    }

    private static void SyncStepMaterialAppearance(
        Document doc,
        Solid solid,
        Material? targetMat,
        HashSet<ElementId> syncedMatIds)
    {
        if (targetMat is null)
        {
            return;
        }

        foreach (Face f in solid.Faces)
        {
            var fid = f.MaterialElementId;
            if (fid != ElementId.InvalidElementId && syncedMatIds.Add(fid) && doc.GetElement(fid) is Material impMat)
            {
                impMat.Color = targetMat.Color;
                impMat.UseRenderAppearanceForShading = false;
                impMat.Shininess = targetMat.Shininess;
                impMat.Smoothness = targetMat.Smoothness;
                impMat.SurfaceForegroundPatternId = targetMat.SurfaceForegroundPatternId;
                impMat.SurfaceForegroundPatternColor = targetMat.SurfaceForegroundPatternColor;
            }
        }
    }

    private static void ConfigureFamilyTypeAndMetadata(Document famDoc, ExportFamilyItemDto item)
    {
        var fm = famDoc.FamilyManager;
        var cleanTypeName = SanitizeRevitName(
            !string.IsNullOrWhiteSpace(item.TypeName) ? item.TypeName
            : !string.IsNullOrWhiteSpace(item.ModelNo) ? item.ModelNo
            : "标准型");

        if (fm.Types.Size == 0 || fm.CurrentType is null)
        {
            fm.CurrentType = fm.NewType(cleanTypeName);
        }
        else
        {
            var types = new List<FamilyType>();
            foreach (FamilyType ft in fm.Types)
            {
                types.Add(ft);
            }
            var keep = types.FirstOrDefault(t => string.Equals(t.Name, fm.CurrentType.Name, StringComparison.Ordinal)) ?? types[0];
            fm.CurrentType = keep;
            foreach (var extra in types)
            {
                if (extra.Name != keep.Name)
                {
                    try
                    {
                        fm.CurrentType = extra;
                        fm.DeleteCurrentType();
                    }
                    catch
                    {
                    }
                }
            }
            fm.CurrentType = keep;
            if (!string.Equals(keep.Name, cleanTypeName, StringComparison.Ordinal))
            {
                try
                {
                    fm.RenameCurrentType(cleanTypeName);
                }
                catch
                {
                }
            }
        }

        SetFamilyTypeParam(fm, BuiltInParameter.ALL_MODEL_MANUFACTURER, item.Manufacturer);
        SetFamilyTypeParam(fm, BuiltInParameter.ALL_MODEL_MODEL, item.ModelNo);
        SetFamilyTypeParam(fm, BuiltInParameter.ALL_MODEL_DESCRIPTION, item.Description);
        SetFamilyTypeParam(fm, BuiltInParameter.ALL_MODEL_TYPE_COMMENTS, $"{item.CategoryGroup} | master_key={item.MasterKey}");
    }

    private static void SetFamilyTypeParam(FamilyManager fm, BuiltInParameter bip, string? val)
    {
        if (string.IsNullOrWhiteSpace(val))
        {
            return;
        }
        try
        {
            var fp = fm.get_Parameter(bip);
            if (fp is not null && !fp.IsReadOnly && fp.StorageType == StorageType.String)
            {
                fm.Set(fp, val.Trim());
            }
        }
        catch
        {
        }
    }

    private static string SanitizeRevitName(string raw)
    {
        var invalid = new HashSet<char>(new[] { '\\', ':', '{', '}', '[', ']', '|', ';', '<', '>', '?', '`', '~' });
        var cleaned = new string(raw.Trim().Select(ch => invalid.Contains(ch) ? '_' : ch).ToArray());
        return string.IsNullOrWhiteSpace(cleaned) ? "标准型" : cleaned;
    }
}
