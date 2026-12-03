# /// script
# requires-python = ">=3.12"
# dependencies = ["build123d==0.13.0", "trimesh==5.2.1"]
# ///
"""Generate the printable jaws, mounted STEP and checks against both original V1 beams."""

import argparse
import json
from pathlib import Path

import trimesh
from build123d import (
    Align,
    Axis,
    Box,
    Color,
    Compound,
    Cylinder,
    Pos,
    RectangleRounded,
    SlotOverall,
    export_step,
    export_stl,
    extrude,
    import_step,
)

ROOT = Path(__file__).resolve().parent
FRONT = 4.8
REAR = 4.8
WEB = 3.2
REAR_COUNTERBORE = 2.4
NUT_DEPTH = 2.9
LUG_DEPTH = 2.6
SIDE_BOLTS = (-24.5, 24.5)
EPS = 0.02


def block(x0, x1, y0, y1, z0, z1):
    return Pos(x0, y0, z0) * Box(x1 - x0, y1 - y0, z1 - z0, align=(Align.MIN,) * 3)


def bore(x, diameter, z0, z1):
    return Pos(x, 0, z0) * Cylinder(
        diameter / 2, z1 - z0, align=(Align.CENTER, Align.CENTER, Align.MIN)
    )


def front_jaw(gap, nut_width):
    # XY is the print bed. Z=0 is the flat surface against the camera foot.
    plate = extrude(RectangleRounded(88, 22, 3), amount=FRONT)
    key = Pos(0, 0, FRONT - EPS) * extrude(
        SlotOverall(38.8 - 2 * gap, 6.8 - 2 * gap), amount=LUG_DEPTH + EPS
    )
    key = key.cut(block(-6, 6, -5, 5, FRONT - 2 * EPS, FRONT + LUG_DEPTH + EPS))
    body = plate.fuse(*key.solids())
    cuts = [bore(0, 6.85, -EPS, FRONT + EPS)]
    for x in SIDE_BOLTS:
        cuts += [
            bore(x, 3.45, -EPS, FRONT + EPS),
            block(
                x - nut_width / 2,
                x + nut_width / 2,
                -nut_width / 2,
                nut_width / 2,
                -EPS,
                NUT_DEPTH,
            ),
        ]
    # Strap stands on edge in the front entry. The rear channels discharge
    # through the left/right ends with the jaws clamped against the frame.
    for side in (-1, 1):
        x = side * 37.5
        cuts.append(block(x - 1.75, x + 1.75, -3.1, 3.1, -EPS, FRONT + EPS))
        lo, hi = sorted((side * 36, side * 45))
        cuts.append(block(lo, hi, -3.1, 3.1, FRONT - 2.1, FRONT + EPS))
    return body.cut(*cuts).clean()


def back_jaw():
    base = extrude(RectangleRounded(12.4, 14.4, 2.2), amount=REAR)
    return base.cut(
        bore(0, 3.45, -EPS, REAR + EPS),
        bore(0, 6.6, REAR - REAR_COUNTERBORE, REAR + EPS),
    ).clean()


def place(part, x, y, z):
    return part.rotate(Axis.X, -90).translate((x, y, z))


def intersect_volume(first, second):
    both = first.intersect(second)
    return sum(piece.volume for piece in both.solids()) if both is not None else 0.0


def verify_frame(revision, front, back):
    name = f"FT412_Marco_Camara_Adafruit_{revision}"
    model = ROOT.parent / name / (name + ".step")
    # The authentic assembly contains two side legs and a single full-width bar.
    bars = [s for s in import_step(model).solids() if s.bounding_box().size.X > 230]
    assert len(bars) == 1
    beam = bars[0]
    bounds = beam.bounding_box()
    fy, cz = bounds.min.Y, bounds.min.Z + 12
    assert abs(bounds.size.Y - 34) < 0.001 and abs(bounds.size.Z - 24) < 0.001
    mounted = [
        place(front, 0, fy - FRONT, cz),
        *[place(back, x, fy + WEB, cz) for x in SIDE_BOLTS],
    ]
    checks = {}

    def free(label, part, obstacle=beam):
        v = intersect_volume(part, obstacle)
        checks[label] = round(v, 6)
        assert v < 0.001, (revision, label, v)

    for i, p in enumerate(mounted):
        free(f"jaw_{i}", p)
        # Front jaw enters from the camera side; back jaws enter through the
        # open back of the pocket before sliding to the front web.
        assembly_distance = 47 if i else -18
        for t in (0.15, 0.35, 0.6, 1):
            free(f"insertion_{i}_{t}", p.translate((0, t * assembly_distance, 0)))
    for i in (1, 2):
        free(f"jaws_0_{i}", mounted[0], mounted[i])
    free("jaws_1_2", mounted[1], mounted[2])
    for i, x in enumerate(SIDE_BOLTS):
        seat = fy + WEB + REAR - REAR_COUNTERBORE
        shank = place(bore(0, 3, -10, 0), x, seat, cz)
        head = place(bore(0, 5.7, 0, 1.65), x, seat, cz)
        for n, p in enumerate([beam, *mounted]):
            free(f"M3_shank_{i}_{n}", shank, p)
            free(f"M3_head_{i}_{n}", head, p)
        nut = place(
            block(-2.75, 2.75, -2.75, 2.75, NUT_DEPTH - 2.4, NUT_DEPTH),
            x,
            fy - FRONT,
            cz,
        )
        free(f"M3_nut_{i}", nut, mounted[0])
    # A 6.35 mm shank traverses the authentic slot and front jaw. The
    # 14 mm diameter head gauge is illustrative; actual hardware is measured.
    screw = place(bore(0, 6.35, -FRONT - 6, WEB + EPS), 0, fy, cz)
    head = place(bore(0, 14, WEB, WEB + 4), 0, fy, cz)
    for i, p in enumerate([beam, *mounted]):
        free(f"tripod_shank_{i}", screw, p)
        free(f"tripod_head_{i}", head, p)
    for side in (-1, 1):
        x = 37.5 * side
        upright = place(
            block(x - 0.6, x + 0.6, -1.8, 1.8, -EPS, FRONT - 0.95), 0, fy - FRONT, cz
        )
        lo, hi = sorted((x, 45 * side))
        across = place(
            block(lo, hi, -1.8, 1.8, FRONT - 1.65, FRONT - 0.45), 0, fy - FRONT, cz
        )
        for i, p in enumerate([beam, *mounted]):
            free(f"strap_in_{side}_{i}", upright, p)
            free(f"strap_out_{side}_{i}", across, p)
    # A clearance test alone also passes a jaw dangling in free space. Move the
    # assembled parts into their seats by 0.02 mm to prove bearing contact, then
    # test that the two keys actually resist travel within the original slot.
    bearing = [
        intersect_volume(p.translate((0, 0.02 if i == 0 else -0.02, 0)), beam)
        for i, p in enumerate(mounted)
    ]
    assert min(bearing) > 0.5, bearing
    locked = [
        intersect_volume(mounted[0].translate(move), beam)
        for move in ((0.85, 0, 0), (-0.85, 0, 0), (0, 0, 0.85), (0, 0, -0.85))
    ]
    assert min(locked) > 0.02, locked
    return mounted, {
        "frame_step": model.name,
        "checks": len(checks),
        "max_intersection_mm3": max(checks.values()),
        "bearing_contact_virtual_0.02mm_mm3": [round(v, 3) for v in bearing],
        "key_interference_virtual_0.85mm_mm3": [round(v, 3) for v in locked],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--key-gap", type=float, default=0.35, help="Lateral clearance per side (mm)"
    )
    parser.add_argument(
        "--nut-pocket", type=float, default=5.85, help="Square-nut pocket width (mm)"
    )
    args = parser.parse_args()
    if not (0.25 <= args.key_gap <= 0.55 and 5.75 <= args.nut_pocket <= 6.1):
        parser.error("Range: --key-gap 0.25–0.55; --nut-pocket 5.75–6.10 mm")
    front, back = front_jaw(args.key_gap, args.nut_pocket), back_jaw()
    out = ROOT / "STL"
    out.mkdir(exist_ok=True)
    report = {
        "key_clearance_per_side_mm": args.key_gap,
        "nut_pocket_mm": args.nut_pocket,
        "STL": {},
    }
    for p, name, quantity in [
        (front, "01_Mordaza_frontal", 1),
        (back, "02_Contramordaza", 2),
    ]:
        assert p.is_valid and len(p.solids()) == 1
        f = out / (name + ".stl")
        assert export_stl(p, f, tolerance=0.035, angular_tolerance=0.12)
        m = trimesh.load_mesh(f)
        assert (
            m.is_watertight
            and m.is_winding_consistent
            and m.is_volume
            and len(m.split()) == 1
        )
        assert (
            abs(m.bounds[0][2]) < 0.001 and abs(m.volume - p.volume) / p.volume < 0.003
        )
        report["STL"][f.name] = {
            "quantity": quantity,
            "size_mm": m.extents.round(2).tolist(),
            "volume_mm3": round(float(m.volume), 2),
            "watertight": bool(m.is_watertight),
            "connected_solids": 1,
        }
    for rev in ("REV01", "REV02"):
        mounted, report[rev] = verify_frame(rev, front, back)
    names = ["Mordaza frontal", "Contramordaza izquierda", "Contramordaza derecha"]
    for p, name, color in zip(
        mounted, names, ["#E5A228", "#298E99", "#298E99"], strict=True
    ):
        p.label = name
        p.color = Color(color)
    step = ROOT / (ROOT.name + ".step")
    assert export_step(Compound(children=mounted), step)
    solids = import_step(step).solids()
    assert len(solids) == 3 and all(p.is_valid for p in solids)
    report["STEP_solids"] = len(solids)
    (ROOT / "verificacion.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    )
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
