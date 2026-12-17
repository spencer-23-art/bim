from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import ifcopenshell
import ifcopenshell.api

from bim_ai_studio.schema.models import StructuralProjectModel


def _make_axis_placement(
    ifc: ifcopenshell.file,
    x: float,
    y: float,
    z: float,
    dir_x: tuple[float, float, float] | None = None,
    axis_z: tuple[float, float, float] = (0.0, 0.0, 1.0),
) -> Any:
    loc = ifc.create_entity("IfcCartesianPoint", Coordinates=(float(x), float(y), float(z)))
    z_dir = ifc.create_entity("IfcDirection", DirectionRatios=axis_z) if axis_z != (0.0, 0.0, 1.0) else None
    x_dir = ifc.create_entity("IfcDirection", DirectionRatios=dir_x) if dir_x is not None else None
    return ifc.create_entity("IfcAxis2Placement3D", Location=loc, Axis=z_dir, RefDirection=x_dir)


def _make_local_placement(
    ifc: ifcopenshell.file,
    rel_to: Any,
    x: float,
    y: float,
    z: float,
    dir_x: tuple[float, float, float] | None = None,
    axis_z: tuple[float, float, float] = (0.0, 0.0, 1.0),
) -> Any:
    axis = _make_axis_placement(ifc, x, y, z, dir_x=dir_x, axis_z=axis_z)
    return ifc.create_entity("IfcLocalPlacement", PlacementRelTo=rel_to, RelativePlacement=axis)


def _arc_circle_3pt(p1: tuple[float, float], p2: tuple[float, float], p3: tuple[float, float]) -> tuple[float, float, float, float, float, float] | None:
    (x1, y1), (x2, y2), (x3, y3) = p1, p2, p3
    d = 2.0 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    if abs(d) < 1e-6:
        return None
    ux = ((x1**2 + y1**2) * (y2 - y3) + (x2**2 + y2**2) * (y3 - y1) + (x3**2 + y3**2) * (y1 - y2)) / d
    uy = ((x1**2 + y1**2) * (x3 - x2) + (x2**2 + y2**2) * (x1 - x3) + (x3**2 + y3**2) * (x2 - x1)) / d
    r = math.hypot(x1 - ux, y1 - uy)
    a1 = math.atan2(y1 - uy, x1 - ux)
    a2 = math.atan2(y2 - uy, x2 - ux)
    a3 = math.atan2(y3 - uy, x3 - ux)
    return ux, uy, r, a1, a2, a3


def _arc_wall_rep(
    ifc: ifcopenshell.file,
    context: Any,
    p1: tuple[float, float],
    pmid: tuple[float, float],
    p2: tuple[float, float],
    thickness: float,
    height: float,
    segments: int = 24,
) -> Any:
    circ = _arc_circle_3pt(p1, pmid, p2)
    if circ is None:
        return None
    cx, cy, r, a1, a2, am = circ
    # Normalize sweep direction through am
    da_end = (a2 - a1) % (2.0 * math.pi)
    da_mid = (am - a1) % (2.0 * math.pi)
    sweep = da_end if da_mid <= da_end else da_end - 2.0 * math.pi

    r_out = r + thickness / 2.0
    r_in = max(10.0, r - thickness / 2.0)
    pts: list[tuple[float, float]] = []
    for i in range(segments + 1):
        ang = a1 + sweep * (i / segments)
        pts.append((cx + r_out * math.cos(ang), cy + r_out * math.sin(ang)))
    for i in range(segments, -1, -1):
        ang = a1 + sweep * (i / segments)
        pts.append((cx + r_in * math.cos(ang), cy + r_in * math.sin(ang)))
    pts.append(pts[0])
    curve = ifc.create_entity("IfcPolyline", Points=[ifc.create_entity("IfcCartesianPoint", Coordinates=pt) for pt in pts])
    profile = ifc.create_entity("IfcArbitraryClosedProfileDef", ProfileType="AREA", OuterCurve=curve)
    solid = ifc.create_entity(
        "IfcExtrudedAreaSolid",
        SweptArea=profile,
        Position=_make_axis_placement(ifc, 0.0, 0.0, 0.0),
        ExtrudedDirection=ifc.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
        Depth=max(1.0, float(height)),
    )
    shape = ifc.create_entity(
        "IfcShapeRepresentation",
        ContextOfItems=context,
        RepresentationIdentifier="Body",
        RepresentationType="SweptSolid",
        Items=[solid],
    )
    return ifc.create_entity("IfcProductDefinitionShape", Representations=[shape])


def _rect_extruded_rep(
    ifc: ifcopenshell.file,
    context: Any,
    x_dim: float,
    y_dim: float,
    height: float,
    *,
    position: Any = None,
    extrude_dir: tuple[float, float, float] = (0.0, 0.0, 1.0),
) -> Any:
    profile = ifc.create_entity(
        "IfcRectangleProfileDef",
        ProfileType="AREA",
        XDim=max(1.0, float(x_dim)),
        YDim=max(1.0, float(y_dim)),
    )
    solid = ifc.create_entity(
        "IfcExtrudedAreaSolid",
        SweptArea=profile,
        Position=position or _make_axis_placement(ifc, 0.0, 0.0, 0.0),
        ExtrudedDirection=ifc.create_entity("IfcDirection", DirectionRatios=extrude_dir),
        Depth=max(1.0, float(height)),
    )
    shape = ifc.create_entity(
        "IfcShapeRepresentation",
        ContextOfItems=context,
        RepresentationIdentifier="Body",
        RepresentationType="SweptSolid",
        Items=[solid],
    )
    return ifc.create_entity("IfcProductDefinitionShape", Representations=[shape])


def _h_steel_extruded_rep(
    ifc: ifcopenshell.file,
    context: Any,
    depth_mm: float,
    width_mm: float,
    web_t_mm: float,
    flange_t_mm: float,
    height_mm: float,
) -> Any:
    profile = ifc.create_entity(
        "IfcIShapeProfileDef",
        ProfileType="AREA",
        OverallWidth=max(10.0, float(width_mm)),
        OverallDepth=max(10.0, float(depth_mm)),
        WebThickness=max(2.0, float(web_t_mm or 12.0)),
        FlangeThickness=max(2.0, float(flange_t_mm or 16.0)),
    )
    solid = ifc.create_entity(
        "IfcExtrudedAreaSolid",
        SweptArea=profile,
        Position=_make_axis_placement(ifc, 0.0, 0.0, 0.0),
        ExtrudedDirection=ifc.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
        Depth=max(1.0, float(height_mm)),
    )
    shape = ifc.create_entity(
        "IfcShapeRepresentation",
        ContextOfItems=context,
        RepresentationIdentifier="Body",
        RepresentationType="SweptSolid",
        Items=[solid],
    )
    return ifc.create_entity("IfcProductDefinitionShape", Representations=[shape])


def _attach_pset(ifc: ifcopenshell.file, elem: Any, props: dict[str, Any]) -> None:
    pset = ifcopenshell.api.run("pset.add_pset", ifc, product=elem, name="Pset_BimAiStudio")
    ifcopenshell.api.run("pset.edit_pset", ifc, pset=pset, properties=props)


def export_structural_model_to_ifc4(
    model: StructuralProjectModel,
    output_ifc_path: str | Path,
) -> dict[str, Any]:
    """Export a confirmed StructuralProjectModel directly to a parametric IFC4 file using IfcOpenShell."""
    safe = model.confirmed_only_copy()
    out_path = Path(output_ifc_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    ifc = ifcopenshell.file(schema="IFC4")
    project = ifcopenshell.api.run("root.create_entity", ifc, ifc_class="IfcProject", name=safe.project_id)
    ifcopenshell.api.run(
        "unit.assign_unit",
        ifc,
        length={"is_metric": True, "raw": "MILLIMETERS"},
    )

    model_ctx = ifcopenshell.api.run("context.add_context", ifc, context_type="Model")
    body_ctx = ifcopenshell.api.run(
        "context.add_context",
        ifc,
        context_type="Model",
        context_identifier="Body",
        target_view="MODEL_VIEW",
        parent=model_ctx,
    )

    site = ifcopenshell.api.run("root.create_entity", ifc, ifc_class="IfcSite", name="Industrial Site")
    building = ifcopenshell.api.run("root.create_entity", ifc, ifc_class="IfcBuilding", name=safe.project_id)
    ifcopenshell.api.run("aggregate.assign_object", ifc, relating_object=project, products=[site])
    ifcopenshell.api.run("aggregate.assign_object", ifc, relating_object=site, products=[building])

    level_elev_map = {lvl.name: float(lvl.elevation_mm) for lvl in safe.levels}
    storey_by_name: dict[str, Any] = {}
    sorted_levels = sorted(safe.levels, key=lambda l: l.elevation_mm)
    for lvl in sorted_levels:
        storey = ifcopenshell.api.run("root.create_entity", ifc, ifc_class="IfcBuildingStorey", name=lvl.name)
        storey.Elevation = float(lvl.elevation_mm)
        storey.ObjectPlacement = _make_local_placement(ifc, None, 0.0, 0.0, float(lvl.elevation_mm))
        ifcopenshell.api.run("aggregate.assign_object", ifc, relating_object=building, products=[storey])
        storey_by_name[lvl.name] = storey

    if not storey_by_name:
        default_storey = ifcopenshell.api.run("root.create_entity", ifc, ifc_class="IfcBuildingStorey", name="±0.000")
        default_storey.Elevation = 0.0
        default_storey.ObjectPlacement = _make_local_placement(ifc, None, 0.0, 0.0, 0.0)
        ifcopenshell.api.run("aggregate.assign_object", ifc, relating_object=building, products=[default_storey])
        storey_by_name["±0.000"] = default_storey
        level_elev_map["±0.000"] = 0.0

    default_storey = next(iter(storey_by_name.values()))

    # Grids
    if safe.grids:
        ifc_grid = ifcopenshell.api.run("root.create_entity", ifc, ifc_class="IfcGrid", name="StructuralGrid")
        u_axes: list[Any] = []
        v_axes: list[Any] = []
        w_axes: list[Any] = []
        for g in safe.grids:
            p0 = ifc.create_entity("IfcCartesianPoint", Coordinates=(float(g.start_mm.x_mm), float(g.start_mm.y_mm)))
            p1 = ifc.create_entity("IfcCartesianPoint", Coordinates=(float(g.end_mm.x_mm), float(g.end_mm.y_mm)))
            poly = ifc.create_entity("IfcPolyline", Points=[p0, p1])
            axis = ifc.create_entity("IfcGridAxis", AxisTag=g.name, AxisCurve=poly, SameSense=True)
            if g.orientation == "vertical":
                u_axes.append(axis)
            elif g.orientation == "horizontal":
                v_axes.append(axis)
            else:
                w_axes.append(axis)
        ifc_grid.UAxes = u_axes
        ifc_grid.VAxes = v_axes
        if w_axes:
            ifc_grid.WAxes = w_axes
        ifcopenshell.api.run("spatial.assign_container", ifc, relating_structure=default_storey, products=[ifc_grid])

    counts = {
        "levels": len(safe.levels),
        "grids": len(safe.grids),
        "columns": 0,
        "beams": 0,
        "walls": 0,
        "slabs": 0,
        "foundations": 0,
        "stairs": 0,
        "railings": 0,
        "equipments": 0,
    }

    # Columns
    for col in safe.columns:
        base_z = level_elev_map.get(col.base_level, 0.0) + float(col.base_offset_mm)
        top_z = level_elev_map.get(col.top_level, base_z + 3000.0) + float(col.top_offset_mm)
        height = max(200.0, top_z - base_z)
        ang = math.radians(col.rotation_deg)
        dir_x = (math.cos(ang), math.sin(ang), 0.0)
        elem = ifcopenshell.api.run("root.create_entity", ifc, ifc_class="IfcColumn", name=col.code)
        elem.Tag = col.business_id
        elem.ObjectPlacement = _make_local_placement(ifc, None, col.center_mm.x_mm, col.center_mm.y_mm, base_z, dir_x=dir_x)
        if col.section.shape == "h_steel":
            elem.Representation = _h_steel_extruded_rep(
                ifc,
                body_ctx,
                col.section.depth_mm or 350.0,
                col.section.width_mm or 250.0,
                col.section.web_thickness_mm or 12.0,
                col.section.flange_thickness_mm or 16.0,
                height,
            )
        else:
            elem.Representation = _rect_extruded_rep(
                ifc,
                body_ctx,
                col.section.width_mm or 400.0,
                col.section.depth_mm or 400.0,
                height,
            )
        storey = storey_by_name.get(col.base_level, default_storey)
        ifcopenshell.api.run("spatial.assign_container", ifc, relating_structure=storey, products=[elem])
        _attach_pset(ifc, elem, {"BusinessId": col.business_id, "Code": col.code, "Material": col.material})
        counts["columns"] += 1

    # Beams
    for bm in safe.beams:
        dx = bm.end_mm.x_mm - bm.start_mm.x_mm
        dy = bm.end_mm.y_mm - bm.start_mm.y_mm
        top_z = level_elev_map.get(bm.reference_level, 0.0) + float(bm.z_offset_mm)
        end_top_z = level_elev_map.get(bm.reference_level, 0.0) + float(
            bm.end_z_offset_mm if bm.end_z_offset_mm is not None else bm.z_offset_mm
        )
        dz = end_top_z - top_z
        length = math.sqrt(dx * dx + dy * dy + dz * dz)
        if length < 1.0:
            continue
        ux, uy, uz = dx / length, dy / length, dz / length
        horiz_len = math.hypot(dx, dy) or 1.0
        local_y = (-dy / horiz_len, dx / horiz_len, 0.0)
        local_z = (
            local_y[1] * uz - local_y[2] * uy,
            local_y[2] * ux - local_y[0] * uz,
            local_y[0] * uy - local_y[1] * ux,
        )
        b_w = float(bm.section.width_mm or 250.0)
        b_h = float(bm.section.depth_mm or 600.0)
        elem = ifcopenshell.api.run("root.create_entity", ifc, ifc_class="IfcBeam", name=bm.code)
        elem.Tag = bm.business_id
        elem.ObjectPlacement = _make_local_placement(
            ifc,
            None,
            bm.start_mm.x_mm,
            bm.start_mm.y_mm,
            top_z - b_h / 2.0,
            dir_x=(ux, uy, uz),
            axis_z=local_z,
        )
        pos = _make_axis_placement(ifc, 0.0, 0.0, 0.0, dir_x=(0.0, 1.0, 0.0), axis_z=(1.0, 0.0, 0.0))
        elem.Representation = _rect_extruded_rep(ifc, body_ctx, b_w, b_h, length, position=pos)
        storey = storey_by_name.get(bm.reference_level, default_storey)
        ifcopenshell.api.run("spatial.assign_container", ifc, relating_structure=storey, products=[elem])
        _attach_pset(ifc, elem, {"BusinessId": bm.business_id, "Code": bm.code, "Material": bm.material})
        counts["beams"] += 1

    # Walls
    for w in safe.walls:
        base_z = level_elev_map.get(w.base_level, 0.0) + float(w.base_offset_mm)
        top_z = level_elev_map.get(w.top_level, base_z + 1500.0) + float(w.top_offset_mm)
        height = max(200.0, top_z - base_z)
        elem = ifcopenshell.api.run("root.create_entity", ifc, ifc_class="IfcWall", name=w.code)
        elem.Tag = w.business_id
        if w.arc_mid_mm is not None:
            arc_rep = _arc_wall_rep(
                ifc,
                body_ctx,
                (w.start_mm.x_mm, w.start_mm.y_mm),
                (w.arc_mid_mm.x_mm, w.arc_mid_mm.y_mm),
                (w.end_mm.x_mm, w.end_mm.y_mm),
                w.thickness_mm,
                height,
            )
            if arc_rep is None:
                continue
            elem.ObjectPlacement = _make_local_placement(ifc, None, 0.0, 0.0, base_z)
            elem.Representation = arc_rep
        else:
            dx = w.end_mm.x_mm - w.start_mm.x_mm
            dy = w.end_mm.y_mm - w.start_mm.y_mm
            length = math.hypot(dx, dy)
            if length < 1.0:
                continue
            ux, uy = dx / length, dy / length
            mx = (w.start_mm.x_mm + w.end_mm.x_mm) / 2.0
            my = (w.start_mm.y_mm + w.end_mm.y_mm) / 2.0
            elem.ObjectPlacement = _make_local_placement(ifc, None, mx, my, base_z, dir_x=(ux, uy, 0.0))
            elem.Representation = _rect_extruded_rep(ifc, body_ctx, length, w.thickness_mm, height)
        storey = storey_by_name.get(w.base_level, default_storey)
        ifcopenshell.api.run("spatial.assign_container", ifc, relating_structure=storey, products=[elem])
        _attach_pset(ifc, elem, {"BusinessId": w.business_id, "Code": w.code, "Material": w.material})
        counts["walls"] += 1

    # Slabs
    for slb in safe.slabs:
        if len(slb.boundary_mm) < 3:
            continue
        ref_z = level_elev_map.get(slb.reference_level, 0.0) + float(slb.z_offset_mm)

        def _closed_poly_2d(pts: list[tuple[float, float]]) -> Any:
            ring = list(pts)
            if ring[0] != ring[-1]:
                ring.append(ring[0])
            return ifc.create_entity(
                "IfcPolyline",
                Points=[ifc.create_entity("IfcCartesianPoint", Coordinates=pt) for pt in ring],
            )

        placement = _make_local_placement(ifc, None, 0.0, 0.0, ref_z)
        outer_pts = [(float(p.x_mm), float(p.y_mm)) for p in slb.boundary_mm]
        inner_loops = [
            [(float(p.x_mm), float(p.y_mm)) for p in loop]
            for loop in slb.opening_loops_mm
            if len(loop) >= 3
        ]

        if slb.slope_start_mm is not None and slb.slope_end_mm is not None and slb.slope_ratio is not None:
            sx, sy = float(slb.slope_start_mm.x_mm), float(slb.slope_start_mm.y_mm)
            ex, ey = float(slb.slope_end_mm.x_mm), float(slb.slope_end_mm.y_mm)
            s_dx, s_dy = ex - sx, ey - sy
            s_len = math.hypot(s_dx, s_dy)
            if s_len > 1.0 and abs(float(slb.slope_ratio)) > 1e-6:
                ux, uy = s_dx / s_len, s_dy / s_len
                slope = float(slb.slope_ratio)
                vx = math.sqrt(1.0 + slope * slope)
                dir_x_3d = (ux / vx, uy / vx, slope / vx)
                local_y = (-uy, ux, 0.0)
                axis_z_3d = (
                    dir_x_3d[1] * local_y[2] - dir_x_3d[2] * local_y[1],
                    dir_x_3d[2] * local_y[0] - dir_x_3d[0] * local_y[2],
                    dir_x_3d[0] * local_y[1] - dir_x_3d[1] * local_y[0],
                )
                placement = _make_local_placement(ifc, None, sx, sy, ref_z, dir_x=dir_x_3d, axis_z=axis_z_3d)
                outer_pts = [(((x - sx) * ux + (y - sy) * uy) * vx, (x - sx) * (-uy) + (y - sy) * ux) for x, y in outer_pts]
                inner_loops = [
                    [(((x - sx) * ux + (y - sy) * uy) * vx, (x - sx) * (-uy) + (y - sy) * ux) for x, y in loop]
                    for loop in inner_loops
                ]

        curve = _closed_poly_2d(outer_pts)
        if inner_loops:
            profile = ifc.create_entity(
                "IfcArbitraryProfileDefWithVoids",
                ProfileType="AREA",
                OuterCurve=curve,
                InnerCurves=[_closed_poly_2d(lp) for lp in inner_loops],
            )
        else:
            profile = ifc.create_entity("IfcArbitraryClosedProfileDef", ProfileType="AREA", OuterCurve=curve)

        solid = ifc.create_entity(
            "IfcExtrudedAreaSolid",
            SweptArea=profile,
            Position=_make_axis_placement(ifc, 0.0, 0.0, 0.0),
            ExtrudedDirection=ifc.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, -1.0)),
            Depth=max(10.0, float(slb.thickness_mm)),
        )
        shape = ifc.create_entity(
            "IfcShapeRepresentation",
            ContextOfItems=body_ctx,
            RepresentationIdentifier="Body",
            RepresentationType="SweptSolid",
            Items=[solid],
        )
        elem = ifcopenshell.api.run("root.create_entity", ifc, ifc_class="IfcSlab", name=slb.code)
        elem.Tag = slb.business_id
        elem.ObjectPlacement = placement
        elem.Representation = ifc.create_entity("IfcProductDefinitionShape", Representations=[shape])
        storey = storey_by_name.get(slb.reference_level, default_storey)
        ifcopenshell.api.run("spatial.assign_container", ifc, relating_structure=storey, products=[elem])
        _attach_pset(ifc, elem, {"BusinessId": slb.business_id, "Code": slb.code, "Material": slb.material})
        counts["slabs"] += 1

    # Isolated Footings
    for fnd in safe.foundations:
        base_z = level_elev_map.get(fnd.level_name, 0.0) + float(fnd.elevation_offset_mm)
        ang = math.radians(fnd.rotation_deg)
        elem = ifcopenshell.api.run("root.create_entity", ifc, ifc_class="IfcFooting", name=fnd.code)
        elem.Tag = fnd.business_id
        elem.ObjectPlacement = _make_local_placement(
            ifc,
            None,
            fnd.center_mm.x_mm,
            fnd.center_mm.y_mm,
            base_z,
            dir_x=(math.cos(ang), math.sin(ang), 0.0),
        )
        elem.Representation = _rect_extruded_rep(
            ifc,
            body_ctx,
            fnd.width_mm,
            fnd.length_mm,
            fnd.thickness_mm,
            extrude_dir=(0.0, 0.0, -1.0),
        )
        storey = storey_by_name.get(fnd.level_name, default_storey)
        ifcopenshell.api.run("spatial.assign_container", ifc, relating_structure=storey, products=[elem])
        _attach_pset(ifc, elem, {"BusinessId": fnd.business_id, "Code": fnd.code, "Material": fnd.material})
        counts["foundations"] += 1

    # Stair Flights
    for st in safe.stairs:
        dx = st.end_mm.x_mm - st.start_mm.x_mm
        dy = st.end_mm.y_mm - st.start_mm.y_mm
        run_len = math.hypot(dx, dy)
        if run_len < 100.0 or st.rise_mm < 50.0:
            continue
        base_z = level_elev_map.get(st.base_level, 0.0) + float(st.base_offset_mm)
        ux, uy = dx / run_len, dy / run_len
        n_steps = max(2, min(24, int(st.step_count)))
        tread = run_len / n_steps
        riser = float(st.rise_mm) / n_steps
        slope_angle = math.atan2(float(st.rise_mm), run_len)
        waist_v = float(st.waist_thickness_mm) / max(0.3, math.cos(slope_angle))
        pts_prof = [(0.0, 0.0)]
        for i in range(n_steps):
            pts_prof.append((i * tread, (i + 1) * riser))
            pts_prof.append(((i + 1) * tread, (i + 1) * riser))
        pts_prof.append((run_len, float(st.rise_mm) - waist_v))
        pts_prof.append((0.0, -waist_v))
        pts_prof.append((0.0, 0.0))
        curve = ifc.create_entity("IfcPolyline", Points=[ifc.create_entity("IfcCartesianPoint", Coordinates=pt) for pt in pts_prof])
        profile = ifc.create_entity("IfcArbitraryClosedProfileDef", ProfileType="AREA", OuterCurve=curve)
        side_x, side_y = -uy, ux
        half_w = float(st.width_mm) / 2.0
        ox = st.start_mm.x_mm - side_x * half_w
        oy = st.start_mm.y_mm - side_y * half_w
        placement = _make_local_placement(ifc, None, ox, oy, base_z, dir_x=(ux, uy, 0.0), axis_z=(side_x, side_y, 0.0))
        solid = ifc.create_entity(
            "IfcExtrudedAreaSolid",
            SweptArea=profile,
            Position=_make_axis_placement(ifc, 0.0, 0.0, 0.0),
            ExtrudedDirection=ifc.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
            Depth=max(100.0, float(st.width_mm)),
        )
        shape = ifc.create_entity("IfcShapeRepresentation", ContextOfItems=body_ctx, RepresentationIdentifier="Body", RepresentationType="SweptSolid", Items=[solid])
        elem = ifcopenshell.api.run("root.create_entity", ifc, ifc_class="IfcStairFlight", name=st.code)
        elem.Tag = st.business_id
        elem.NumberOfRisers = n_steps
        elem.NumberOfTreads = n_steps
        elem.RiserHeight = riser
        elem.TreadLength = tread
        elem.ObjectPlacement = placement
        elem.Representation = ifc.create_entity("IfcProductDefinitionShape", Representations=[shape])
        storey = storey_by_name.get(st.base_level, default_storey)
        ifcopenshell.api.run("spatial.assign_container", ifc, relating_structure=storey, products=[elem])
        _attach_pset(ifc, elem, {"BusinessId": st.business_id, "Code": st.code, "Material": st.material})
        counts["stairs"] += 1

    # Railings
    for rl in safe.railings:
        if len(rl.points_3d_mm) < 2:
            continue
        items: list[Any] = []
        h_mm = float(rl.height_mm)
        for i in range(len(rl.points_3d_mm) - 1):
            p0, p1 = rl.points_3d_mm[i], rl.points_3d_mm[i + 1]
            dx, dy, dz = p1.x_mm - p0.x_mm, p1.y_mm - p0.y_mm, p1.z_mm - p0.z_mm
            seg_len = math.sqrt(dx * dx + dy * dy + dz * dz)
            if seg_len < 20.0:
                continue
            ux, uy, uz = dx / seg_len, dy / seg_len, dz / seg_len
            horiz = math.hypot(dx, dy) or 1.0
            side = (-dy / horiz, dx / horiz, 0.0)
            local_z = (
                side[1] * uz - side[2] * uy,
                side[2] * ux - side[0] * uz,
                side[0] * uy - side[1] * ux,
            )
            rect = ifc.create_entity("IfcRectangleProfileDef", ProfileType="AREA", XDim=48.0, YDim=48.0)
            pos = _make_axis_placement(ifc, p0.x_mm, p0.y_mm, p0.z_mm + h_mm, dir_x=side, axis_z=(ux, uy, uz))
            items.append(
                ifc.create_entity(
                    "IfcExtrudedAreaSolid",
                    SweptArea=rect,
                    Position=pos,
                    ExtrudedDirection=ifc.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
                    Depth=seg_len,
                )
            )
        if not items:
            continue
        shape = ifc.create_entity("IfcShapeRepresentation", ContextOfItems=body_ctx, RepresentationIdentifier="Body", RepresentationType="SweptSolid", Items=items)
        elem = ifcopenshell.api.run("root.create_entity", ifc, ifc_class="IfcRailing", name=rl.code)
        elem.Tag = rl.business_id
        elem.ObjectPlacement = _make_local_placement(ifc, None, 0.0, 0.0, 0.0)
        elem.Representation = ifc.create_entity("IfcProductDefinitionShape", Representations=[shape])
        ifcopenshell.api.run("spatial.assign_container", ifc, relating_structure=default_storey, products=[elem])
        _attach_pset(ifc, elem, {"BusinessId": rl.business_id, "Code": rl.code, "Material": rl.material})
        counts["railings"] += 1

    # Process Equipments
    def _ifc_ortho_pair(vec: tuple[float, float, float]) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
        vx, vy, vz = vec
        vlen = math.sqrt(vx * vx + vy * vy + vz * vz) or 1.0
        ax, ay, az = vx / vlen, vy / vlen, vz / vlen
        ref = (1.0, 0.0, 0.0) if abs(az) > 0.9 else (0.0, 0.0, 1.0)
        sx = ref[1] * az - ref[2] * ay
        sy = ref[2] * ax - ref[0] * az
        sz = ref[0] * ay - ref[1] * ax
        slen = math.sqrt(sx * sx + sy * sy + sz * sz) or 1.0
        return (sx / slen, sy / slen, sz / slen), (ax, ay, az)

    for eq in safe.equipments:
        eq_items: list[Any] = []
        for prim in eq.primitives:
            if prim.shape == "box" and prim.center_mm is not None:
                sx = max(6.0, float(prim.size_x_mm or 100.0))
                sy = max(6.0, float(prim.size_y_mm or 100.0))
                sz = max(6.0, float(prim.size_z_mm or 100.0))
                yaw = math.radians(float(prim.yaw_deg or 0.0))
                pitch = math.radians(float(prim.pitch_deg or 0.0))
                cy, sy_ = math.cos(yaw), math.sin(yaw)
                cp, sp = math.cos(pitch), math.sin(pitch)
                dir_x = (cy * cp, sy_ * cp, -sp)
                axis_z = (cy * sp, sy_ * sp, cp)
                ux, uy, uz = axis_z
                cx0 = float(prim.center_mm.x_mm) - 0.5 * sz * ux
                cy0 = float(prim.center_mm.y_mm) - 0.5 * sz * uy
                cz0 = float(prim.center_mm.z_mm) - 0.5 * sz * uz
                rect = ifc.create_entity("IfcRectangleProfileDef", ProfileType="AREA", XDim=sx, YDim=sy)
                pos = _make_axis_placement(ifc, cx0, cy0, cz0, dir_x=dir_x, axis_z=axis_z)
                eq_items.append(
                    ifc.create_entity(
                        "IfcExtrudedAreaSolid",
                        SweptArea=rect,
                        Position=pos,
                        ExtrudedDirection=ifc.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
                        Depth=sz,
                    )
                )
            elif prim.shape in ("cylinder", "frustum") and prim.start_mm is not None and prim.end_mm is not None:
                dx = float(prim.end_mm.x_mm) - float(prim.start_mm.x_mm)
                dy = float(prim.end_mm.y_mm) - float(prim.start_mm.y_mm)
                dz = float(prim.end_mm.z_mm) - float(prim.start_mm.z_mm)
                seg_len = math.sqrt(dx * dx + dy * dy + dz * dz)
                if seg_len < 5.0:
                    continue
                r0 = max(5.0, float(prim.radius_mm or 50.0))
                r1 = max(5.0, float(prim.radius_end_mm if prim.radius_end_mm is not None else r0))
                dir_x, axis_z = _ifc_ortho_pair((dx, dy, dz))
                if prim.shape == "cylinder" or abs(r1 - r0) < 2.0:
                    circ = ifc.create_entity("IfcCircleProfileDef", ProfileType="AREA", Radius=0.5 * (r0 + r1))
                    pos = _make_axis_placement(ifc, float(prim.start_mm.x_mm), float(prim.start_mm.y_mm), float(prim.start_mm.z_mm), dir_x=dir_x, axis_z=axis_z)
                    eq_items.append(
                        ifc.create_entity(
                            "IfcExtrudedAreaSolid",
                            SweptArea=circ,
                            Position=pos,
                            ExtrudedDirection=ifc.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
                            Depth=seg_len,
                        )
                    )
                else:
                    steps = 6
                    step_len = seg_len / steps
                    ux, uy, uz = axis_z
                    for k in range(steps):
                        rk = r0 + (r1 - r0) * ((k + 0.5) / steps)
                        px = float(prim.start_mm.x_mm) + ux * (k * step_len)
                        py = float(prim.start_mm.y_mm) + uy * (k * step_len)
                        pz = float(prim.start_mm.z_mm) + uz * (k * step_len)
                        circ = ifc.create_entity("IfcCircleProfileDef", ProfileType="AREA", Radius=rk)
                        pos = _make_axis_placement(ifc, px, py, pz, dir_x=dir_x, axis_z=axis_z)
                        eq_items.append(
                            ifc.create_entity(
                                "IfcExtrudedAreaSolid",
                                SweptArea=circ,
                                Position=pos,
                                ExtrudedDirection=ifc.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
                                Depth=step_len,
                            )
                        )
            elif prim.shape == "dome" and prim.center_mm is not None:
                r0 = max(10.0, float(prim.radius_mm or 100.0))
                h0 = max(10.0, float(prim.height_mm or 100.0))
                az = 1.0 if float(prim.axis_z) >= 0.0 else -1.0
                cx, cy, cz = float(prim.center_mm.x_mm), float(prim.center_mm.y_mm), float(prim.center_mm.z_mm)
                slices = 6
                for k in range(slices):
                    t0 = (k / slices) * (0.5 * math.pi)
                    t1 = ((k + 1) / slices) * (0.5 * math.pi)
                    rk = max(10.0, r0 * math.cos(0.5 * (t0 + t1)))
                    z_a = cz + az * h0 * math.sin(t0)
                    z_b = cz + az * h0 * math.sin(t1)
                    dz_k = max(5.0, abs(z_b - z_a))
                    z_base = min(z_a, z_b)
                    circ = ifc.create_entity("IfcCircleProfileDef", ProfileType="AREA", Radius=rk)
                    pos = _make_axis_placement(ifc, cx, cy, z_base)
                    eq_items.append(
                        ifc.create_entity(
                            "IfcExtrudedAreaSolid",
                            SweptArea=circ,
                            Position=pos,
                            ExtrudedDirection=ifc.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
                            Depth=dz_k,
                        )
                    )
            elif prim.shape == "prism_extrusion" and len(prim.base_points_mm) >= 3 and prim.z_bottom_mm is not None and prim.z_top_mm is not None:
                h_mm = max(10.0, float(prim.z_top_mm) - float(prim.z_bottom_mm))
                pts = [(float(p.x_mm), float(p.y_mm)) for p in prim.base_points_mm]
                if pts[0] != pts[-1]:
                    pts.append(pts[0])
                curve = ifc.create_entity("IfcPolyline", Points=[ifc.create_entity("IfcCartesianPoint", Coordinates=pt) for pt in pts])
                profile = ifc.create_entity("IfcArbitraryClosedProfileDef", ProfileType="AREA", OuterCurve=curve)
                eq_items.append(
                    ifc.create_entity(
                        "IfcExtrudedAreaSolid",
                        SweptArea=profile,
                        Position=_make_axis_placement(ifc, 0.0, 0.0, float(prim.z_bottom_mm)),
                        ExtrudedDirection=ifc.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
                        Depth=h_mm,
                    )
                )
            elif prim.shape == "rect_frustum" and prim.start_mm is not None and prim.end_mm is not None:
                p_bot, p_top = prim.start_mm, prim.end_mm
                bx, by = max(10.0, float(prim.size_x_mm or 100.0)), max(10.0, float(prim.size_y_mm or 100.0))
                tx = max(10.0, float(prim.top_size_x_mm if prim.top_size_x_mm is not None else bx))
                ty = max(10.0, float(prim.top_size_y_mm if prim.top_size_y_mm is not None else by))
                if p_top.z_mm < p_bot.z_mm:
                    p_bot, p_top = p_top, p_bot
                    bx, by, tx, ty = tx, ty, bx, by
                if float(p_top.z_mm) - float(p_bot.z_mm) < 5.0:
                    continue
                yaw = math.radians(float(prim.yaw_deg or 0.0))
                cyw, syw = math.cos(yaw), math.sin(yaw)

                def _rf_pts(cx_r: float, cy_r: float, cz_r: float, sx_r: float, sy_r: float):
                    hx_r, hy_r = 0.5 * sx_r, 0.5 * sy_r
                    out = []
                    for lx, ly in ((-hx_r, -hy_r), (hx_r, -hy_r), (hx_r, hy_r), (-hx_r, hy_r)):
                        wx = cx_r + lx * cyw - ly * syw
                        wy = cy_r + lx * syw + ly * cyw
                        out.append(ifc.create_entity("IfcCartesianPoint", Coordinates=(wx, wy, cz_r)))
                    return out

                b_pts = _rf_pts(float(p_bot.x_mm), float(p_bot.y_mm), float(p_bot.z_mm), bx, by)
                t_pts = _rf_pts(float(p_top.x_mm), float(p_top.y_mm), float(p_top.z_mm), tx, ty)
                face_loops = [
                    [b_pts[0], b_pts[3], b_pts[2], b_pts[1]],
                    [t_pts[0], t_pts[1], t_pts[2], t_pts[3]],
                    [b_pts[0], b_pts[1], t_pts[1], t_pts[0]],
                    [b_pts[1], b_pts[2], t_pts[2], t_pts[1]],
                    [b_pts[2], b_pts[3], t_pts[3], t_pts[2]],
                    [b_pts[3], b_pts[0], t_pts[0], t_pts[3]],
                ]
                faces = [
                    ifc.create_entity(
                        "IfcFace",
                        Bounds=[ifc.create_entity("IfcFaceOuterBound", Bound=ifc.create_entity("IfcPolyLoop", Polygon=lp), Orientation=True)],
                    )
                    for lp in face_loops
                ]
                eq_items.append(ifc.create_entity("IfcFacetedBrep", Outer=ifc.create_entity("IfcClosedShell", CfsFaces=faces)))
            elif prim.shape == "pipe_sweep" and len(prim.path_points_mm) >= 2:
                r_sw = max(5.0, float(prim.radius_mm or 30.0))
                pts_raw = [(float(pt.x_mm), float(pt.y_mm), float(pt.z_mm)) for pt in prim.path_points_mm]
                pts_clean: list[tuple[float, float, float]] = [pts_raw[0]]
                for pt in pts_raw[1:]:
                    if math.dist(pt, pts_clean[-1]) >= 4.0:
                        pts_clean.append(pt)
                if len(pts_clean) < 2:
                    continue
                bend_r = max(r_sw * 1.15, float(prim.bend_radius_mm or r_sw * 2.8))
                poly_pts: list[tuple[float, float, float]] = [pts_clean[0]]
                for i in range(1, len(pts_clean) - 1):
                    pa, pb, pc = pts_clean[i - 1], pts_clean[i], pts_clean[i + 1]
                    la, lc = math.dist(pa, pb), math.dist(pb, pc)
                    rb = min(bend_r, 0.42 * la, 0.42 * lc)
                    if rb < 4.0:
                        poly_pts.append(pb)
                        continue
                    va = ((pa[0] - pb[0]) / la, (pa[1] - pb[1]) / la, (pa[2] - pb[2]) / la)
                    vc = ((pc[0] - pb[0]) / lc, (pc[1] - pb[1]) / lc, (pc[2] - pb[2]) / lc)
                    dot = max(-1.0, min(1.0, va[0] * vc[0] + va[1] * vc[1] + va[2] * vc[2]))
                    if abs(dot) > 0.998:
                        poly_pts.append(pb)
                        continue
                    pin = (pb[0] + va[0] * rb, pb[1] + va[1] * rb, pb[2] + va[2] * rb)
                    pout = (pb[0] + vc[0] * rb, pb[1] + vc[1] * rb, pb[2] + vc[2] * rb)
                    for step_k in range(5):
                        t = step_k / 4.0
                        om = 1.0 - t
                        poly_pts.append((
                            om * om * pin[0] + 2.0 * om * t * pb[0] + t * t * pout[0],
                            om * om * pin[1] + 2.0 * om * t * pb[1] + t * t * pout[1],
                            om * om * pin[2] + 2.0 * om * t * pb[2] + t * t * pout[2],
                        ))
                poly_pts.append(pts_clean[-1])
                for seg_i in range(len(poly_pts) - 1):
                    p0_s, p1_s = poly_pts[seg_i], poly_pts[seg_i + 1]
                    sdx, sdy, sdz = p1_s[0] - p0_s[0], p1_s[1] - p0_s[1], p1_s[2] - p0_s[2]
                    slen = math.sqrt(sdx * sdx + sdy * sdy + sdz * sdz)
                    if slen < 4.0:
                        continue
                    dir_x, axis_z = _ifc_ortho_pair((sdx, sdy, sdz))
                    circ = ifc.create_entity("IfcCircleProfileDef", ProfileType="AREA", Radius=r_sw)
                    pos = _make_axis_placement(ifc, p0_s[0], p0_s[1], p0_s[2], dir_x=dir_x, axis_z=axis_z)
                    eq_items.append(
                        ifc.create_entity(
                            "IfcExtrudedAreaSolid",
                            SweptArea=circ,
                            Position=pos,
                            ExtrudedDirection=ifc.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
                            Depth=slen,
                        )
                    )
        for noz in eq.nozzles:
            nx, ny, nz_d = noz.direction
            nlen = math.sqrt(nx * nx + ny * ny + nz_d * nz_d) or 1.0
            ux, uy, uz = nx / nlen, ny / nlen, nz_d / nlen
            stub_len = max(30.0, float(noz.length_mm or 180.0))
            r_pipe = max(15.0, float(noz.dn_mm) * 0.5)
            r_flange = r_pipe + max(25.0, float(noz.dn_mm) * 0.22)
            dir_x, axis_z = _ifc_ortho_pair((ux, uy, uz))
            # Stub cylinder
            sx0 = float(noz.position_mm.x_mm) - ux * stub_len
            sy0 = float(noz.position_mm.y_mm) - uy * stub_len
            sz0 = float(noz.position_mm.z_mm) - uz * stub_len
            circ_p = ifc.create_entity("IfcCircleProfileDef", ProfileType="AREA", Radius=r_pipe)
            eq_items.append(
                ifc.create_entity(
                    "IfcExtrudedAreaSolid",
                    SweptArea=circ_p,
                    Position=_make_axis_placement(ifc, sx0, sy0, sz0, dir_x=dir_x, axis_z=axis_z),
                    ExtrudedDirection=ifc.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
                    Depth=stub_len,
                )
            )
            # Flange collar
            fx0 = float(noz.position_mm.x_mm) - ux * 24.0
            fy0 = float(noz.position_mm.y_mm) - uy * 24.0
            fz0 = float(noz.position_mm.z_mm) - uz * 24.0
            circ_f = ifc.create_entity("IfcCircleProfileDef", ProfileType="AREA", Radius=r_flange)
            eq_items.append(
                ifc.create_entity(
                    "IfcExtrudedAreaSolid",
                    SweptArea=circ_f,
                    Position=_make_axis_placement(ifc, fx0, fy0, fz0, dir_x=dir_x, axis_z=axis_z),
                    ExtrudedDirection=ifc.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
                    Depth=24.0,
                )
            )
        if not eq_items:
            continue
        ifc_cls = {
            "pump": "IfcPump",
            "fan": "IfcFan",
            "cooler": "IfcHeatExchanger",
            "vessel": "IfcTank",
            "reactor_mixer": "IfcTank",
            "hopper": "IfcTank",
            "scrubber": "IfcTank",
        }.get(eq.equipment_type, "IfcUnitaryEquipment")
        shape = ifc.create_entity("IfcShapeRepresentation", ContextOfItems=body_ctx, RepresentationIdentifier="Body", RepresentationType="SweptSolid", Items=eq_items)
        elem = ifcopenshell.api.run("root.create_entity", ifc, ifc_class=ifc_cls, name=f"{eq.code} {eq.name}")
        elem.Tag = eq.business_id
        elem.ObjectType = eq.equipment_type
        elem.ObjectPlacement = _make_local_placement(ifc, None, 0.0, 0.0, 0.0)
        elem.Representation = ifc.create_entity("IfcProductDefinitionShape", Representations=[shape])
        ifcopenshell.api.run("spatial.assign_container", ifc, relating_structure=default_storey, products=[elem])
        _attach_pset(
            ifc,
            elem,
            {
                "BusinessId": eq.business_id,
                "Code": eq.code,
                "Name": eq.name,
                "EquipmentType": eq.equipment_type,
                "Zone": eq.zone,
                "Spec": eq.spec,
                "Material": eq.material,
                "ConnectedPipes": ",".join(sorted({n.connected_pipe for n in eq.nozzles if n.connected_pipe})),
            },
        )
        counts["equipments"] += 1

    ifc.write(str(out_path))
    return {
        "status": "success",
        "file_path": str(out_path),
        "file_size_bytes": out_path.stat().st_size if out_path.exists() else 0,
        "schema": "IFC4",
        "counts": counts,
    }
