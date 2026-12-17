from __future__ import annotations

import json
import struct
import zlib
from collections import defaultdict
from pathlib import Path
from typing import Any


def _decompress_nwd_section(data: bytes, start: int, size: int) -> bytes:
    """Decompress a zlib-compressed Navisworks NWD stream section."""
    raw = data[start : start + size]
    q = 4 if raw[:2] not in (b"\x78\x9c", b"\x78\xda", b"\x78\x01") else 0
    out = bytearray()
    while q < len(raw):
        if raw[q : q + 2] not in (b"\x78\x9c", b"\x78\xda", b"\x78\x01"):
            break
        obj = zlib.decompressobj()
        out.extend(obj.decompress(raw[q:]))
        q += len(raw[q:]) - len(obj.unused_data)
    return bytes(out)


def _parse_nwd_toc(data: bytes) -> dict[str, tuple[int, int, int]]:
    """Locate NWD stream sections from the trailing lichunk-008 TOC."""
    lz_pos = data.rfind(b"lizlib")
    if lz_pos == -1:
        raise ValueError("Invalid NWD binary: missing lizlib TOC signature.")
    toc = b""
    for off in range(lz_pos, len(data) - 2):
        if data[off : off + 2] in (b"\x78\x9c", b"\x78\xda"):
            toc = zlib.decompress(data[off:])
            break
    if not toc:
        raise ValueError("Invalid NWD binary: unable to decompress TOC.")

    sections: dict[str, tuple[int, int, int]] = {}
    for target in (
        r"cache\LcOpNwdGeometry",
        r"cache\LcOpNwdLogicalHierarchy",
        r"cache\LcOpNwdFragments",
    ):
        needle = struct.pack("<I", len(target)) + target.encode("ascii")
        pos = toc.find(needle)
        if pos == -1:
            raise ValueError(f"NWD section not found in TOC: {target}")
        aligned = pos + 4 + ((len(target) + 3) & ~3)
        flags, sec_off, sec_sz, _, _ = struct.unpack_from("<IQQII", toc, aligned)
        sections[target] = (flags, sec_off, sec_sz)
    return sections


def _decode_idx_stream(buf: bytes, off: int, target_len: int) -> tuple[list[int] | None, int]:
    """Decode Navisworks delta/back-reference vertex index stream."""
    out: list[int] = []
    next_v = 0
    i = off
    n = len(buf)
    while len(out) < target_len and i < n:
        b = buf[i]
        i += 1
        if b < 0x40:
            for _ in range(b + 1):
                out.append(next_v)
                next_v += 1
        elif b < 0x80:
            k = b - 0x40
            if k == 0 or k > len(out):
                return None, i
            out.append(out[-k])
        elif b == 0x80:
            if not out:
                return None, i
            out.append(out[-1])
        elif 0xE0 <= b < 0xF0:
            if i >= n:
                return None, i
            k = ((b & 0x0F) << 8) | buf[i]
            i += 1
            if k == 0 or k > len(out):
                return None, i
            out.append(out[-k])
        elif b == 0xF0:
            if i + 2 > n:
                return None, i
            out.append(struct.unpack_from("<H", buf, i)[0])
            i += 2
        else:
            return None, i
    return (out, i) if len(out) == target_len else (None, i)


def _decode_bits_msb(buf: bytes, off: int, count: int, width: int) -> list[int]:
    """Decode MSB-first bit-packed integers across little-endian uint32 words."""
    vals: list[int] = []
    bitpos = 0
    for _ in range(count):
        v = 0
        for b in range(width):
            word = struct.unpack_from("<I", buf, off + ((bitpos + b) // 32) * 4)[0]
            v = (v << 1) | ((word >> (31 - ((bitpos + b) % 32))) & 1)
        vals.append(v)
        bitpos += width
    return vals


def _build_geometry_table(geom: bytes) -> list[tuple[int, int, int]]:
    """Reconstruct NWD Geometry record offsets from the trailing size array."""
    tot = 0
    g_len = len(geom)
    rec_count = 0
    for k in range(1, min(20000, g_len // 4)):
        val = struct.unpack_from("<I", geom, g_len - k * 4)[0]
        tot += val
        tbl_off = g_len - k * 4
        if tot < tbl_off and (tbl_off - tot) <= 2048:
            if struct.unpack_from("<I", geom, tot)[0] == k:
                rec_count = k
                break
    if rec_count == 0:
        raise ValueError("Unable to locate NWD Geometry record size table.")

    tbl_off = g_len - rec_count * 4
    sizes = struct.unpack_from(f"<{rec_count}I", geom, tbl_off)
    offs: list[tuple[int, int, int]] = []
    cur = 0
    for sz in sizes:
        _, cid = struct.unpack_from("<2I", geom, cur)
        offs.append((cur, sz, cid))
        cur += sz
    return offs


def _decode_type94_mesh(
    geom: bytes, off: int, sz: int
) -> tuple[list[tuple[float, float, float]], list[int]] | None:
    """Decode a Type-94 NWD BRep/faceted solid into unique vertices and triangle indices."""
    end = off + sz
    nv, nf = struct.unpack_from("<2I", geom, off + 16)
    if nf < 9:
        return None
    fs = struct.unpack_from(f"<{nf}f", geom, off + 24)
    pts = [(fs[k], fs[k + 1], fs[k + 2]) for k in range(0, nf, 3)]
    n_pts = len(pts)

    nxt = off + 24 + nf * 4
    nh = geom.find(struct.pack("<2I", 102, 100), nxt, end)
    if nh == -1:
        return None

    if nv == n_pts and geom[nxt : nxt + 4] == b"\x00\x00\x00\x00":
        c_idx = list(range(nv))
    else:
        c_idx, _ = _decode_idx_stream(geom, nxt, nv)
        if c_idx is None:
            return None

    sv: list[int] | None = None
    s_idx: list[int] | None = None
    for soff in range(nh + 16, end - 12, 4):
        n_s, bw, n_s2 = struct.unpack_from("<3I", geom, soff)
        if n_s > 0 and n_s == n_s2 and 1 <= bw <= 20:
            nwords = (n_s * bw + 31) // 32
            after = soff + 12 + nwords * 4
            if after + 4 <= end:
                cand_sv = _decode_bits_msb(geom, soff + 12, n_s, bw)
                tot = sum(cand_sv)
                nu = struct.unpack_from("<I", geom, after)[0]
                if nu == 0 and tot == nv and end - after <= 12:
                    sv, s_idx = cand_sv, list(range(nv))
                    break
                if nu == tot and tot > 0:
                    cand_si, epos = _decode_idx_stream(geom, after + 4, tot)
                    if cand_si is not None and max(cand_si) < nv and end - epos <= 16:
                        sv, s_idx = cand_sv, cand_si
                        break
    if sv is None or s_idx is None:
        return None

    tris: list[int] = []
    k = 0
    for strip_len in sv:
        if strip_len >= 3:
            for j in range(strip_len - 2):
                i0 = c_idx[s_idx[k + j]]
                i1 = c_idx[s_idx[k + j + 1]]
                i2 = c_idx[s_idx[k + j + 2]]
                if i0 == i1 or i1 == i2 or i0 == i2:
                    continue
                if i0 >= n_pts or i1 >= n_pts or i2 >= n_pts:
                    continue
                if j % 2 == 0:
                    tris.extend((i0, i1, i2))
                else:
                    tris.extend((i1, i0, i2))
        k += strip_len

    if not tris:
        return None
    return pts, tris


def _parse_hierarchy_layers(hier: bytes) -> list[str]:
    """Build 1-based DFS node-index -> layer-name lookup from LcOpNwdLogicalHierarchy."""
    node_layers: list[str] = []
    cur_layer = ""
    exp_oid = 100
    p = 4
    h_len = len(hier)
    while p < h_len - 8:
        oid, cid = struct.unpack_from("<2I", hier, p)
        if oid == exp_oid and 1 <= cid <= 250:
            if cid == 53:
                slen = struct.unpack_from("<I", hier, p + 8)[0]
                if 0 < slen <= 120 and p + 12 + slen <= h_len:
                    try:
                        nm = hier[p + 12 : p + 12 + slen].decode("utf-8")
                        if nm:
                            cur_layer = nm
                    except Exception:
                        pass
                node_layers.append(cur_layer)
            elif cid == 22:
                node_layers.append(cur_layer)
            exp_oid += 1
            p += 8
            continue
        p += 4
    return node_layers


def _rgb_to_hex(r: float, g: float, b: float) -> str:
    ri = max(0, min(255, int(round(r * 255.0))))
    gi = max(0, min(255, int(round(g * 255.0))))
    bi = max(0, min(255, int(round(b * 255.0))))
    return f"#{ri:02x}{gi:02x}{bi:02x}"


def _qrot(v: tuple[float, float, float], qx: float, qy: float, qz: float, qw: float) -> tuple[float, float, float]:
    vx, vy, vz = v
    cx = qy * vz - qz * vy + qw * vx
    cy = qz * vx - qx * vz + qw * vy
    cz = qx * vy - qy * vx + qw * vz
    return (
        vx + 2.0 * (qy * cz - qz * cy),
        vy + 2.0 * (qz * cx - qx * cz),
        vz + 2.0 * (qx * cy - qy * cx),
    )


def extract_nwd_piping_mesh(
    nwd_path: Path,
    output_dir: Path,
    *,
    max_verts_per_batch: int = 60000,
) -> dict[str, Any]:
    """Extract non-Arch 3D piping and equipment meshes with original NWD RGB colors.

    Writes `nwd_piping_mesh.bin` (float32 positions + uint16 indices) and
    `nwd_piping_meta.json` into `output_dir`, ready for direct Three.js WebGL loading.
    """
    data = nwd_path.read_bytes()
    sections = _parse_nwd_toc(data)
    geom = _decompress_nwd_section(data, *sections[r"cache\LcOpNwdGeometry"][1:])
    hier = _decompress_nwd_section(data, *sections[r"cache\LcOpNwdLogicalHierarchy"][1:])
    frag = _decompress_nwd_section(data, *sections[r"cache\LcOpNwdFragments"][1:])

    geom_offs = _build_geometry_table(geom)
    node_layers = _parse_hierarchy_layers(hier)

    c93_offs: list[tuple[int, int]] = []
    q = 4
    f_len = len(frag)
    while q < f_len - 48:
        oid, cid = struct.unpack_from("<2I", frag, q)
        if cid == 93 and 100 <= oid <= 50000:
            bb = struct.unpack_from("<6f", frag, q + 8)
            if all(-1e7 < v < 1e7 for v in bb) and bb[0] <= bb[3] and bb[1] <= bb[4] and bb[2] <= bb[5]:
                c93_offs.append((q, oid))
                q += 60
                continue
        q += 4

    decoded_cache: dict[int, tuple[list[tuple[float, float, float]], list[int]] | None] = {}
    materials: dict[int, str] = {}
    grouped: dict[tuple[str, str, str], list[tuple[list[tuple[float, float, float]], list[int]]]] = defaultdict(list)

    excluded_arch = 0
    total_frags = 0
    prev_end = 4

    for i, (c93_off, c93_oid) in enumerate(c93_offs):
        if i + 1 < len(c93_offs):
            nxt_c93 = c93_offs[i + 1][0]
            end = c93_off + 40
            while end < nxt_c93:
                o2, c2 = struct.unpack_from("<2I", frag, end)
                if o2 == c93_oid + 1 and c2 == 13:
                    break
                end += 4
        else:
            end = f_len

        hdr = frag[prev_end:c93_off]
        nid = struct.unpack_from("<I", frag, prev_end + 32)[0]
        gid = struct.unpack_from("<I", frag, end - 4)[0]
        tx, ty, tz = struct.unpack_from("<3d", frag, end - 36)
        quat: tuple[float, float, float, float] | None = None

        frag_oid = struct.unpack_from("<I", frag, prev_end)[0]
        for ho in range(36, len(hdr) - 56, 4):
            _, ho_c = struct.unpack_from("<2I", hdr, ho)
            if ho_c == 54 and ho >= 12 and struct.unpack_from("<I", hdr, ho - 8)[0] == 55:
                mg_oid = struct.unpack_from("<I", hdr, ho - 12)[0]
                f6 = struct.unpack_from("<6f", hdr, ho + 8)
                rgb = f6[3:6] if sum(f6[3:6]) > 0.0 else f6[0:3]
                materials[mg_oid] = _rgb_to_hex(*rgb)
                break

        color_hex = "#cbd5e1"
        # Exact material resolution: inline cid==55/54 or trailing (1, ref_oid)
        resolved_color: str | None = None
        for ho in range(36, len(hdr) - 56, 4):
            if struct.unpack_from("<I", hdr, ho)[0] == 54 and ho >= 12 and struct.unpack_from("<I", hdr, ho - 8)[0] == 55:
                mg_oid = struct.unpack_from("<I", hdr, ho - 12)[0]
                resolved_color = materials.get(mg_oid)
                break
        if resolved_color is None and len(hdr) >= 8:
            ref_flag, ref_oid = struct.unpack_from("<2I", hdr, len(hdr) - 8)
            if ref_flag == 1:
                resolved_color = materials.get(ref_oid)
        if resolved_color is not None:
            color_hex = resolved_color

        if len(hdr) >= 60:
            sub_oid, sub_cid = struct.unpack_from("<2I", hdr, 36)
            if sub_oid == frag_oid + 1:
                if sub_cid == 14 and len(hdr) >= 68:
                    tx, ty, tz = struct.unpack_from("<3d", hdr, 44)
                elif sub_cid == 15 and len(hdr) >= 100:
                    tx, ty, tz = struct.unpack_from("<3d", hdr, 44)
                    qx, qy, qz, qw = struct.unpack_from("<4d", hdr, 68)
                    if abs(qw - 1.0) > 1e-6 or abs(qx) > 1e-6 or abs(qy) > 1e-6 or abs(qz) > 1e-6:
                        quat = (qx, qy, qz, qw)

        lyr = node_layers[nid - 1] if 1 <= nid <= len(node_layers) else ""
        prev_end = end

        if lyr.startswith("Arch_"):
            excluded_arch += 1
            continue
        if not lyr:
            continue
        if not (1 <= gid <= len(geom_offs)):
            continue

        g_off, g_sz, g_cid = geom_offs[gid - 1]
        if g_cid != 94:
            continue

        if gid not in decoded_cache:
            decoded_cache[gid] = _decode_type94_mesh(geom, g_off, g_sz)
        mesh_data = decoded_cache[gid]
        if mesh_data is None:
            continue

        pts, tris = mesh_data
        if quat is None:
            w_pts = [(round(px + tx, 2), round(py + ty, 2), round(pz + tz, 2)) for px, py, pz in pts]
        else:
            qx, qy, qz, qw = quat
            w_pts = []
            for pt in pts:
                rx, ry, rz = _qrot(pt, qx, qy, qz, qw)
                w_pts.append((round(rx + tx, 2), round(ry + ty, 2), round(rz + tz, 2)))

        cat = "equipment" if lyr.startswith("EQUIP") else ("support" if lyr == "0" else "piping")
        grouped[(lyr, cat, color_hex)].append((w_pts, tris))
        total_frags += 1

    output_dir.mkdir(parents=True, exist_ok=True)
    pos_buf = bytearray()
    idx_buf = bytearray()
    batches: list[dict[str, Any]] = []
    total_verts = 0
    total_tris = 0

    for (lyr, cat, color_hex), items in sorted(grouped.items()):
        cur_verts: list[float] = []
        cur_idx: list[int] = []
        cur_frags = 0
        min_x = min_y = min_z = 1e18
        max_x = max_y = max_z = -1e18

        def _flush_batch() -> None:
            nonlocal cur_verts, cur_idx, cur_frags, min_x, min_y, min_z, max_x, max_y, max_z, total_verts, total_tris
            if not cur_idx:
                return
            v_off_floats = len(pos_buf) // 4
            i_off_u16 = len(idx_buf) // 2
            v_count = len(cur_verts) // 3
            i_count = len(cur_idx)
            pos_buf.extend(struct.pack(f"<{len(cur_verts)}f", *cur_verts))
            idx_buf.extend(struct.pack(f"<{i_count}H", *cur_idx))
            batches.append(
                {
                    "layer": lyr,
                    "category": cat,
                    "color_hex": color_hex,
                    "frag_count": cur_frags,
                    "v_offset_floats": v_off_floats,
                    "v_count": v_count,
                    "i_offset_u16": i_off_u16,
                    "i_count": i_count,
                    "bbox_mm": [round(min_x, 1), round(min_y, 1), round(min_z, 1), round(max_x, 1), round(max_y, 1), round(max_z, 1)],
                }
            )
            total_verts += v_count
            total_tris += i_count // 3
            cur_verts = []
            cur_idx = []
            cur_frags = 0
            min_x = min_y = min_z = 1e18
            max_x = max_y = max_z = -1e18

        for w_pts, tris in items:
            nv_item = len(w_pts)
            if cur_verts and (len(cur_verts) // 3 + nv_item) > max_verts_per_batch:
                _flush_batch()
            base_v = len(cur_verts) // 3
            for wx, wy, wz in w_pts:
                cur_verts.extend((wx, wy, wz))
                if wx < min_x: min_x = wx
                if wy < min_y: min_y = wy
                if wz < min_z: min_z = wz
                if wx > max_x: max_x = wx
                if wy > max_y: max_y = wy
                if wz > max_z: max_z = wz
            for ti in tris:
                cur_idx.append(base_v + ti)
            cur_frags += 1
        _flush_batch()

    # Align position buffer to 4 bytes (already multiple of 12) and append uint16 indices
    pos_byte_length = len(pos_buf)
    if len(idx_buf) % 4 != 0:
        idx_buf.extend(b"\x00" * (4 - (len(idx_buf) % 4)))

    bin_path = output_dir / "nwd_piping_mesh.bin"
    bin_path.write_bytes(bytes(pos_buf) + bytes(idx_buf))

    meta = {
        "available": True,
        "source_file": nwd_path.name,
        "total_batches": len(batches),
        "total_fragments": total_frags,
        "total_vertices": total_verts,
        "total_triangles": total_tris,
        "excluded_arch_fragments": excluded_arch,
        "pos_byte_length": pos_byte_length,
        "idx_byte_offset": pos_byte_length,
        "bin_byte_length": pos_byte_length + len(idx_buf),
        "batches": batches,
    }
    meta_path = output_dir / "nwd_piping_meta.json"
    meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return meta
