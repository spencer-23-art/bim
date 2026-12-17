using Autodesk.Revit.DB;
using BimAiStudio.RevitEngine.Addin.Core;
#if NET10_0_OR_GREATER
using Autodesk.Revit.DB.ExternalData;
#endif

namespace BimAiStudio.RevitEngine.Addin.Builders;

public static class DisciplineViewBuilder
{
    private sealed record DisciplineSpec(
        string ViewName,
        string TemplateName,
        IReadOnlyList<BuiltInCategory> AllowedCategories,
        string? FilterName,
        string? FilterTagValue
    );

    private static readonly DisciplineSpec[] Specs =
    {
        new(
            "3D-管线",
            "VT-管线",
            new[]
            {
#if NET10_0_OR_GREATER
                BuiltInCategory.OST_Coordination_Model,
#endif
                BuiltInCategory.OST_PipeCurves,
                BuiltInCategory.OST_PipeFitting,
                BuiltInCategory.OST_PipeAccessory,
                BuiltInCategory.OST_PipeInsulations,
                BuiltInCategory.OST_FlexPipeCurves,
                BuiltInCategory.OST_DuctCurves,
                BuiltInCategory.OST_DuctFitting,
                BuiltInCategory.OST_DuctAccessory,
                BuiltInCategory.OST_DuctInsulations,
                BuiltInCategory.OST_PlumbingFixtures,
            },
            null,
            null
        ),
        new(
            "3D-设备",
            "VT-设备",
            new[]
            {
                BuiltInCategory.OST_MechanicalEquipment,
                BuiltInCategory.OST_SpecialityEquipment,
            },
            null,
            null
        ),
        new(
            "3D-钢结构",
            "VT-钢结构",
            new[]
            {
                BuiltInCategory.OST_StructuralColumns,
                BuiltInCategory.OST_StructuralFraming,
                BuiltInCategory.OST_StructConnections,
                BuiltInCategory.OST_Floors,
                BuiltInCategory.OST_Stairs,
                BuiltInCategory.OST_StairsRailing,
            },
            "FLT-隐藏非钢结构",
            "钢结构"
        ),
        new(
            "3D-混凝土",
            "VT-混凝土",
            new[]
            {
                BuiltInCategory.OST_StructuralColumns,
                BuiltInCategory.OST_StructuralFraming,
                BuiltInCategory.OST_Walls,
                BuiltInCategory.OST_Floors,
                BuiltInCategory.OST_StructuralFoundation,
                BuiltInCategory.OST_Stairs,
            },
            "FLT-隐藏非混凝土",
            "混凝土"
        ),
        new(
            "3D-建筑",
            "VT-建筑",
            new[]
            {
                BuiltInCategory.OST_Walls,
                BuiltInCategory.OST_Floors,
                BuiltInCategory.OST_Windows,
                BuiltInCategory.OST_Doors,
                BuiltInCategory.OST_Roofs,
                BuiltInCategory.OST_GenericModel,
            },
            "FLT-隐藏非建筑",
            "建筑"
        ),
    };

    public static object CreateDisciplineViewsAndTemplates(Document doc, ElementId? activeViewId = null)
    {
        var base3d = FindBase3DView(doc);
        if (base3d is null)
        {
            throw new InvalidOperationException("No source non-template 3D view available to duplicate.");
        }

        var vft = new FilteredElementCollector(doc)
            .OfClass(typeof(ViewFamilyType))
            .Cast<ViewFamilyType>()
            .FirstOrDefault(t => t.ViewFamily == ViewFamily.ThreeDimensional);

        var taggedCounts = new Dictionary<string, int>(StringComparer.Ordinal);
        var createdResults = new List<object>();

        using (var tx = new Transaction(doc, "BIM AI Studio 分专业三维视图与样板"))
        {
            FailureSwallower.Attach(tx, new FailureSwallower());
            tx.Start();

            // 1. Tag every structural/architectural/MEP element in ALL_MODEL_INSTANCE_COMMENTS so View Filters separate Steel / Concrete / Arch
            TagAllElementDisciplines(doc, taggedCounts);

            // 2. Ensure reusable NotEquals View Filters per discipline
            var filterIds = new Dictionary<string, ElementId>(StringComparer.Ordinal);
            foreach (var sp in Specs)
            {
                if (!string.IsNullOrEmpty(sp.FilterName) && !string.IsNullOrEmpty(sp.FilterTagValue))
                {
                    filterIds[sp.FilterName] = EnsureNotEqualsFilter(doc, sp.FilterName, sp.AllowedCategories, sp.FilterTagValue);
                }
            }

            // 3. Create each discipline 3D view + corresponding View Template
            foreach (var sp in Specs)
            {
                // Detach & delete any existing template with the same name
                var oldTpl = new FilteredElementCollector(doc)
                    .OfClass(typeof(View3D))
                    .Cast<View3D>()
                    .FirstOrDefault(v => v.IsTemplate && string.Equals(v.Name, sp.TemplateName, StringComparison.OrdinalIgnoreCase));
                if (oldTpl is not null)
                {
                    foreach (var vRef in new FilteredElementCollector(doc).OfClass(typeof(View)).Cast<View>())
                    {
                        if (!vRef.IsTemplate && vRef.ViewTemplateId == oldTpl.Id)
                        {
                            vRef.ViewTemplateId = ElementId.InvalidElementId;
                        }
                    }
                    doc.Delete(oldTpl.Id);
                }

                // Reuse if it happens to be the active view; otherwise replace cleanly from base3d
                var view = new FilteredElementCollector(doc)
                    .OfClass(typeof(View3D))
                    .Cast<View3D>()
                    .FirstOrDefault(v => !v.IsTemplate && string.Equals(v.Name, sp.ViewName, StringComparison.OrdinalIgnoreCase));

                if (view is not null && activeViewId is not null && view.Id == activeViewId)
                {
                    view.ViewTemplateId = ElementId.InvalidElementId;
                    foreach (var fid in view.GetFilters().ToList())
                    {
                        view.RemoveFilter(fid);
                    }
                }
                else
                {
                    if (view is not null)
                    {
                        doc.Delete(view.Id);
                    }
                    var dupId = base3d.Id != ElementId.InvalidElementId
                        ? base3d.Duplicate(ViewDuplicateOption.Duplicate)
                        : (vft is not null ? View3D.CreateIsometric(doc, vft.Id).Id : throw new InvalidOperationException("Cannot create 3D view."));
                    view = (View3D)doc.GetElement(dupId);
                    view.Name = sp.ViewName;
                }

                view.ViewTemplateId = ElementId.InvalidElementId;
                view.IsSectionBoxActive = false;
                view.DetailLevel = ViewDetailLevel.Fine;
                view.DisplayStyle = DisplayStyle.ShadingWithEdges;

                var allowedIds = sp.AllowedCategories
                    .Select(c => new ElementId(c))
                    .ToHashSet();

                // Close all Model categories except this discipline's allowed categories
                foreach (Category cat in doc.Settings.Categories)
                {
                    if (cat.CategoryType != CategoryType.Model)
                    {
                        continue;
                    }
                    if (!view.CanCategoryBeHidden(cat.Id))
                    {
                        continue;
                    }
                    var shouldHide = !allowedIds.Contains(cat.Id);
                    try
                    {
                        view.SetCategoryHidden(cat.Id, shouldHide);
                    }
                    catch
                    {
                        // Ignore categories whose visibility cannot be toggled in 3D views
                    }
                }

#if NET10_0_OR_GREATER
                var coordCat = Category.GetCategory(doc, BuiltInCategory.OST_Coordination_Model);
                if (coordCat is not null && view.CanCategoryBeHidden(coordCat.Id))
                {
                    try
                    {
                        view.SetCategoryHidden(coordCat.Id, !allowedIds.Contains(coordCat.Id));
                    }
                    catch
                    {
                    }
                }
                var coordHideIds = new List<ElementId>();
                var coordShowIds = new List<ElementId>();
                var showCoord = allowedIds.Contains(new ElementId(BuiltInCategory.OST_Coordination_Model));
                foreach (var cmId in CoordinationModelLinkUtils.GetAllCoordinationModelInstanceIds(doc))
                {
                    var cm = doc.GetElement(cmId);
                    if (cm is null || !cm.CanBeHidden(view)) continue;
                    if (showCoord && cm.IsHidden(view)) coordShowIds.Add(cmId);
                    else if (!showCoord && !cm.IsHidden(view)) coordHideIds.Add(cmId);
                }
                if (coordHideIds.Count > 0) view.HideElements(coordHideIds);
                if (coordShowIds.Count > 0) view.UnhideElements(coordShowIds);
#endif

                foreach (var oldFid in view.GetFilters().ToList())
                {
                    view.RemoveFilter(oldFid);
                }
                if (!string.IsNullOrEmpty(sp.FilterName) && filterIds.TryGetValue(sp.FilterName, out var fltId))
                {
                    view.AddFilter(fltId);
                    view.SetFilterVisibility(fltId, false);
                }

                // Snapshot configured visibility & filters into a named View Template and bind it back
                var tpl = view.CreateViewTemplate();
                tpl.Name = sp.TemplateName;
                view.ViewTemplateId = tpl.Id;

                createdResults.Add(new
                {
                    view_name = view.Name,
                    view_id = view.Id.Value.ToString(),
                    template_name = tpl.Name,
                    template_id = tpl.Id.Value.ToString(),
                    allowed_categories = sp.AllowedCategories.Select(c => c.ToString()).ToArray(),
                    filter = sp.FilterName ?? "",
                });
            }

            tx.Commit();
        }

        return new
        {
            status = "ok",
            views_created = createdResults.Count,
            views = createdResults,
            tagged_element_counts = taggedCounts,
        };
    }

    private static View3D? FindBase3DView(Document doc)
    {
        var views = new FilteredElementCollector(doc)
            .OfClass(typeof(View3D))
            .Cast<View3D>()
            .Where(v => !v.IsTemplate && !v.IsPerspective)
            .ToList();
        return views.FirstOrDefault(v => string.Equals(v.Name, "BIM_AI_3D", StringComparison.OrdinalIgnoreCase))
            ?? views.FirstOrDefault(v => string.Equals(v.Name, "{3D}", StringComparison.OrdinalIgnoreCase))
            ?? views.FirstOrDefault();
    }

    private static ElementId EnsureNotEqualsFilter(
        Document doc,
        string filterName,
        IReadOnlyList<BuiltInCategory> categories,
        string expectedTag)
    {
        var old = new FilteredElementCollector(doc)
            .OfClass(typeof(ParameterFilterElement))
            .Cast<ParameterFilterElement>()
            .FirstOrDefault(f => string.Equals(f.Name, filterName, StringComparison.OrdinalIgnoreCase));
        if (old is not null)
        {
            doc.Delete(old.Id);
        }

        var catIds = categories.Select(c => new ElementId(c)).ToList();
        var rule = ParameterFilterRuleFactory.CreateNotEqualsRule(
            new ElementId(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS),
            expectedTag);
        var elemFilter = new ElementParameterFilter(rule);
        var pfe = ParameterFilterElement.Create(doc, filterName, catIds, elemFilter);
        return pfe.Id;
    }

    private static void TagAllElementDisciplines(Document doc, Dictionary<string, int> counts)
    {
        void SetTag(Element e, string tag)
        {
            var p = e.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS);
            if (p is not null && !p.IsReadOnly)
            {
                p.Set(tag);
            }
            counts[tag] = counts.TryGetValue(tag, out var n) ? n + 1 : 1;
        }

        foreach (var e in new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_MechanicalEquipment).WhereElementIsNotElementType())
        {
            SetTag(e, "设备");
        }
        foreach (var e in new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_GenericModel).WhereElementIsNotElementType())
        {
            var mark = e.get_Parameter(BuiltInParameter.ALL_MODEL_MARK)?.AsString() ?? "";
            var nm = e.Name ?? "";
            if (mark.StartsWith("ZLT_LOGO", StringComparison.OrdinalIgnoreCase)
                || mark.StartsWith("CLAD_", StringComparison.OrdinalIgnoreCase)
                || nm.StartsWith("ZLT_LOGO", StringComparison.OrdinalIgnoreCase))
            {
                SetTag(e, "建筑");
            }
        }
        foreach (var e in new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Windows).WhereElementIsNotElementType())
        {
            SetTag(e, "建筑");
        }
        foreach (var e in new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Doors).WhereElementIsNotElementType())
        {
            SetTag(e, "建筑");
        }
        foreach (var f in new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_StructuralFoundation).WhereElementIsNotElementType())
        {
            SetTag(f, "混凝土");
        }
        foreach (var r in new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_StairsRailing).WhereElementIsNotElementType())
        {
            SetTag(r, "钢结构");
        }
        foreach (var sc in new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_StructConnections).WhereElementIsNotElementType())
        {
            SetTag(sc, "钢结构");
        }

        foreach (var e in new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Walls).WhereElementIsNotElementType())
        {
            var tn = (e is Wall w ? w.WallType?.Name : e.Name) ?? "";
            var mark = e.get_Parameter(BuiltInParameter.ALL_MODEL_MARK)?.AsString() ?? "";
            var isArch = tn.Contains("CLADDING", StringComparison.OrdinalIgnoreCase)
                || tn.Contains("MASONRY", StringComparison.OrdinalIgnoreCase)
                || mark.StartsWith("CLAD_", StringComparison.OrdinalIgnoreCase)
                || mark.StartsWith("RIB_W14_", StringComparison.OrdinalIgnoreCase)
                || mark.StartsWith("W14_CLAD", StringComparison.OrdinalIgnoreCase)
                || mark.StartsWith("PLINTH_", StringComparison.OrdinalIgnoreCase)
                || mark.StartsWith("DOOR_HOST_", StringComparison.OrdinalIgnoreCase);
            SetTag(e, isArch ? "建筑" : "混凝土");
        }

        foreach (var e in new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Floors).WhereElementIsNotElementType())
        {
            var tn = (e is Floor fl ? fl.FloorType?.Name : e.Name) ?? "";
            var mark = e.get_Parameter(BuiltInParameter.ALL_MODEL_MARK)?.AsString() ?? "";
            var matNames = string.Join(" ", e.GetMaterialIds(false).Select(id => doc.GetElement(id)?.Name ?? ""));
            string tag;
            if (tn.Contains("CLADDING", StringComparison.OrdinalIgnoreCase)
                || mark.StartsWith("ROOF_", StringComparison.OrdinalIgnoreCase)
                || mark.StartsWith("CANOPY", StringComparison.OrdinalIgnoreCase)
                || matNames.Contains("CLADDING_ROOF", StringComparison.OrdinalIgnoreCase))
            {
                tag = "建筑";
            }
            else if (tn.Contains("STEEL", StringComparison.OrdinalIgnoreCase)
                || tn.Contains("Q355", StringComparison.OrdinalIgnoreCase)
                || tn.Contains("Q235", StringComparison.OrdinalIgnoreCase)
                || mark.StartsWith("DK_PLAT_", StringComparison.OrdinalIgnoreCase)
                || mark.StartsWith("LJ_PLAT_", StringComparison.OrdinalIgnoreCase)
                || mark.StartsWith("LJ_MEZZ", StringComparison.OrdinalIgnoreCase)
                || mark.StartsWith("LJ_PITS_LAND", StringComparison.OrdinalIgnoreCase)
                || mark.StartsWith("LJ_LAND_", StringComparison.OrdinalIgnoreCase)
                || mark.StartsWith("LJ_ST", StringComparison.OrdinalIgnoreCase)
                || mark.StartsWith("ZLT_WALK_", StringComparison.OrdinalIgnoreCase)
                || mark.StartsWith("ZLT_STEEL_WALK", StringComparison.OrdinalIgnoreCase)
                || mark.StartsWith("ZLT_PLAT_", StringComparison.OrdinalIgnoreCase)
                || matNames.Contains("STEEL", StringComparison.OrdinalIgnoreCase)
                || matNames.Contains("STEEL_PLATE", StringComparison.OrdinalIgnoreCase)
                || matNames.Contains("STEEL_GRATING", StringComparison.OrdinalIgnoreCase)
                || matNames.Contains("Q355", StringComparison.OrdinalIgnoreCase)
                || matNames.Contains("Q235", StringComparison.OrdinalIgnoreCase))
            {
                tag = "钢结构";
            }
            else
            {
                tag = "混凝土";
            }
            SetTag(e, tag);
        }

        foreach (var e in new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Roofs).WhereElementIsNotElementType())
        {
            SetTag(e, "建筑");
        }

        foreach (var cat in new[] { BuiltInCategory.OST_StructuralColumns, BuiltInCategory.OST_StructuralFraming })
        {
            foreach (var e in new FilteredElementCollector(doc).OfCategory(cat).WhereElementIsNotElementType())
            {
                var inst = e as FamilyInstance;
                var symName = inst?.Symbol?.Name ?? "";
                var famName = inst?.Symbol?.FamilyName ?? "";
                var matId = e.get_Parameter(BuiltInParameter.STRUCTURAL_MATERIAL_PARAM)?.AsElementId();
                var matName = matId is not null && matId != ElementId.InvalidElementId ? (doc.GetElement(matId)?.Name ?? "") : "";
                var isConcrete = symName.Contains("_RC_", StringComparison.OrdinalIgnoreCase)
                    || famName.Contains("Concrete", StringComparison.OrdinalIgnoreCase)
                    || famName.Contains("混凝土", StringComparison.OrdinalIgnoreCase)
                    || matName.Contains("C30", StringComparison.OrdinalIgnoreCase)
                    || matName.Contains("C35", StringComparison.OrdinalIgnoreCase)
                    || matName.Contains("C40", StringComparison.OrdinalIgnoreCase)
                    || matName.Contains("Concrete", StringComparison.OrdinalIgnoreCase);
                SetTag(e, isConcrete ? "混凝土" : "钢结构");
            }
        }

        foreach (var e in new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Stairs).WhereElementIsNotElementType())
        {
            var mark = e.get_Parameter(BuiltInParameter.ALL_MODEL_MARK)?.AsString() ?? e.Name ?? "";
            var matNames = string.Join(" ", e.GetMaterialIds(false).Select(id => doc.GetElement(id)?.Name ?? ""));
            var isSteel = mark.StartsWith("LJ_ST", StringComparison.OrdinalIgnoreCase)
                || mark.StartsWith("PLANT_LAD_", StringComparison.OrdinalIgnoreCase)
                || mark.StartsWith("DK_W10113_STAIR", StringComparison.OrdinalIgnoreCase)
                || matNames.Contains("STEEL", StringComparison.OrdinalIgnoreCase)
                || matNames.Contains("RAILING", StringComparison.OrdinalIgnoreCase)
                || matNames.Contains("Q355", StringComparison.OrdinalIgnoreCase)
                || matNames.Contains("Q235", StringComparison.OrdinalIgnoreCase);
            SetTag(e, isSteel ? "钢结构" : "混凝土");
        }
    }
}
