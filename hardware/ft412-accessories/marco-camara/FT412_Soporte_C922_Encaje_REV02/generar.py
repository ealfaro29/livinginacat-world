# /// script
# requires-python = ">=3.12"
# dependencies = ["build123d==0.13.0", "trimesh==5.2.1"]
# ///
"""Regenerate the single PETG mount and check its fit against the original crossbars."""

import json
import math
from pathlib import Path

import trimesh
from build123d import (
    Align, Axis, Box, Color, Plane, Polygon, Pos, export_step, export_stl, extrude, import_step,
)

ROOT = Path(__file__).resolve().parent
WIDTH = 63.1
BEAM_DEPTH = 34.0
BEAM_HEIGHT = 24.0
SPRING_THICKNESS = 1.8
RELEASE_TRAVEL = 3.2
# Below the fixed roof, displacement is modeled as a cantilever loaded at its pull tab.
FLEX_LENGTH = 32.0
WING_RISE_DEG = 4.5


def block(x0, x1, y0, y1, z0, z1):
    return Pos(x0, y0, z0) * Box(x1 - x0, y1 - y0, z1 - z0, align=(Align.MIN,) * 3)


def rounded_outline(corners):
    """Tangent circular sections; the third component is the desired corner radius in mm."""
    points = []
    for idx, (y, z, radius) in enumerate(corners):
        a, b = corners[idx - 1], corners[(idx + 1) % len(corners)]
        v1, v2 = (a[0] - y, a[1] - z), (b[0] - y, b[1] - z)
        n1, n2 = math.hypot(*v1), math.hypot(*v2)
        v1, v2 = (v1[0] / n1, v1[1] / n1), (v2[0] / n2, v2[1] / n2)
        angle = math.acos(max(-1, min(1, v1[0] * v2[0] + v1[1] * v2[1])))
        if not radius or abs(math.pi - angle) < 1e-6:
            points.append((y, z))
            continue
        tangent = min(radius / math.tan(angle / 2), 0.45 * n1, 0.45 * n2)
        r = tangent * math.tan(angle / 2)
        bisector = (v1[0] + v2[0], v1[1] + v2[1])
        scale = r / (math.sin(angle / 2) * math.hypot(*bisector))
        cy, cz = y + bisector[0] * scale, z + bisector[1] * scale
        aa = math.atan2(z + v1[1] * tangent - cz, y + v1[0] * tangent - cy)
        bb = math.atan2(z + v2[1] * tangent - cz, y + v2[0] * tangent - cy)
        sweep = (bb - aa + math.pi) % (2 * math.pi) - math.pi
        divisions = max(2, math.ceil(abs(sweep) / math.radians(10)))
        for j in range(divisions + 1):
            theta = aa + sweep * j / divisions
            points.append((cy + r * math.cos(theta), cz + r * math.sin(theta)))
    return points


def rear_displacement(z, pull):
    length = min(FLEX_LENGTH, max(0.0, -z))
    return pull * length**2 * (3 * FLEX_LENGTH - length) / (2 * FLEX_LENGTH**3)


def incline(y, z):
    # Tilt the entire camera seat as one rigid section. At the attachment to the
    # vertical cheek the last 6 mm smoothly meet the unchanged crossbar saddle.
    weight = min(1, max(0, -y / 6))
    angle = math.radians(-WING_RISE_DEG * weight)
    return (math.cos(angle) * y - math.sin(angle) * z,
            math.sin(angle) * y + math.cos(angle) * z)


def side_prism(points):
    side = Plane((-WIDTH / 2, 0, 0), (0, 1, 0), (1, 0, 0))
    return extrude(side * Polygon(*points, align=None), amount=WIDTH, dir=(1, 0, 0))


def body(pull=0.0):
    # Local coordinates: axis X follows beam. Y=0 front, Y=34 back, Z=0 beam top.
    inner = BEAM_DEPTH + 0.24
    outer = inner + SPRING_THICKNESS
    grooves = []
    for y in range(-37, 0, 5):
        grooves += [(y, 4.5, 0.12), (y+0.5, 4.05, 0.12),
                    (y+1.15, 4.05, 0.12), (y+1.65, 4.5, 0.12)]
    yz = rounded_outline([
        (-48, 4.5, 1.0), *grooves, (0, 4.5, 0), (outer, 4.5, 2.4), (outer, -26.35, 0.8),
        (outer + 3.7, -29.4, 0.65), (outer + 3.7, -31.6, 0.8),
        (inner + 2.8, -31.6, 0.65), (inner, -28.0, 0.45),
        (32.45, -26.15, 0.28), (32.45, -24.28, 0.20),
        (inner, -24.28, 0.18),
        # This lateral key sits in the existing 64 mm rear pocket. During entry,
        # either cam surface can deflect or the operator can hold the tab open.
        (inner, -19.9, 0.12), (32.98, -18.3, 0.2), (32.98, -17.65, 0.16),
        (inner, -16.8, 0.22), (inner, 0.52, 0.32),
        (32.7, 0.52, 0.3), (32.1, 0, 0.22), (0.65, 0, 0.12),
        (0.30, 0.40, 0.12), (-0.20, 0.40, 0.14), (-0.20, -20.8, 0.65),
        (-3.1, -20.8, 0.8), (-5.8, -13.0, 2.4), (-32, -13.0, 0.8),
        (-34.8, -17.9, 1.1), (-47.1, -17.9, 0.85), (-47.1, -15.6, 0.38),
        # The continuous shelf sits behind the real clip's elbow; no detent
        # projects into its flat lower surface or the overhanging camera head.
        (-46.0, -14.80, 0.3),
        (-34.2, -14.80, 0.6), (-32.4, -12.9, 0.55), (-32.4, -8.4, 0.6),
        (-47.1, -8.4, 0.42), (-48, -7.45, 0.46),
    ])
    yz_flexed = []
    for i, point in enumerate(yz):
        next_point = yz[(i + 1) % len(yz)]
        dist = math.dist(point, next_point)
        n = max(1, math.ceil(dist / 1.5)) if pull and min(point[0], next_point[0]) > 31 else 1
        for j in range(n):
            y = point[0] + (next_point[0] - point[0]) * j / n
            z = point[1] + (next_point[1] - point[1]) * j / n
            if y > 31:
                y += rear_displacement(z, pull)
            yz_flexed.append(incline(y, z))
    part = side_prism(yz_flexed)
    # Open the web between the load-bearing skins; the extrusion stays fully
    # supported in the print orientation. The slot ends leave the seat and foot intact.
    core = rounded_outline([(-28, 0.3, 2.0), (-8.5, 0.3, 2.0),
                            (-8.5, -8.9, 2.0), (-28, -8.9, 2.0)])
    part = part.cut(side_prism([incline(y, z) for y, z in core]))
    # Two low lead-in stops at the ends of the pocket. Their inside ramps print
    # without bridging when the model stands on an X end. The lip drops between them.
    stops = []
    for sign in (-1, 1):
        xz = [(sign * x, z) for x, z in [(29.1, -14.85), (31.15, -12.85),
                                              (WIDTH / 2, -12.85), (WIDTH / 2, -14.85)]]
        plane = Plane((0, -44.3, 0), (1, 0, 0), (0, -1, 0))
        stop = extrude(plane * Polygon(*xz, align=None), amount=9.0, dir=(0, 1, 0))
        stops.append(stop.rotate(Axis.X, -WING_RISE_DEG))
    return part.fuse(*stops).clean()


def volume_of_intersection(a, b):
    intersection = a.intersect(b)
    return sum(s.volume for s in intersection.solids()) if intersection is not None else 0.0


def check_frame(revision, mount, opened):
    name = "FT412_Marco_Camara_Adafruit_" + revision
    original = ROOT.parent / name / (name + ".step")
    beam, = [s for s in import_step(original).solids() if s.bounding_box().size.X > 230]
    box = beam.bounding_box()
    assert abs(box.size.Y - BEAM_DEPTH) < 0.001 and abs(box.size.Z - BEAM_HEIGHT) < 0.001
    offset = (0, box.min.Y, box.max.Z)
    beam = beam.translate(tuple(-v for v in offset))
    installed = volume_of_intersection(mount, beam)
    assert installed < 0.001, (revision, "installed", installed)

    # Entire entry path with the paddle pulled: the extruded envelope of the front
    # and rear lips of the actual beam is conservative over that lateral footprint.
    # Use the actual beam at sampled positions as an independent geometry check.
    column = block(-WIDTH / 2, WIDTH / 2, 0, BEAM_DEPTH, -64, -0.01)
    entry_volume = volume_of_intersection(opened, column)
    assert entry_volume < 0.001, (revision, "open swept envelope", entry_volume)
    clearances = [volume_of_intersection(opened.translate((0, 0, lift)), beam)
                  for lift in (0, 1, 3, 6, 11, 17, 20.5, 24.28, 27, 33)]
    assert max(clearances) < 0.001
    contacts = {name: round(volume_of_intersection(mount.translate(delta), beam), 3)
                for name, delta in {
                    "seat_down_0.05": (0, 0, -0.05), "retention_up_0.75": (0, 0, 0.75),
                    "key_left_0.85": (-0.85, 0, 0), "key_right_0.85": (0.85, 0, 0),
                    "front_0.65": (0, 0.65, 0), "back_0.65": (0, -0.65, 0),
                }.items()}
    assert min(contacts.values()) > 0.01, (revision, contacts)
    return {
        "source": str(original.name), "world_origin_of_local_frame_mm": offset,
        "seated_interference_mm3": round(installed, 6),
        "tab_held_open_continuous_entry_envelope_interference_mm3": round(entry_volume, 6),
        "actual_step_at_ten_entry_heights_max_interference_mm3": round(max(clearances), 6),
        "retention_and_seating_virtual_interference_mm3": contacts,
    }, mount.translate(offset)


def check_lip(mount):
    # The illustrative gauge is a complete L, including the upright carrying
    # the camera. The head gauge covers the body overhanging the elbow below.
    # Its exact shape and the clamp force of the actual camera are not known.
    lip = block(-22, 22, -51.45, -36.90, -14.8, -11.8)
    spine = block(-22, 22, -51.45, -48.45, -14.8, 42.0)
    camera_head = block(-47.5, 47.5, -89.0, -51.0, -24.8, 15.0)
    gauge = lip.fuse(spine, camera_head).clean()
    assert len(gauge.solids()) == 1
    seated = gauge.rotate(Axis.X, -WING_RISE_DEG)
    free = volume_of_intersection(seated, mount)
    below = volume_of_intersection(seated.translate((0, 0, -0.25)), mount)
    lateral = volume_of_intersection(seated.translate((8.8, 0, 0)), mount)
    assert free < 0.001 and min(below, lateral) > 0.05
    actual_entry = [volume_of_intersection(
        gauge.translate((0, -v, 0)).rotate(Axis.X, -WING_RISE_DEG), mount)
        for v in range(0, 18)]
    assert max(actual_entry) < 0.001
    return {"illustrative_connected_L_and_camera_head_gauge": True,
            "lip_width_length_thickness_mm": [44, 14.55, 3],
            "spine_height_mm": 56.8, "head_exclusion_width_mm": 95,
            "head_exclusion_below_lip_mm": 10, "shelf_inward_fall_degrees": WING_RISE_DEG,
            "clearance_mm3": round(free, 6), "loaded_down_0.25_mm3": round(below, 3),
            "lateral_8.8_mm3": round(lateral, 3),
            "connected_L_and_head_entry_max_intersection_mm3": round(max(actual_entry), 6)}


def main():
    mount = body()
    assert mount.is_valid and len(mount.solids()) == 1
    folder = ROOT / "STL"
    folder.mkdir(exist_ok=True)
    filename = folder / "01_Soporte_C922.stl"
    print_pose = mount.rotate(Axis.Y, -90).translate((0, 0, WIDTH / 2))
    assert export_stl(print_pose, filename, tolerance=0.03, angular_tolerance=0.12)
    mesh = trimesh.load_mesh(filename)
    assert mesh.is_volume and mesh.is_watertight and len(mesh.split()) == 1
    assert abs(mesh.bounds[0][2]) < 0.001 and abs(mesh.volume / mount.volume - 1) < 0.001
    report = {"STL": {"file": filename.name, "solids": 1, "watertight": True,
                      "bounds_mm": mesh.extents.round(3).tolist(),
                      "volume_mm3": round(float(mesh.volume), 2)},
              "rear_tab": {"thickness_mm": SPRING_THICKNESS, "hand_pull_mm": RELEASE_TRAVEL,
                           "nominal_latch_underlap_mm": 1.55,
                           "nominal_vertical_play_mm": 0.28,
                           "nominal_pocket_index_side_clearance_mm": round((64 - WIDTH) / 2, 2),
                           "ideal_tip_loaded_cantilever_outer_fiber_strain_percent":
                               round(100 * 1.5 * SPRING_THICKNESS * RELEASE_TRAVEL / FLEX_LENGTH**2, 2)},
              "camera_lip_gauge": check_lip(mount)}
    opened = body(RELEASE_TRAVEL)
    assert opened.is_valid and len(opened.solids()) == 1
    for revision in ("REV01", "REV02"):
        report[revision], mounted = check_frame(revision, mount, opened)
    mounted.label = "Soporte C922 de encaje - C922 snap mount"
    mounted.color = Color("#E6AD47")
    step = ROOT / (ROOT.name + ".step")
    assert export_step(mounted, step)
    imported, = import_step(step).solids()
    assert imported.is_valid and abs(imported.volume / mount.volume - 1) < 0.0001
    report["STEP"] = {"file": step.name, "solids": 1, "pose": "mounted on REV02"}
    (ROOT / "verificacion.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
