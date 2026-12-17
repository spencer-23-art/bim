using Autodesk.Revit.DB;
#if NET10_0_OR_GREATER
using Autodesk.Revit.DB.ExternalData;
#endif
using Autodesk.Revit.UI;
using BimAiStudio.RevitEngine.Addin.Builders;
using BimAiStudio.RevitEngine.Addin.Core;
using BimAiStudio.RevitEngine.Addin.Storage;
using BimAiStudio.RevitEngine.Addin.Utils;
using BimAiStudio.RevitEngine.Core.Models;
using BimAiStudio.RevitEngine.Core.Utils;

namespace BimAiStudio.RevitEngine.Addin.Services;

public static class ModelingCommandService
{
    public static object Health(UIApplication uiApp)
    {
        var doc = uiApp.ActiveUIDocument?.Document;
        var counts = new Dictionary<string, int>();
        if (doc is not null)
        {
            counts["levels"] = new FilteredElementCollector(doc).OfClass(typeof(Level)).GetElementCount();
            counts["grids"] = new FilteredElementCollector(doc).OfClass(typeof(Grid)).GetElementCount();
            counts["columns"] = new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_StructuralColumns).WhereElementIsNotElementType().GetElementCount();
            counts["beams"] = new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_StructuralFraming).WhereElementIsNotElementType().GetElementCount();
            counts["walls"] = new FilteredElementCollector(doc).OfClass(typeof(Wall)).GetElementCount();
            counts["slabs"] = new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Floors).WhereElementIsNotElementType().GetElementCount();
            counts["roofs"] = new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Roofs).WhereElementIsNotElementType().GetElementCount();
            counts["foundations"] = new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_StructuralFoundation).WhereElementIsNotElementType().GetElementCount();
            counts["stairs"] = new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Stairs).WhereElementIsNotElementType().GetElementCount();
            counts["railings"] = new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_StairsRailing).WhereElementIsNotElementType().GetElementCount();
            counts["connections"] = new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_StructConnections).WhereElementIsNotElementType().GetElementCount();
            counts["windows"] = new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Windows).WhereElementIsNotElementType().GetElementCount();
            counts["doors"] = new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Doors).WhereElementIsNotElementType().GetElementCount();
            counts["equipments"] = new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_MechanicalEquipment).WhereElementIsNotElementType().GetElementCount();
        }
        return new
        {
            status = "ok",
            revit_version = uiApp.Application.VersionNumber,
            build_tag = "lod500-cadquery-brep-rfa-v15",
            document_title = doc?.Title ?? "",
            document_path = doc?.PathName ?? "",
            element_counts = counts,
        };
    }

    public static ApplyBatchResponse ApplyBatch(UIApplication uiApp, ApplyBatchRequest req)
    {
        var doc = uiApp.ActiveUIDocument?.Document ?? throw new InvalidOperationException("No active Revit document.");
        var swallower = new FailureSwallower();
        var results = new List<ElementApplyResult>();

        using var tg = new TransactionGroup(doc, $"BIM AI Studio Apply {req.RunId}");
        tg.Start();

        try
        {
            using (var tx = new Transaction(doc, "BIM AI Studio Structural Batch"))
            {
                tx.Start();
                FailureSwallower.Attach(tx, swallower);

                var managed = BusinessIdStorage.IndexAllManagedElements(doc);

                results.AddRange(LevelBuilder.ApplyLevels(doc, req.Levels, req.RunId, managed, out var levelMap));
                doc.Regenerate();
                results.AddRange(GridBuilder.ApplyGrids(doc, req.Grids, req.RunId, managed));
                results.AddRange(FoundationBuilder.ApplyFoundations(doc, req.Foundations, req.RunId, levelMap, managed));
                results.AddRange(ColumnBuilder.ApplyColumns(doc, req.Columns, req.RunId, levelMap, managed));
                results.AddRange(WallBuilder.ApplyWalls(doc, req.Walls, req.RunId, levelMap, managed));
                results.AddRange(BeamBuilder.ApplyBeams(doc, req.Beams, req.RunId, levelMap, managed));
                results.AddRange(FloorBuilder.ApplySlabs(doc, req.Slabs, req.RunId, levelMap, managed));
                results.AddRange(StairBuilder.ApplyStairs(doc, req.Stairs, req.RunId, levelMap, managed));
                results.AddRange(RailingBuilder.ApplyRailings(doc, req.Railings, req.RunId, managed));
                results.AddRange(EquipmentBuilder.ApplyEquipments(doc, req.Equipments, req.RunId, managed));
                MaterialHelper.RefreshAllMaterials(doc);

                if (req.Atomic && results.Any(r => r.Status == "failed"))
                {
                    tx.RollBack();
                    tg.RollBack();
                    return new ApplyBatchResponse
                    {
                        Success = false,
                        RunId = req.RunId,
                        Results = results,
                        Warnings = swallower.CollectedWarnings,
                        Error = "Atomic batch rolled back due to element failures.",
                    };
                }

                tx.Commit();
            }

            tg.Assimilate();
            return new ApplyBatchResponse
            {
                Success = results.All(r => r.Status != "failed"),
                RunId = req.RunId,
                Results = results,
                Warnings = swallower.CollectedWarnings,
            };
        }
        catch (Exception ex)
        {
            if (tg.HasStarted())
            {
                tg.RollBack();
            }
            return new ApplyBatchResponse
            {
                Success = false,
                RunId = req.RunId,
                Results = new List<ElementApplyResult>(),
                Warnings = swallower.CollectedWarnings,
                Error = ex.Message,
            };
        }
    }

    public static object DeleteElements(UIApplication uiApp, DeleteElementsRequest req)
    {
        var doc = uiApp.ActiveUIDocument?.Document ?? throw new InvalidOperationException("No active Revit document.");
        var managed = BusinessIdStorage.IndexAllManagedElements(doc);
        var deleted = new List<string>();
        var missing = new List<string>();

        using var tx = new Transaction(doc, "BIM AI Studio Delete Elements");
        FailureSwallower.Attach(tx, new FailureSwallower());
        tx.Start();
        var targets = new List<(string Bid, ElementId Id)>();
        foreach (var bid in req.BusinessIds)
        {
            if (managed.TryGetValue(bid, out var entry))
            {
                targets.Add((bid, entry.Element.Id));
            }
            else
            {
                missing.Add(bid);
            }
        }
        foreach (var (bid, id) in targets)
        {
            try
            {
                if (doc.GetElement(id) is not null)
                {
                    doc.Delete(id);
                }
                deleted.Add(bid);
            }
            catch
            {
                missing.Add(bid);
            }
        }
        tx.Commit();

        return new { deleted_count = deleted.Count, deleted_ids = deleted, missing_ids = missing };
    }

    public static object RollbackRun(UIApplication uiApp, RollbackRunRequest req)
    {
        var doc = uiApp.ActiveUIDocument?.Document ?? throw new InvalidOperationException("No active Revit document.");
        var managed = BusinessIdStorage.IndexAllManagedElements(doc);
        var targets = managed.Where(kv => string.Equals(kv.Value.Meta.LastRunId, req.RunId, StringComparison.Ordinal)).ToList();
        var deleted = new List<string>();

        using var tx = new Transaction(doc, $"BIM AI Studio Rollback {req.RunId}");
        FailureSwallower.Attach(tx, new FailureSwallower());
        tx.Start();
        foreach (var (bid, id) in targets.Select(kv => (kv.Key, kv.Value.Element.Id)).ToList())
        {
            try
            {
                if (doc.GetElement(id) is not null)
                {
                    doc.Delete(id);
                    deleted.Add(bid);
                }
            }
            catch
            {
                // Ignore elements cascade-deleted earlier in the rollback loop
            }
        }
        tx.Commit();

        return new { run_id = req.RunId, rolled_back_count = deleted.Count, deleted_ids = deleted };
    }

    public static InspectModelResponse InspectModel(UIApplication uiApp)
    {
        var doc = uiApp.ActiveUIDocument?.Document ?? throw new InvalidOperationException("No active Revit document.");
        var resp = new InspectModelResponse
        {
            DocumentTitle = doc.Title,
            DocumentPath = doc.PathName ?? "",
        };

        var managed = BusinessIdStorage.IndexAllManagedElements(doc);
        foreach (var (bid, (elem, meta)) in managed)
        {
            var dto = new InspectedElementDto
            {
                BusinessId = bid,
                ElementKind = meta.ElementKind,
                RevitElementId = elem.Id.Value.ToString(),
                RevitUniqueId = elem.UniqueId,
            };

            switch (elem)
            {
                case Level lvl:
                    dto.Code = lvl.Name;
                    dto.ElevationMm = Math.Round(UnitConverter.FeetToMm(lvl.Elevation), 2);
                    break;
                case Grid grd:
                    dto.Code = grd.Name;
                    if (grd.Curve is Curve gc)
                    {
                        var p0 = gc.GetEndPoint(0);
                        var p1 = gc.GetEndPoint(1);
                        dto.StartMm = new Point2DDto { XMm = Math.Round(UnitConverter.FeetToMm(p0.X), 2), YMm = Math.Round(UnitConverter.FeetToMm(p0.Y), 2) };
                        dto.EndMm = new Point2DDto { XMm = Math.Round(UnitConverter.FeetToMm(p1.X), 2), YMm = Math.Round(UnitConverter.FeetToMm(p1.Y), 2) };
                    }
                    break;
                case FamilyInstance fi when meta.ElementKind == "column":
                    dto.Code = fi.get_Parameter(BuiltInParameter.ALL_MODEL_MARK)?.AsString() ?? fi.Name;
                    dto.FamilyName = fi.Symbol?.FamilyName;
                    dto.TypeName = fi.Symbol?.Name;
                    if (fi.Location is LocationPoint lp)
                    {
                        dto.CenterMm = new Point2DDto { XMm = Math.Round(UnitConverter.FeetToMm(lp.Point.X), 2), YMm = Math.Round(UnitConverter.FeetToMm(lp.Point.Y), 2) };
                    }
                    PopulateSymbolDims(fi.Symbol, dto);
                    break;
                case FamilyInstance fi when meta.ElementKind == "beam":
                    dto.Code = fi.get_Parameter(BuiltInParameter.ALL_MODEL_MARK)?.AsString() ?? fi.Name;
                    dto.FamilyName = fi.Symbol?.FamilyName;
                    dto.TypeName = fi.Symbol?.Name;
                    if (fi.Location is LocationCurve lc && lc.Curve is not null)
                    {
                        var p0 = lc.Curve.GetEndPoint(0);
                        var p1 = lc.Curve.GetEndPoint(1);
                        dto.StartMm = new Point2DDto { XMm = Math.Round(UnitConverter.FeetToMm(p0.X), 2), YMm = Math.Round(UnitConverter.FeetToMm(p0.Y), 2) };
                        dto.EndMm = new Point2DDto { XMm = Math.Round(UnitConverter.FeetToMm(p1.X), 2), YMm = Math.Round(UnitConverter.FeetToMm(p1.Y), 2) };
                    }
                    PopulateSymbolDims(fi.Symbol, dto);
                    break;
                case Wall w when meta.ElementKind == "wall":
                    dto.Code = w.get_Parameter(BuiltInParameter.ALL_MODEL_MARK)?.AsString() ?? w.Name;
                    dto.FamilyName = w.WallType?.FamilyName;
                    dto.TypeName = w.WallType?.Name;
                    dto.ThicknessMm = Math.Round(UnitConverter.FeetToMm(w.Width), 2);
                    if (w.Location is LocationCurve wlc && wlc.Curve is not null)
                    {
                        var p0 = wlc.Curve.GetEndPoint(0);
                        var p1 = wlc.Curve.GetEndPoint(1);
                        dto.StartMm = new Point2DDto { XMm = Math.Round(UnitConverter.FeetToMm(p0.X), 2), YMm = Math.Round(UnitConverter.FeetToMm(p0.Y), 2) };
                        dto.EndMm = new Point2DDto { XMm = Math.Round(UnitConverter.FeetToMm(p1.X), 2), YMm = Math.Round(UnitConverter.FeetToMm(p1.Y), 2) };
                    }
                    break;
                case Floor fl when meta.ElementKind == "slab":
                    dto.Code = fl.get_Parameter(BuiltInParameter.ALL_MODEL_MARK)?.AsString() ?? fl.Name;
                    dto.FamilyName = fl.FloorType?.FamilyName;
                    dto.TypeName = fl.FloorType?.Name;
                    var thickParam = fl.get_Parameter(BuiltInParameter.FLOOR_ATTR_THICKNESS_PARAM);
                    var thickFt = (thickParam is not null && thickParam.HasValue && thickParam.AsDouble() > 0.0)
                        ? thickParam.AsDouble()
                        : (fl.FloorType?.GetCompoundStructure()?.GetWidth() ?? 0.0);
                    dto.ThicknessMm = Math.Round(UnitConverter.FeetToMm(thickFt), 2);
                    break;
                case FamilyInstance fi when meta.ElementKind == "foundation":
                    dto.Code = fi.get_Parameter(BuiltInParameter.ALL_MODEL_MARK)?.AsString() ?? fi.Name;
                    dto.FamilyName = fi.Symbol?.FamilyName;
                    dto.TypeName = fi.Symbol?.Name;
                    if (fi.Location is LocationPoint flp)
                    {
                        dto.CenterMm = new Point2DDto { XMm = Math.Round(UnitConverter.FeetToMm(flp.Point.X), 2), YMm = Math.Round(UnitConverter.FeetToMm(flp.Point.Y), 2) };
                    }
                    PopulateFootingDims(fi.Symbol, dto);
                    break;
                case FamilyInstance fi when meta.ElementKind == "connection":
                    dto.Code = fi.get_Parameter(BuiltInParameter.ALL_MODEL_MARK)?.AsString() ?? fi.Name;
                    dto.FamilyName = fi.Symbol?.FamilyName;
                    dto.TypeName = fi.Symbol?.Name;
                    var fbb = fi.get_BoundingBox(null);
                    if (fbb is not null)
                    {
                        dto.CenterMm = new Point2DDto
                        {
                            XMm = Math.Round(UnitConverter.FeetToMm(0.5 * (fbb.Min.X + fbb.Max.X)), 1),
                            YMm = Math.Round(UnitConverter.FeetToMm(0.5 * (fbb.Min.Y + fbb.Max.Y)), 1),
                        };
                        dto.ElevationMm = Math.Round(UnitConverter.FeetToMm(fbb.Min.Z), 1);
                        dto.LengthMm = Math.Round(UnitConverter.FeetToMm(fbb.Max.Z - fbb.Min.Z), 1);
                    }
                    break;
                case FamilyInstance fi when meta.ElementKind == "door":
                    dto.Code = fi.get_Parameter(BuiltInParameter.ALL_MODEL_MARK)?.AsString() ?? fi.Name;
                    dto.FamilyName = fi.Symbol?.FamilyName;
                    dto.TypeName = fi.Symbol?.Name;
                    var dbb = fi.get_BoundingBox(null);
                    if (dbb is not null)
                    {
                        dto.CenterMm = new Point2DDto
                        {
                            XMm = Math.Round(UnitConverter.FeetToMm(0.5 * (dbb.Min.X + dbb.Max.X)), 1),
                            YMm = Math.Round(UnitConverter.FeetToMm(0.5 * (dbb.Min.Y + dbb.Max.Y)), 1),
                        };
                        dto.ElevationMm = Math.Round(UnitConverter.FeetToMm(dbb.Min.Z), 1);
                        dto.WidthMm = Math.Round(UnitConverter.FeetToMm(dbb.Max.X - dbb.Min.X), 1);
                        dto.DepthMm = Math.Round(UnitConverter.FeetToMm(dbb.Max.Y - dbb.Min.Y), 1);
                        dto.LengthMm = Math.Round(UnitConverter.FeetToMm(dbb.Max.Z - dbb.Min.Z), 1);
                    }
                    else if (fi.Location is LocationPoint dlp)
                    {
                        dto.CenterMm = new Point2DDto { XMm = Math.Round(UnitConverter.FeetToMm(dlp.Point.X), 1), YMm = Math.Round(UnitConverter.FeetToMm(dlp.Point.Y), 1) };
                        dto.ElevationMm = Math.Round(UnitConverter.FeetToMm(dlp.Point.Z), 1);
                    }
                    break;
                case DirectShape ds when meta.ElementKind is "stair" or "railing" or "slab" or "equipment" or "connection" or "window":
                    dto.Code = ds.get_Parameter(BuiltInParameter.ALL_MODEL_MARK)?.AsString() ?? ds.Name;
                    if (meta.ElementKind is "equipment" or "connection" or "window")
                    {
                        var bb = ds.get_BoundingBox(null);
                        if (bb is not null)
                        {
                            dto.CenterMm = new Point2DDto
                            {
                                XMm = Math.Round(UnitConverter.FeetToMm(0.5 * (bb.Min.X + bb.Max.X)), 1),
                                YMm = Math.Round(UnitConverter.FeetToMm(0.5 * (bb.Min.Y + bb.Max.Y)), 1),
                            };
                            dto.ElevationMm = Math.Round(UnitConverter.FeetToMm(bb.Min.Z), 1);
                            dto.WidthMm = Math.Round(UnitConverter.FeetToMm(bb.Max.X - bb.Min.X), 1);
                            dto.DepthMm = Math.Round(UnitConverter.FeetToMm(bb.Max.Y - bb.Min.Y), 1);
                            dto.LengthMm = Math.Round(UnitConverter.FeetToMm(bb.Max.Z - bb.Min.Z), 1);
                        }
                        if (meta.ElementKind != "equipment")
                        {
                            dto.FamilyName = ds.Category?.Name ?? meta.ElementKind;
                            dto.TypeName = ds.Name;
                            break;
                        }
                        var geom = ds.get_Geometry(new Options());
                        int solidCount = 0;
                        string matSummary = "unpainted";
                        if (geom is not null)
                        {
                            foreach (var obj in geom)
                            {
                                if (obj is Solid s && s.Volume > 1e-9)
                                {
                                    solidCount++;
                                    if (matSummary == "unpainted")
                                    {
                                        foreach (Face f in s.Faces)
                                        {
                                            if (f.MaterialElementId != ElementId.InvalidElementId && doc.GetElement(f.MaterialElementId) is Material fm)
                                            {
                                                matSummary = $"{fm.Name}({fm.Color.Red},{fm.Color.Green},{fm.Color.Blue})";
                                                break;
                                            }
                                        }
                                    }
                                }
                            }
                        }
                        dto.FamilyName = $"solids={solidCount}";
                        dto.TypeName = matSummary;
                    }
                    else if (meta.ElementKind == "slab")
                    {
                        dto.FamilyName = ds.Category?.Name ?? "楼板";
                        dto.TypeName = ds.Name;
                    }
                    break;
            }

            resp.Elements.Add(dto);
        }

        return resp;
    }

    public static object SaveDocument(UIApplication uiApp, SaveDocumentRequest req)
    {
        // IMPORTANT: Save / SaveAs MUST execute outside any active Transaction.
        var doc = uiApp.ActiveUIDocument?.Document ?? throw new InvalidOperationException("No active Revit document.");
        if (!string.IsNullOrWhiteSpace(req.FilePath))
        {
            var fullTarget = Path.GetFullPath(req.FilePath);
            if (!string.IsNullOrEmpty(doc.PathName) && string.Equals(Path.GetFullPath(doc.PathName), fullTarget, StringComparison.OrdinalIgnoreCase))
            {
                doc.Save();
                return new { status = "success", operation = "save_in_place", file_path = doc.PathName };
            }
            var dir = Path.GetDirectoryName(fullTarget);
            if (!string.IsNullOrEmpty(dir))
            {
                Directory.CreateDirectory(dir);
            }
            var opts = new SaveAsOptions { OverwriteExistingFile = req.Overwrite };
            var mp = ModelPathUtils.ConvertUserVisiblePathToModelPath(req.FilePath);
            doc.SaveAs(mp, opts);
            return new { status = "success", operation = "save_as", file_path = req.FilePath };
        }

        doc.Save();
        return new { status = "success", operation = "save", file_path = doc.PathName };
    }

    public static object NewDocument(UIApplication uiApp, NewDocumentRequest req)
    {
        var templatePath = string.IsNullOrWhiteSpace(req.TemplatePath)
            ? @"C:\软件\revit\Templates\Chinese\Structural Analysis-DefaultCHSCHS.rte"
            : req.TemplatePath!;

        if (!File.Exists(templatePath))
        {
            var fallback = @"C:\软件\revit\Templates\English\Structural Analysis-DefaultMetric.rte";
            if (!File.Exists(fallback))
            {
                throw new FileNotFoundException($"Revit structural template not found: {templatePath}");
            }
            templatePath = fallback;
        }

        if (string.IsNullOrWhiteSpace(req.OutputRvtPath))
        {
            throw new ArgumentException("output_rvt_path is required.");
        }

        var fullOut = Path.GetFullPath(req.OutputRvtPath);
        if (uiApp.ActiveUIDocument?.Document is Document cur
            && !string.IsNullOrEmpty(cur.PathName)
            && string.Equals(Path.GetFullPath(cur.PathName), fullOut, StringComparison.OrdinalIgnoreCase))
        {
            return new
            {
                status = "reused_active",
                template_path = templatePath,
                document_title = cur.Title,
                document_path = cur.PathName,
            };
        }
        var dir = Path.GetDirectoryName(fullOut);
        if (!string.IsNullOrEmpty(dir))
        {
            Directory.CreateDirectory(dir);
        }

        var newDoc = uiApp.Application.NewProjectDocument(templatePath);
        var saveOpts = new SaveAsOptions { OverwriteExistingFile = req.Overwrite };
        var mp = ModelPathUtils.ConvertUserVisiblePathToModelPath(fullOut);
        newDoc.SaveAs(mp, saveOpts);
        newDoc.Close(false);

        var activated = uiApp.OpenAndActivateDocument(fullOut);
        return new
        {
            status = "success",
            template_path = templatePath,
            document_title = activated.Document.Title,
            document_path = activated.Document.PathName,
        };
    }

    public static object OpenDocument(UIApplication uiApp, OpenDocumentRequest req)
    {
        if (string.IsNullOrWhiteSpace(req.FilePath))
        {
            throw new ArgumentException("file_path is required.");
        }

        var fullPath = Path.GetFullPath(req.FilePath);
        if (!File.Exists(fullPath))
        {
            throw new FileNotFoundException($"Revit document not found: {fullPath}");
        }

        if (uiApp.ActiveUIDocument?.Document is Document cur
            && !string.IsNullOrEmpty(cur.PathName)
            && string.Equals(Path.GetFullPath(cur.PathName), fullPath, StringComparison.OrdinalIgnoreCase))
        {
            return new
            {
                status = "reused_active",
                document_title = cur.Title,
                document_path = cur.PathName,
            };
        }

        var uiDoc = uiApp.OpenAndActivateDocument(fullPath);
        return new
        {
            status = "success",
            document_title = uiDoc.Document.Title,
            document_path = uiDoc.Document.PathName,
        };
    }

    public static object LinkCoordinationModel(UIApplication uiApp, LinkCoordinationModelRequest req)
    {
#if NET10_0_OR_GREATER
        var doc = uiApp.ActiveUIDocument?.Document ?? throw new InvalidOperationException("No active Revit document.");
        if (string.IsNullOrWhiteSpace(req.FilePath))
        {
            throw new ArgumentException("file_path is required.");
        }

        var fullPath = Path.GetFullPath(req.FilePath);
        if (!File.Exists(fullPath))
        {
            throw new FileNotFoundException($"Coordination model not found: {fullPath}");
        }

        ElementType? existingType = null;
        foreach (var tid in CoordinationModelLinkUtils.GetAllCoordinationModelTypeIds(doc))
        {
            if (doc.GetElement(tid) is ElementType et)
            {
                var data = CoordinationModelLinkUtils.GetCoordinationModelTypeData(doc, et);
                var src = data?.SourcePath ?? "";
                if (!string.IsNullOrWhiteSpace(src) &&
                    string.Equals(Path.GetFullPath(src), fullPath, StringComparison.OrdinalIgnoreCase))
                {
                    existingType = et;
                    break;
                }
            }
        }

        Element? instElem = null;
        ElementType? typeElem = null;
        string operation;
        var warnings = new List<string>();
        var categories = new List<string>();
        var toHide = new List<string>();
        var view3dNames = new List<string>();

        using (var tx = new Transaction(doc, "BIM AI Studio Link Coordination Model"))
        {
            FailureSwallower.Attach(tx, new FailureSwallower());
            tx.Start();
            if (existingType is not null)
            {
                CoordinationModelLinkUtils.ReloadLocalCoordinationModelFrom(doc, existingType, fullPath);
                typeElem = existingType;
                operation = "reloaded";
                instElem = CoordinationModelLinkUtils.GetAllCoordinationModelInstanceIds(doc)
                    .Select(id => doc.GetElement(id))
                    .FirstOrDefault(e => e is not null && e.GetTypeId() == existingType.Id);
            }
            else
            {
                var opts = new CoordinationModelLinkOptions
                {
                    Positioning = CoordinationModelPositioning.OriginToInternalOrigin,
                };
                var linked = CoordinationModelLinkUtils.LinkCoordinationModelFromLocalPath(doc, fullPath, opts);
                operation = "linked";
                if (CoordinationModelLinkUtils.IsCoordinationModelInstance(doc, linked))
                {
                    instElem = linked;
                    typeElem = doc.GetElement(linked.GetTypeId()) as ElementType;
                }
                else if (linked is ElementType et && CoordinationModelLinkUtils.IsCoordinationModelType(doc, et))
                {
                    typeElem = et;
                    instElem = CoordinationModelLinkUtils.GetAllCoordinationModelInstanceIds(doc)
                        .Select(id => doc.GetElement(id))
                        .FirstOrDefault(e => e is not null && e.GetTypeId() == et.Id);
                }
            }

            if (typeElem is null)
            {
                throw new InvalidOperationException($"Failed to resolve CoordinationModel ElementType for '{fullPath}'.");
            }

            if (instElem is not null)
            {
                var hasOffset = req.OffsetMm is not null && req.OffsetMm.Count == 3 &&
                                req.OffsetMm.Any(v => Math.Abs(v) > 0.01);
                var hasRot = Math.Abs(req.RotationDeg) > 0.001;
                if (hasOffset || hasRot)
                {
                    var wasPinned = instElem.Pinned;
                    if (wasPinned) instElem.Pinned = false;
                    if (hasOffset)
                    {
                        var delta = new XYZ(
                            UnitConverter.MmToFeet(req.OffsetMm![0]),
                            UnitConverter.MmToFeet(req.OffsetMm[1]),
                            UnitConverter.MmToFeet(req.OffsetMm[2]));
                        ElementTransformUtils.MoveElement(doc, instElem.Id, delta);
                    }
                    if (hasRot)
                    {
                        var axis = Line.CreateBound(XYZ.Zero, XYZ.BasisZ);
                        ElementTransformUtils.RotateElement(doc, instElem.Id, axis, UnitConverter.DegToRad(req.RotationDeg));
                    }
                    if (wasPinned) instElem.Pinned = true;
                }
            }

            var linkData = CoordinationModelLinkUtils.GetCoordinationModelTypeData(doc, typeElem);
            categories = linkData?.GetCategoryNames()?.ToList() ?? new List<string>();
            var hideExact = new HashSet<string>(req.HideCategories ?? new List<string>(), StringComparer.OrdinalIgnoreCase);
            var hidePrefixes = req.HideCategoryPrefixes ?? new List<string>();
            toHide = categories
                .Where(c => hideExact.Contains(c) || hidePrefixes.Any(p => !string.IsNullOrEmpty(p) && c.StartsWith(p, StringComparison.OrdinalIgnoreCase)))
                .ToList();

            var views3d = new FilteredElementCollector(doc)
                .OfClass(typeof(View3D))
                .Cast<View3D>()
                .Where(v => !v.IsTemplate)
                .ToList();

            foreach (var v3d in views3d)
            {
                view3dNames.Add(v3d.Name);
                foreach (var cat in toHide)
                {
                    try
                    {
                        CoordinationModelLinkUtils.SetVisibilityOverrideForCategory(doc, v3d, typeElem, cat, false);
                    }
                    catch (Exception ex)
                    {
                        warnings.Add($"Hide '{cat}' in '{v3d.Name}' failed: {ex.Message}");
                    }
                }
            }

            tx.Commit();
        }

        var anyView3d = new FilteredElementCollector(doc)
            .OfClass(typeof(View3D))
            .Cast<View3D>()
            .FirstOrDefault(v => !v.IsTemplate);
        var bb = instElem?.get_BoundingBox(null) ?? (anyView3d is not null ? instElem?.get_BoundingBox(anyView3d) : null);
        object? bboxMm = bb is null
            ? null
            : new
            {
                min = new[]
                {
                    Math.Round(UnitConverter.FeetToMm(bb.Min.X), 1),
                    Math.Round(UnitConverter.FeetToMm(bb.Min.Y), 1),
                    Math.Round(UnitConverter.FeetToMm(bb.Min.Z), 1),
                },
                max = new[]
                {
                    Math.Round(UnitConverter.FeetToMm(bb.Max.X), 1),
                    Math.Round(UnitConverter.FeetToMm(bb.Max.Y), 1),
                    Math.Round(UnitConverter.FeetToMm(bb.Max.Z), 1),
                },
            };

        return new
        {
            status = "success",
            operation,
            file_path = fullPath,
            type_id = typeElem.Id.Value.ToString(),
            instance_id = instElem?.Id.Value.ToString() ?? "",
            preserve_colors = req.PreserveColors,
            bbox_mm = bboxMm,
            total_categories = categories.Count,
            categories,
            hidden_categories = toHide,
            views_updated = view3dNames,
            warnings,
        };
#else
        throw new NotSupportedException("LinkCoordinationModel is supported on Revit 2027 (net10.0-windows).");
#endif
    }

    public static object InspectCoordinationModels(UIApplication uiApp)
    {
#if NET10_0_OR_GREATER
        var doc = uiApp.ActiveUIDocument?.Document ?? throw new InvalidOperationException("No active Revit document.");
        var anyView3d = new FilteredElementCollector(doc)
            .OfClass(typeof(View3D))
            .Cast<View3D>()
            .FirstOrDefault(v => !v.IsTemplate);

        var instancesByType = CoordinationModelLinkUtils.GetAllCoordinationModelInstanceIds(doc)
            .Select(id => doc.GetElement(id))
            .Where(e => e is not null)
            .GroupBy(e => e!.GetTypeId())
            .ToDictionary(g => g.Key, g => g.First());

        var items = new List<object>();
        foreach (var tid in CoordinationModelLinkUtils.GetAllCoordinationModelTypeIds(doc))
        {
            if (doc.GetElement(tid) is not ElementType et) continue;
            var data = CoordinationModelLinkUtils.GetCoordinationModelTypeData(doc, et);
            instancesByType.TryGetValue(tid, out var inst);
            var bb = inst?.get_BoundingBox(null) ?? (anyView3d is not null ? inst?.get_BoundingBox(anyView3d) : null);
            items.Add(new
            {
                type_id = tid.Value.ToString(),
                instance_id = inst?.Id.Value.ToString() ?? "",
                name = et.Name,
                source_path = data?.SourcePath ?? "",
                categories = data?.GetCategoryNames()?.ToList() ?? new List<string>(),
                bbox_mm = bb is null
                    ? null
                    : new
                    {
                        min = new[]
                        {
                            Math.Round(UnitConverter.FeetToMm(bb.Min.X), 1),
                            Math.Round(UnitConverter.FeetToMm(bb.Min.Y), 1),
                            Math.Round(UnitConverter.FeetToMm(bb.Min.Z), 1),
                        },
                        max = new[]
                        {
                            Math.Round(UnitConverter.FeetToMm(bb.Max.X), 1),
                            Math.Round(UnitConverter.FeetToMm(bb.Max.Y), 1),
                            Math.Round(UnitConverter.FeetToMm(bb.Max.Z), 1),
                        },
                    },
            });
        }

        return new
        {
            document_title = doc.Title,
            count = items.Count,
            coordination_models = items,
        };
#else
        throw new NotSupportedException("InspectCoordinationModels is supported on Revit 2027 (net10.0-windows).");
#endif
    }

    public static object CreateDisciplineViews(UIApplication uiApp)
    {
        var uiDoc = uiApp.ActiveUIDocument ?? throw new InvalidOperationException("No active UIDocument.");
        return DisciplineViewBuilder.CreateDisciplineViewsAndTemplates(uiDoc.Document, uiDoc.ActiveView?.Id);
    }

    public static object Activate3DView(UIApplication uiApp)
    {
        var uiDoc = uiApp.ActiveUIDocument ?? throw new InvalidOperationException("No active UIDocument.");
        var doc = uiDoc.Document;

        var view3d = new FilteredElementCollector(doc)
            .OfClass(typeof(View3D))
            .Cast<View3D>()
            .FirstOrDefault(v => !v.IsTemplate && string.Equals(v.Name, "BIM_AI_3D", StringComparison.OrdinalIgnoreCase));
        var cutawayName = "BIM_AI_3D_塔内剖切";
        var cutaway3d = new FilteredElementCollector(doc)
            .OfClass(typeof(View3D))
            .Cast<View3D>()
            .FirstOrDefault(v => !v.IsTemplate && string.Equals(v.Name, cutawayName, StringComparison.OrdinalIgnoreCase));
        var skeletonName = "BIM_AI_3D_钢结构骨架";
        var skeleton3d = new FilteredElementCollector(doc)
            .OfClass(typeof(View3D))
            .Cast<View3D>()
            .FirstOrDefault(v => !v.IsTemplate && string.Equals(v.Name, skeletonName, StringComparison.OrdinalIgnoreCase));
        var pureEquipName = "BIM_AI_3D_精细设备(无NWD白模)";
        var pureEquip3d = new FilteredElementCollector(doc)
            .OfClass(typeof(View3D))
            .Cast<View3D>()
            .FirstOrDefault(v => !v.IsTemplate && string.Equals(v.Name, pureEquipName, StringComparison.OrdinalIgnoreCase));
        bool mechWasHiddenInPrimary = false;

        using (var tx = new Transaction(doc, "BIM AI Studio Configure 3D View"))
        {
            FailureSwallower.Attach(tx, new FailureSwallower());
            tx.Start();
            var vft = new FilteredElementCollector(doc)
                .OfClass(typeof(ViewFamilyType))
                .Cast<ViewFamilyType>()
                .First(t => t.ViewFamily == ViewFamily.ThreeDimensional);
            if (view3d is null)
            {
                view3d = View3D.CreateIsometric(doc, vft.Id);
                view3d.Name = "BIM_AI_3D";
            }
            view3d.DetailLevel = ViewDetailLevel.Fine;
            view3d.DisplayStyle = DisplayStyle.ShadingWithEdges;
            view3d.IsSectionBoxActive = false;
            var mechCatPrimary = Category.GetCategory(doc, BuiltInCategory.OST_MechanicalEquipment);
            if (mechCatPrimary is not null)
            {
                mechWasHiddenInPrimary = view3d.GetCategoryHidden(mechCatPrimary.Id);
            }

            if (cutaway3d is null)
            {
                cutaway3d = View3D.CreateIsometric(doc, vft.Id);
                cutaway3d.Name = cutawayName;
            }
            cutaway3d.DetailLevel = ViewDetailLevel.Fine;
            cutaway3d.DisplayStyle = DisplayStyle.ShadingWithEdges;
            cutaway3d.IsSectionBoxActive = true;
            cutaway3d.SetSectionBox(new BoundingBoxXYZ
            {
                Min = new XYZ(UnitConverter.MmToFeet(33000.0), UnitConverter.MmToFeet(24000.0), UnitConverter.MmToFeet(-10000.0)),
                Max = new XYZ(UnitConverter.MmToFeet(64000.0), UnitConverter.MmToFeet(48500.0), UnitConverter.MmToFeet(128000.0)),
            });

            if (skeleton3d is null)
            {
                skeleton3d = View3D.CreateIsometric(doc, vft.Id);
                skeleton3d.Name = skeletonName;
            }
            skeleton3d.DetailLevel = ViewDetailLevel.Fine;
            skeleton3d.DisplayStyle = DisplayStyle.ShadingWithEdges;

            var hideIds = new List<ElementId>();
            foreach (var w in new FilteredElementCollector(doc).OfClass(typeof(Wall)).Cast<Wall>())
            {
                var tn = w.WallType?.Name ?? "";
                if ((tn.Contains("CLADDING", StringComparison.OrdinalIgnoreCase) || tn.Contains("MASONRY", StringComparison.OrdinalIgnoreCase))
                    && w.CanBeHidden(skeleton3d)
                    && !w.IsHidden(skeleton3d))
                {
                    hideIds.Add(w.Id);
                }
            }
            foreach (var fl in new FilteredElementCollector(doc).OfClass(typeof(Floor)).Cast<Floor>())
            {
                var tn = fl.FloorType?.Name ?? "";
                if (tn.Contains("CLADDING", StringComparison.OrdinalIgnoreCase)
                    && fl.CanBeHidden(skeleton3d)
                    && !fl.IsHidden(skeleton3d))
                {
                    hideIds.Add(fl.Id);
                }
            }
            foreach (var rf in new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Roofs).OfClass(typeof(DirectShape)))
            {
                if (rf.CanBeHidden(skeleton3d) && !rf.IsHidden(skeleton3d))
                {
                    hideIds.Add(rf.Id);
                }
            }
            if (hideIds.Count > 0)
            {
                skeleton3d.HideElements(hideIds);
            }

            // Unhide cladding/masonry in BIM_AI_3D and BIM_AI_3D_塔内剖切 in case any were previously hidden
            foreach (var vVisible in new[] { view3d, cutaway3d })
            {
                var hiddenClad = new List<ElementId>();
                foreach (var w in new FilteredElementCollector(doc).OfClass(typeof(Wall)).Cast<Wall>())
                {
                    var tn = w.WallType?.Name ?? "";
                    if ((tn.Contains("CLADDING", StringComparison.OrdinalIgnoreCase) || tn.Contains("MASONRY", StringComparison.OrdinalIgnoreCase))
                        && w.IsHidden(vVisible))
                    {
                        hiddenClad.Add(w.Id);
                    }
                }
                foreach (var fl in new FilteredElementCollector(doc).OfClass(typeof(Floor)).Cast<Floor>())
                {
                    var tn = fl.FloorType?.Name ?? "";
                    if (tn.Contains("CLADDING", StringComparison.OrdinalIgnoreCase) && fl.IsHidden(vVisible))
                    {
                        hiddenClad.Add(fl.Id);
                    }
                }
                foreach (var rf in new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Roofs).OfClass(typeof(DirectShape)))
                {
                    if (rf.IsHidden(vVisible))
                    {
                        hiddenClad.Add(rf.Id);
                    }
                }
                if (hiddenClad.Count > 0)
                {
                    vVisible.UnhideElements(hiddenClad);
                }
            }

            // Hide cladding walls & NWD placeholder coordination model in pureEquip3d so CadQuery equipment colors stand out cleanly
            if (pureEquip3d is null)
            {
                pureEquip3d = View3D.CreateIsometric(doc, vft.Id);
                pureEquip3d.Name = pureEquipName;
            }
            pureEquip3d.DetailLevel = ViewDetailLevel.Fine;
            pureEquip3d.DisplayStyle = DisplayStyle.ShadingWithEdges;
            pureEquip3d.IsSectionBoxActive = false;

            var pureHideIds = new List<ElementId>();
            foreach (var w in new FilteredElementCollector(doc).OfClass(typeof(Wall)).Cast<Wall>())
            {
                var tn = w.WallType?.Name ?? "";
                if ((tn.Contains("CLADDING", StringComparison.OrdinalIgnoreCase) || tn.Contains("MASONRY", StringComparison.OrdinalIgnoreCase))
                    && w.CanBeHidden(pureEquip3d)
                    && !w.IsHidden(pureEquip3d))
                {
                    pureHideIds.Add(w.Id);
                }
            }
            foreach (var fl in new FilteredElementCollector(doc).OfClass(typeof(Floor)).Cast<Floor>())
            {
                var tn = fl.FloorType?.Name ?? "";
                if (tn.Contains("CLADDING", StringComparison.OrdinalIgnoreCase)
                    && fl.CanBeHidden(pureEquip3d)
                    && !fl.IsHidden(pureEquip3d))
                {
                    pureHideIds.Add(fl.Id);
                }
            }
            foreach (var rf in new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Roofs).OfClass(typeof(DirectShape)))
            {
                if (rf.CanBeHidden(pureEquip3d) && !rf.IsHidden(pureEquip3d))
                {
                    pureHideIds.Add(rf.Id);
                }
            }
#if NET10_0_OR_GREATER
            foreach (var cmId in CoordinationModelLinkUtils.GetAllCoordinationModelInstanceIds(doc))
            {
                var cmInst = doc.GetElement(cmId);
                if (cmInst is not null && cmInst.CanBeHidden(pureEquip3d) && !cmInst.IsHidden(pureEquip3d))
                {
                    pureHideIds.Add(cmId);
                }
            }
#endif
            if (pureHideIds.Count > 0)
            {
                pureEquip3d.HideElements(pureHideIds);
            }

            // Unhide any individually hidden equipment DirectShape elements in BIM_AI_3D / cutaway / skeleton / pureEquip3d
            var equipDirectIds = new FilteredElementCollector(doc)
                .OfCategory(BuiltInCategory.OST_MechanicalEquipment)
                .WhereElementIsNotElementType()
                .ToElementIds();
            foreach (var vVisible in new[] { view3d, cutaway3d, skeleton3d, pureEquip3d })
            {
                var hiddenEqs = equipDirectIds.Where(id => doc.GetElement(id)?.IsHidden(vVisible) == true).ToList();
                if (hiddenEqs.Count > 0)
                {
                    vVisible.UnhideElements(hiddenEqs);
                }
            }

            // Set ALL non-template 3D views to Coordination discipline (so non-structural cladding walls appear!)
            // explicitly unhide Mechanical Equipment & Generic Models, and hide levels/grids/analytical categories.
            var unhideCatNames = new[] { "OST_MechanicalEquipment", "OST_GenericModel" };
            var hideCatNames = new[]
            {
                "OST_Levels",
                "OST_Grids",
                "OST_CLines",
                "OST_AnalyticalMember",
                "OST_AnalyticalPanel",
                "OST_AnalyticalNodes",
                "OST_AnalyticalOpening",
                "OST_AnalyticalPipeConnections",
            };
            var allViews3d = new FilteredElementCollector(doc)
                .OfClass(typeof(View3D))
                .Cast<View3D>()
                .Where(v => !v.IsTemplate)
                .ToList();
            var configuredViews = new List<string>();
            foreach (var v3d in allViews3d)
            {
                if (string.Equals(v3d.Name, "BIM_AI_3D", StringComparison.OrdinalIgnoreCase))
                {
                    try
                    {
                        v3d.ViewTemplateId = ElementId.InvalidElementId;
                        foreach (var fid in v3d.GetFilters().ToList())
                        {
                            v3d.RemoveFilter(fid);
                        }
                        foreach (Category cat in doc.Settings.Categories)
                        {
                            if (cat.CategoryType == CategoryType.Model && v3d.CanCategoryBeHidden(cat.Id))
                            {
                                try { v3d.SetCategoryHidden(cat.Id, false); } catch { }
                            }
                        }
                        var hiddenInMaster = new FilteredElementCollector(doc)
                            .WhereElementIsNotElementType()
                            .Where(e => e.Category?.CategoryType == CategoryType.Model && e.IsHidden(v3d) && e.CanBeHidden(v3d))
                            .Select(e => e.Id)
                            .ToList();
                        if (hiddenInMaster.Count > 0)
                        {
                            v3d.UnhideElements(hiddenInMaster);
                        }
                    }
                    catch
                    {
                        // Keep view configuration resilient
                    }
                }
                try
                {
                    v3d.Discipline = ViewDiscipline.Coordination;
                }
                catch
                {
                    // Ignore if view discipline is template-locked
                }
                foreach (var catName in unhideCatNames)
                {
                    if (!Enum.TryParse<BuiltInCategory>(catName, out var bic)) continue;
                    try
                    {
                        var cat = Category.GetCategory(doc, bic);
                        if (cat is not null && v3d.CanCategoryBeHidden(cat.Id))
                        {
                            v3d.SetCategoryHidden(cat.Id, false);
                        }
                    }
                    catch
                    {
                        // Ignore categories unsupported by view
                    }
                }
                foreach (var catName in hideCatNames)
                {
                    if (!Enum.TryParse<BuiltInCategory>(catName, out var bic)) continue;
                    try
                    {
                        var cat = Category.GetCategory(doc, bic);
                        if (cat is not null && v3d.CanCategoryBeHidden(cat.Id))
                        {
                            v3d.SetCategoryHidden(cat.Id, true);
                        }
                    }
                    catch
                    {
                        // Ignore categories unsupported by view
                    }
                }
                configuredViews.Add(v3d.Name);
            }

            tx.Commit();

            uiDoc.ActiveView = view3d;
            var uiView = uiDoc.GetOpenUIViews().FirstOrDefault(u => u.ViewId == view3d.Id);
            uiView?.ZoomToFit();

            return new
            {
                status = "success",
                active_view = view3d.Name,
                discipline = view3d.Discipline.ToString(),
                cutaway_view = cutawayName,
                skeleton_view = skeletonName,
                pure_equipment_view = pureEquipName,
                mech_equipment_was_hidden = mechWasHiddenInPrimary,
                views_configured = configuredViews,
                detail_level = view3d.DetailLevel.ToString(),
                display_style = view3d.DisplayStyle.ToString(),
            };
        }
    }

    public static object ExportIfc(UIApplication uiApp, ExportIfcRequest req)
    {
        var doc = uiApp.ActiveUIDocument?.Document ?? throw new InvalidOperationException("No active Revit document.");
        if (string.IsNullOrWhiteSpace(req.OutputIfcPath))
        {
            throw new ArgumentException("output_ifc_path is required.");
        }

        var fullOut = Path.GetFullPath(req.OutputIfcPath);
        var folder = Path.GetDirectoryName(fullOut) ?? throw new InvalidOperationException("Invalid output IFC folder.");
        var stem = Path.GetFileNameWithoutExtension(fullOut);
        var expectedIfc = Path.Combine(folder, stem + ".ifc");
        Directory.CreateDirectory(folder);

        if (req.Overwrite && File.Exists(expectedIfc))
        {
            File.Delete(expectedIfc);
        }

        var ver = string.Equals(req.IfcVersion?.Trim(), "IFC2X3", StringComparison.OrdinalIgnoreCase)
            ? IFCVersion.IFC2x3
            : IFCVersion.IFC4;

        var opts = new IFCExportOptions
        {
            FileVersion = ver,
            ExportBaseQuantities = true,
            SpaceBoundaryLevel = 0,
            WallAndColumnSplitting = false,
        };

        bool exported;
        using (var tx = new Transaction(doc, "BIM AI Studio Export IFC"))
        {
            tx.Start();
            exported = doc.Export(folder, stem, opts);
            tx.Commit();
        }

        if (!exported || !File.Exists(expectedIfc))
        {
            throw new InvalidOperationException($"Revit IFC export failed for '{expectedIfc}'.");
        }

        return new
        {
            status = "success",
            file_path = expectedIfc,
            file_size_bytes = new FileInfo(expectedIfc).Length,
            ifc_version = ver.ToString(),
        };
    }

    private static void PopulateFootingDims(FamilySymbol? sym, InspectedElementDto dto)
    {
        if (sym is null) return;
        foreach (var name in new[] { "Width", "宽度", "b", "基础宽度" })
        {
            var p = sym.LookupParameter(name);
            if (p is not null && p.StorageType == StorageType.Double)
            {
                dto.WidthMm = Math.Round(UnitConverter.FeetToMm(p.AsDouble()), 2);
                break;
            }
        }
        foreach (var name in new[] { "Length", "长度", "l", "h", "基础长度" })
        {
            var p = sym.LookupParameter(name);
            if (p is not null && p.StorageType == StorageType.Double)
            {
                dto.LengthMm = Math.Round(UnitConverter.FeetToMm(p.AsDouble()), 2);
                break;
            }
        }
        foreach (var name in new[] { "Foundation Thickness", "厚度", "基础厚度", "Thickness" })
        {
            var p = sym.LookupParameter(name);
            if (p is not null && p.StorageType == StorageType.Double)
            {
                dto.ThicknessMm = Math.Round(UnitConverter.FeetToMm(p.AsDouble()), 2);
                break;
            }
        }
    }

    private static void PopulateSymbolDims(FamilySymbol? sym, InspectedElementDto dto)
    {
        if (sym is null) return;
        foreach (var wName in SectionNameResolver.WidthParamAliases)
        {
            var p = sym.LookupParameter(wName);
            if (p is not null && p.StorageType == StorageType.Double)
            {
                dto.WidthMm = Math.Round(UnitConverter.FeetToMm(p.AsDouble()), 2);
                break;
            }
        }
        foreach (var dName in SectionNameResolver.DepthParamAliases)
        {
            var p = sym.LookupParameter(dName);
            if (p is not null && p.StorageType == StorageType.Double)
            {
                dto.DepthMm = Math.Round(UnitConverter.FeetToMm(p.AsDouble()), 2);
                break;
            }
        }
    }
}
