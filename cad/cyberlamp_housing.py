"""
cyberlamp_housing.py — parametric 3D model of the CyberRunningLamp housing.

Built with CadQuery (https://cadquery.readthedocs.io). Run:

	pip install cadquery
	python3 cyberlamp_housing.py

and it writes STL (for slicing), 3MF (opens straight into Bambu Studio) and
STEP (editable in Fusion 360) files into ./output/.

Layout: the salvaged Hella LED module lies flat, LEDs facing up, on three
standoffs rising from the lid of an electronics base. The module's front and
back fins stay exposed; a frosted diffuser cap slips over the oval LED boss.

Parts:
	1. fit_test_rings       — 4 short oval rings with different clearances; find
	                          which one fits the boss snugly before printing the cap
	2. fit_test_template    — flat template that drops over the boss and shows
	                          whether the 3 mounting holes line up
	2b. hole_gauge          — same rings on a loose hoop (~2.5 mm play around the
	                          O-ring); if all 3 screws drop through, the lid will fit
	3. diffuser_cap         — frosted cap over the LEDs (print in natural/white PETG)
	4. base_tub             — electronics enclosure: XIAO cradle, USB-C port,
	                          mode button, hex vents
	5. base_lid             — lid with standoffs for the module, vents and wire slot

Coordinate frame (all mm): taken from the module itself. Origin = center of the
bottom-left mounting hole (with the fins on the left, as in the reference
photo); +X toward the bottom-right hole; +Y toward the top hole; +Z up out of
the LED side. Measured geometry lives in module_geometry.json.
"""

import json
import math
from pathlib import Path

import cadquery as cq
import numpy as np
from scipy.spatial import ConvexHull

SCRIPT_DIRECTORY = Path(__file__).resolve().parent
OUTPUT_DIRECTORY = SCRIPT_DIRECTORY / "output"

# ============================================================
# Measured module geometry (from calipers + top-down photo)
# ============================================================

module = json.loads((SCRIPT_DIRECTORY / "module_geometry.json").read_text())

mounting_holes = [
	tuple(module["holes_mm"]["bottom_left"]),
	tuple(module["holes_mm"]["bottom_right"]),
	tuple(module["holes_mm"]["top"]),
]
boss_center = tuple(module["boss"]["center_mm"])
boss_major_diameter = module["boss"]["major_mm"]        # 49.46
boss_minor_diameter = module["boss"]["minor_mm"]        # 42.03
boss_major_axis_angle = module["boss"]["major_axis_angle_deg"]
boss_height_above_plate = module["boss"]["height_above_plate_mm"]  # 11.9
plate_thickness = module["plate_thickness_mm"]          # ~3
connector_center = tuple(module["connector_center_mm"])

# ============================================================
# Tunable parameters — change these and re-run
# ============================================================

# Diffuser cap fit. Pick the value from the fit-test ring that fits best
# (ring 1–4 = the values in fit_test_clearances below).
#
# Round 1 (PLA): O-ring off, 0.3 too tight, 0.6 snug and good. O-ring on, 1.2 and
# 1.6 both far too tight. Calipers: the O-ring stands ~2.5–2.6 mm proud per side
# (47.26 / 54.81 mm on vs 42.2 / 49.55 mm off), so the ring just touches it at
# ~3.1 mm nominal; 2.5–2.8 mm gives a 0.3–0.6 mm squeeze.
# Round 2 (PLA, O-ring on): 2.4 and 2.6 didn't fit, 2.8 very snug, 3.0 snug and
# good. Cap uses 3.0 with the O-ring on.
cap_fit_clearance_per_side = 3.0
fit_test_clearances = [2.4, 2.6, 2.8, 3.0]   # all O-ring on; ring 1 = firmest press
template_fit_clearance_per_side = 0.6        # hole-check template, O-ring OFF (round 1: 0.6 snug)
fit_lead_in_chamfer = 0.8                   # inner rim chamfer so rings and cap ride up over the O-ring

cap_wall_thickness = 1.8
cap_top_thickness = 1.2                      # thin enough to glow, thick enough to diffuse
cap_gap_above_boss = 16.0                    # more distance = smoother glow, fewer hotspots
cap_wire_notch_width = 10.0
cap_wire_notch_height = 6.0

# Module mounting
standoff_height = 32.0                       # must clear the module's back fins (~27–30 mm)
standoff_outer_diameter = 9.0
module_screw_pilot_diameter = 3.4            # original ~4 mm self-tapping screws bite into PETG
module_screw_pilot_depth = 14.0

# Base enclosure
base_length = 140.0                          # along X
base_width = 92.0                            # along Y
base_height = 34.0
base_wall_thickness = 2.4
base_floor_thickness = 2.4
base_corner_radius = 8.0
base_center = (7.5, 23.0)                    # centered under the module footprint

# The module's plate and fins run ~2° clockwise of the line through its two bottom holes
# (fin-block edges measure 2.5°, the right edge 1.6°). With that hole line square to the
# lid, the dry fit (2026-12-10) showed the module turned clockwise, so the module is turned
# this much counter-clockwise (seen from above) about base_center for the base parts.
module_twist_deg = 2.0


def module_to_base(x, y):
	"""Module-frame point -> base-frame point (rotated by module_twist_deg about base_center)."""
	angle = math.radians(module_twist_deg)
	dx, dy = x - base_center[0], y - base_center[1]
	return (
		base_center[0] + dx * math.cos(angle) - dy * math.sin(angle),
		base_center[1] + dx * math.sin(angle) + dy * math.cos(angle),
	)

lid_thickness = 3.0
lid_screw_clearance_diameter = 3.4           # M3x6 self-tapping screws (HW-001)
corner_post_size = 8.0
corner_post_pilot_diameter = 2.5             # pilot for M3 self-tapping into PETG
corner_post_pilot_depth = 10.0

# XIAO ESP32S3 cradle (board drops in, USB-C faces the back wall)
xiao_board_length = 21.0                     # along Y (USB-C end at back wall)
xiao_board_width = 17.8                      # along X
xiao_fit_clearance = 0.2
xiao_cradle_floor_height = 1.8               # board bottom sits this high above the tub floor
xiao_center_x = 30.0
# Measured from side photos (2026-12-10). Header pins (D0–D3, -X edge) and the 5V/GND wires
# (+X edge) are soldered near the USB end; their stubs poke ~0.5 mm out the bottom.
xiao_pcb_thickness = 1.18                   # calipers
xiao_can_height = 2.2                        # shield can top above the PCB top (calipers: 3.38 overall - 1.18)
xiao_usb_overhang = 1.0                      # USB-C shell sticks out past the PCB's back edge
xiao_usb_shell_width = 8.94
xiao_usb_shell_height = 3.26
xiao_pin_channel_width = 3.0                 # relief under each long edge for pin stubs and solder
xiao_front_wall_thickness = 2.0              # stop at the antenna end that takes plug-in force
xiao_front_wall_above_pcb = 1.0
xiao_ufl_notch_width = 7.5                   # U.FL connector overhangs the antenna end at the -X corner
# Hold-down bar across the shield can. The can starts ~3 mm in from the antenna end (the
# U.FL sits beside it) and the header housings start ~4 mm past that, so the bar stays inside.
xiao_clamp_offset = 3.5                      # from the antenna-end edge of the PCB
xiao_clamp_width = 3.5
xiao_clamp_thickness = 2.4
xiao_clamp_preload = 0.2                     # boss tops sit this far below the can top, so the bar bows onto it
xiao_clamp_boss_offset = 13.7                # boss centers from xiao_center_x
xiao_clamp_boss_diameter = 6.5
xiao_clamp_screw_clearance = 2.9             # M2.6x6 self-tapping (HW-001)
xiao_clamp_pilot_diameter = 2.2
# USB port: the hole hugs the receptacle shell so cable wiggle loads the wall, not the solder.
usb_port_clearance = 0.4
usb_recess_width = 16.0                      # thins the wall around the port so plugs seat fully
usb_recess_height = 10.0
usb_recess_depth = 1.6                       # recess floor lands at the receptacle face

# Mode button: 6x6 tactile switch with tall round actuator, glued into a pocket behind the front wall
button_actuator_hole_diameter = 3.8
button_center_x = 7.5
button_center_z = 17.0
button_holder_size = 10.0                    # square block behind the front wall
button_holder_depth = 3.5                    # = switch body depth, so the body's back sits flush
button_pocket_size = 6.3
# Retainer cap (07_button_cap): a sleeve over the holder block with one bar across the back
# that pushes the switch into its pocket, so presses load plastic instead of glue.
# The bar runs between the two leg pairs in either switch orientation (legs ~1.9 mm or more off center).
button_cap_wall = 1.6
button_cap_sleeve_depth = 3.0                # shorter than the holder, so the bar sets the cap's position
button_cap_bar_width = 2.4
button_cap_bar_thickness = 2.0
button_cap_fits = (0.0, 0.15, 0.3)           # sleeve clearance per side; printed side by side, marked with 1–3 notches

# Circuit boards inside the base. Each sits on four pads (screwed through its corner holes)
# between two low side rails that locate it by its edges, so hole-position error doesn't matter much.
boost_screw_pilot_diameter = 2.2             # M2.6 self-tapping screws (HW-001) through the boost board's 3.2 mm holes
perfboard_screw_pilot_diameter = 1.6         # M2 self-tapping screws (HW-001) through the perfboard's 2.0 mm holes
board_pad_diameter = 6.0
board_rail_thickness = 1.2
board_rail_lip_above_board = 1.0
board_edge_clearance = 0.3

# XL6019 boost module (measured 49.88 x 28.22 mm; 3.2 mm holes; centers from top-down photo + calipers).
# Long axis along X. Screw terminals overhang both short ends, so those ends have no rails.
# OUT end faces -X (toward the driver perfboard), IN end faces +X.
boost_board_length = 49.88
boost_board_width = 28.22
boost_hole_spacing_long = 43.4
boost_hole_spacing_short = 21.7
boost_board_center = (45.0, 6.0)             # leaves ~2 mm between the IN terminal and the right wall
boost_pad_height = 3.5                       # clears through-hole pins under the terminals

# Driver perfboard (LM317s, transistors, resistors). 70 x 50 mm proto board (PROTO-004);
# the 60 x 40 was too cramped for the screw terminals and 18 resistors.
# Measured: 70.02 x 50.03 mm, 1.95 mm corner holes with ~1 mm of board outside each
# hole, so centers sit ~1.98 mm in from each edge.
perfboard_length = 70.02
perfboard_width = 50.03
perfboard_hole_inset = 1.98                  # hole center distance from each edge
perfboard_center = (-22.0, 17.0)             # ~3 mm from the left wall; checked clear of posts, cradle and button
perfboard_pad_height = 4.0                   # room for solder joints and clipped leads underneath

# Hex vents
vent_hex_across_flats = 5.0
vent_hex_pitch = 7.0

# Wire pass-through in the lid (wires drop from the cap notch past the plate edge)
lid_wire_slot_center = (20.0, -11.5)
lid_wire_slot_size = (12.0, 4.5)

# ============================================================
# Helpers
# ============================================================

def ellipse_radius_at_angle(semi_major, semi_minor, ellipse_rotation_deg, direction_deg):
	"""Distance from an ellipse's center to its edge along a given direction."""
	local_angle = math.radians(direction_deg - ellipse_rotation_deg)
	return (semi_major * semi_minor) / math.sqrt(
		(semi_minor * math.cos(local_angle)) ** 2 + (semi_major * math.sin(local_angle)) ** 2
	)


def lead_in_cutter(semi_major, semi_minor, chamfer):
	"""Cone-like oval that widens the bottom of a bore by `chamfer` per side, tapering to zero at z = chamfer."""
	return (
		cq.Workplane("XY")
		.ellipse(semi_major + chamfer, semi_minor + chamfer, rotation_angle=boss_major_axis_angle)
		.workplane(offset=chamfer)
		.ellipse(semi_major, semi_minor, rotation_angle=boss_major_axis_angle)
		.loft(combine=True)
	)


def oval_ring(semi_major, semi_minor, wall, height, lead_in=0.0):
	"""Open oval ring centered on the boss, rotated to match it. `lead_in` chamfers the bottom inner edge."""
	outer = (
		cq.Workplane("XY")
		.ellipse(semi_major + wall, semi_minor + wall, rotation_angle=boss_major_axis_angle)
		.extrude(height)
	)
	inner = (
		cq.Workplane("XY")
		.ellipse(semi_major, semi_minor, rotation_angle=boss_major_axis_angle)
		.extrude(height)
	)
	ring = outer.cut(inner)
	if lead_in > 0:
		ring = ring.cut(lead_in_cutter(semi_major, semi_minor, lead_in))
	return ring.translate((boss_center[0], boss_center[1], 0))


def bar_between(start_xy, end_xy, width, height):
	"""Flat rectangular bar between two XY points (for template arms)."""
	dx, dy = end_xy[0] - start_xy[0], end_xy[1] - start_xy[1]
	length = math.hypot(dx, dy)
	angle = math.degrees(math.atan2(dy, dx))
	return (
		cq.Workplane("XY")
		.rect(length, width)
		.extrude(height)
		.rotate((0, 0, 0), (0, 0, 1), angle)
		.translate(((start_xy[0] + end_xy[0]) / 2, (start_xy[1] + end_xy[1]) / 2, 0))
	)


def hex_prism_points(across_flats):
	"""Pointy-top hexagon outline (vertex up) — prints cleanly on vertical walls without supports."""
	circumradius = across_flats / math.sqrt(3)
	return [
		(circumradius * math.cos(math.radians(90 + 60 * i)), circumradius * math.sin(math.radians(90 + 60 * i)))
		for i in range(6)
	]


def hex_vent_cutter(plane_name, centers_2d, depth, offset_along_normal):
	"""Union of hex prisms on a workplane, used to cut a vent grid through a wall or lid."""
	points = hex_prism_points(vent_hex_across_flats)
	cutter = None
	for center_u, center_v in centers_2d:
		prism = (
			cq.Workplane(plane_name, origin=(0, 0, 0))
			.workplane(offset=offset_along_normal)
			.center(center_u, center_v)
			.polyline(points).close()
			.extrude(depth)
		)
		cutter = prism if cutter is None else cutter.union(prism)
	return cutter


def board_mount(board_center, board_length, board_width, hole_spacing_long, hole_spacing_short, pad_height, floor_z, pilot_diameter):
	"""
	Four screw pads at the board's corner holes, plus two rails along the long edges that
	locate the board. The short ends stay open for overhanging terminals and wiring.
	Returns (solid_to_add, pilot_holes_to_cut).
	"""
	center_x, center_y = board_center
	mount = None
	pilots = None
	for sign_x in (-1, 1):
		for sign_y in (-1, 1):
			pad_x = center_x + sign_x * hole_spacing_long / 2
			pad_y = center_y + sign_y * hole_spacing_short / 2
			pad = (
				cq.Workplane("XY")
				.circle(board_pad_diameter / 2)
				.extrude(pad_height + 0.01)
				.translate((pad_x, pad_y, floor_z - 0.01))
			)
			pilot = (
				cq.Workplane("XY")
				.circle(pilot_diameter / 2)
				.extrude(pad_height)
				.translate((pad_x, pad_y, floor_z + 0.6))  # keep 0.6 mm of floor under each pilot
			)
			mount = pad if mount is None else mount.union(pad)
			pilots = pilot if pilots is None else pilots.union(pilot)
	rail_height = pad_height + 1.6 + board_rail_lip_above_board
	rail_length = board_length * 0.6             # shorter than the board, so corners stay reachable
	for sign_y in (-1, 1):
		rail_y = center_y + sign_y * (board_width / 2 + board_edge_clearance + board_rail_thickness / 2)
		rail = (
			cq.Workplane("XY")
			.rect(rail_length, board_rail_thickness)
			.extrude(rail_height + 0.01)
			.translate((center_x, rail_y, floor_z - 0.01))
		)
		mount = mount.union(rail)
	return mount, pilots


def hex_grid(u_min, u_max, v_min, v_max):
	"""Staggered hex-grid centers that fit fully inside a rectangle."""
	margin = vent_hex_across_flats / math.sqrt(3)
	row_spacing = vent_hex_pitch * math.sqrt(3) / 2
	centers = []
	row = 0
	v = v_min + margin
	while v <= v_max - margin:
		u_offset = (vent_hex_pitch / 2) if row % 2 else 0.0
		u = u_min + margin + u_offset
		while u <= u_max - margin:
			centers.append((u, v))
			u += vent_hex_pitch
		v += row_spacing
		row += 1
	return centers


# Derived layout values
base_x_min = base_center[0] - base_length / 2
base_x_max = base_center[0] + base_length / 2
base_y_min = base_center[1] - base_width / 2
base_y_max = base_center[1] + base_width / 2
module_plate_bottom_z = base_height + lid_thickness + standoff_height


def xiao_geometry():
	"""Where the XIAO's PCB and the hold-down bar sit in the tub."""
	pcb_y_max = base_y_max - base_wall_thickness - xiao_fit_clearance  # USB end, against the back wall
	pcb_y_min = pcb_y_max - xiao_board_length                         # antenna end
	pcb_bottom_z = base_floor_thickness + xiao_cradle_floor_height
	return {
		"pcb_y_min": pcb_y_min,
		"pcb_y_max": pcb_y_max,
		"pcb_bottom_z": pcb_bottom_z,
		"pcb_top_z": pcb_bottom_z + xiao_pcb_thickness,
		"clamp_center_y": pcb_y_min + xiao_clamp_offset + xiao_clamp_width / 2,
	}

cap_inner_semi_major = boss_major_diameter / 2 + cap_fit_clearance_per_side
cap_inner_semi_minor = boss_minor_diameter / 2 + cap_fit_clearance_per_side
cap_inner_height = boss_height_above_plate + cap_gap_above_boss
connector_direction_deg = math.degrees(
	math.atan2(connector_center[1] - boss_center[1], connector_center[0] - boss_center[0])
)

# ============================================================
# Part 1: fit-test rings
# ============================================================

def build_fit_test_rings():
	"""Four 5 mm-tall oval rings in a row. Ring N has N small tabs so you can tell them apart."""
	rings = None
	for ring_index, clearance in enumerate(fit_test_clearances, start=1):
		ring = oval_ring(
			boss_major_diameter / 2 + clearance,
			boss_minor_diameter / 2 + clearance,
			wall=1.6,
			height=5.0,
			lead_in=fit_lead_in_chamfer,
		)
		# ID tabs on the outside edge along the minor axis
		edge_distance = ellipse_radius_at_angle(
			boss_major_diameter / 2 + clearance + 1.6,
			boss_minor_diameter / 2 + clearance + 1.6,
			boss_major_axis_angle,
			boss_major_axis_angle + 90,
		)
		for tab_number in range(ring_index):
			tab_direction = math.radians(boss_major_axis_angle + 90 + (tab_number - (ring_index - 1) / 2) * 7)
			tab_center = (
				boss_center[0] + (edge_distance + 1.0) * math.cos(tab_direction),
				boss_center[1] + (edge_distance + 1.0) * math.sin(tab_direction),
			)
			tab = cq.Workplane("XY").circle(1.4).extrude(3.0).translate((tab_center[0], tab_center[1], 0))
			ring = ring.union(tab)
		# Move to the origin, then lay the rings out in a row
		ring = ring.translate((-boss_center[0] + (ring_index - 1) * 60.0, -boss_center[1], 0))
		rings = ring if rings is None else rings.union(ring)
	return rings


# ============================================================
# Part 2: fit-test template (oval + 3 mounting holes)
# ============================================================

def build_fit_test_template():
	"""Drops over the boss; if the 3 rings line up with the module's holes, the hole map is right."""
	# Sized for the bare boss (O-ring OFF) so the template lies flat on the plate.
	# With the O-ring on it rode ~5 mm up the seal, which tilted the screws and
	# made the holes look farther out than they are.
	return build_ring_template(
		boss_major_diameter / 2 + template_fit_clearance_per_side,
		boss_minor_diameter / 2 + template_fit_clearance_per_side,
		bore_radius=2.2,
	)


def build_ring_template(template_semi_major, template_semi_minor, bore_radius):
	"""Oval ring around the boss with an arm out to a ring at each mounting hole."""
	template_height = 2.4
	template = oval_ring(template_semi_major, template_semi_minor, wall=2.0, height=template_height)
	hole_ring_outer_radius = 4.5
	for hole_x, hole_y in mounting_holes:
		hole_ring = (
			cq.Workplane("XY")
			.circle(hole_ring_outer_radius)
			.circle(bore_radius)
			.extrude(template_height)
			.translate((hole_x, hole_y, 0))
		)
		# Arm from the oval ring's outer edge to the hole ring's edge
		direction_deg = math.degrees(math.atan2(hole_y - boss_center[1], hole_x - boss_center[0]))
		edge = ellipse_radius_at_angle(
			template_semi_major + 2.0, template_semi_minor + 2.0, boss_major_axis_angle, direction_deg
		) - 0.5
		start = (
			boss_center[0] + edge * math.cos(math.radians(direction_deg)),
			boss_center[1] + edge * math.sin(math.radians(direction_deg)),
		)
		hole_distance = math.hypot(hole_x - boss_center[0], hole_y - boss_center[1])
		stop_distance = hole_distance - hole_ring_outer_radius + 0.5
		stop = (
			boss_center[0] + stop_distance * math.cos(math.radians(direction_deg)),
			boss_center[1] + stop_distance * math.sin(math.radians(direction_deg)),
		)
		arm = bar_between(start, stop, width=5.0, height=template_height)
		template = template.union(arm).union(hole_ring)
	# Keep the hole bores open after the arms were added
	for hole_x, hole_y in mounting_holes:
		bore = cq.Workplane("XY").circle(bore_radius).extrude(template_height).translate((hole_x, hole_y, 0))
		template = template.cut(bore)
	return template


# ============================================================
# Part 3: diffuser cap
# ============================================================

def build_hole_gauge():
	"""Same rings and arms as the template, but on a loose hoop around the boss.
	The hoop clears the O-ring by ~2.5 mm on every side, more than the boss
	position could be off, so the screws (not the boss) decide where it sits.
	It checks only the hole spacing, which is all the lid's standoffs depend on:
	if all 3 screws drop straight through, the lid will fit."""
	o_ring_proud_per_side = 2.6
	free_play_per_side = 2.5
	return build_ring_template(
		boss_major_diameter / 2 + o_ring_proud_per_side + free_play_per_side,
		boss_minor_diameter / 2 + o_ring_proud_per_side + free_play_per_side,
		bore_radius=2.3,    # 4.6 mm, prints ~4.4; the module's holes are 4.62 mm
	)


def build_diffuser_cap():
	"""Oval cup that slides over the boss and rests on the module plate. Built in assembly position."""
	outer_height = cap_inner_height + cap_top_thickness
	outer = (
		cq.Workplane("XY")
		.ellipse(
			cap_inner_semi_major + cap_wall_thickness,
			cap_inner_semi_minor + cap_wall_thickness,
			rotation_angle=boss_major_axis_angle,
		)
		.extrude(outer_height)
	)
	outer = outer.faces(">Z").edges().chamfer(1.0)
	inner = (
		cq.Workplane("XY")
		.ellipse(cap_inner_semi_major, cap_inner_semi_minor, rotation_angle=boss_major_axis_angle)
		.extrude(cap_inner_height)
	)
	cap = outer.cut(inner)
	# Lead-in at the rim (z = 0 in assembly position) so the cap rides up over the O-ring
	cap = cap.cut(lead_in_cutter(cap_inner_semi_major, cap_inner_semi_minor, fit_lead_in_chamfer))

	# Wire exit notch at the rim, facing the module's connector
	notch_radius = ellipse_radius_at_angle(
		cap_inner_semi_major + cap_wall_thickness / 2,
		cap_inner_semi_minor + cap_wall_thickness / 2,
		boss_major_axis_angle,
		connector_direction_deg,
	)
	notch = (
		cq.Workplane("XY")
		.rect(cap_wall_thickness * 4, cap_wire_notch_width)
		.extrude(cap_wire_notch_height)
		.edges("|X").fillet(1.5)
		.rotate((0, 0, 0), (0, 0, 1), connector_direction_deg)
		.translate((
			notch_radius * math.cos(math.radians(connector_direction_deg)),
			notch_radius * math.sin(math.radians(connector_direction_deg)),
			-1.5,  # start below the rim so the fillet only rounds the top corners
		))
	)
	cap = cap.cut(notch)
	return cap.translate((boss_center[0], boss_center[1], 0))


# ============================================================
# Part 4: base tub
# ============================================================

def build_base_tub():
	tub = (
		cq.Workplane("XY")
		.rect(base_length, base_width)
		.extrude(base_height)
		.edges("|Z").fillet(base_corner_radius)
	)
	tub = tub.faces(">Z").shell(-base_wall_thickness)
	tub = tub.edges("<Z").chamfer(0.8)
	tub = tub.translate((base_center[0], base_center[1], 0))

	inner_x_min = base_x_min + base_wall_thickness
	inner_x_max = base_x_max - base_wall_thickness
	inner_y_min = base_y_min + base_wall_thickness
	inner_y_max = base_y_max - base_wall_thickness

	# Corner posts for the lid screws (pilot holes from the top)
	post_inset = base_wall_thickness + corner_post_size / 2 + 1.0
	corner_post_centers = [
		(base_x_min + post_inset, base_y_min + post_inset),
		(base_x_max - post_inset, base_y_min + post_inset),
		(base_x_min + post_inset, base_y_max - post_inset),
		(base_x_max - post_inset, base_y_max - post_inset),
	]
	for post_x, post_y in corner_post_centers:
		post = (
			cq.Workplane("XY")
			.rect(corner_post_size, corner_post_size)
			.extrude(base_height)
			.edges("|Z").fillet(1.5)
			.translate((post_x, post_y, 0))
		)
		pilot = (
			cq.Workplane("XY")
			.circle(corner_post_pilot_diameter / 2)
			.extrude(corner_post_pilot_depth)
			.translate((post_x, post_y, base_height - corner_post_pilot_depth))
		)
		tub = tub.union(post).cut(pilot)

	# XIAO cradle against the back wall. Plug-in force goes into a full-height front stop,
	# pull-out force into the back wall (the PCB is wider than the port), and lift is held by
	# the screwed bar across the shield can (06_xiao_clamp).
	geometry = xiao_geometry()
	cradle_wall = 1.6
	pocket_x = xiao_board_width + 2 * xiao_fit_clearance
	pocket_y_min = geometry["pcb_y_min"] - xiao_fit_clearance
	pcb_bottom_z = geometry["pcb_bottom_z"]
	pcb_top_z = geometry["pcb_top_z"]
	side_block = (
		cq.Workplane("XY")
		.rect(pocket_x + 2 * cradle_wall, inner_y_max - pocket_y_min)
		.extrude(pcb_top_z)
		.translate((xiao_center_x, (inner_y_max + pocket_y_min) / 2, 0))
	)
	front_stop = (
		cq.Workplane("XY")
		.rect(pocket_x + 2 * cradle_wall, xiao_front_wall_thickness)
		.extrude(pcb_top_z + xiao_front_wall_above_pcb)
		.translate((xiao_center_x, pocket_y_min - xiao_front_wall_thickness / 2, 0))
	)
	cradle_pocket = (
		cq.Workplane("XY")
		.rect(pocket_x, inner_y_max - pocket_y_min + 0.01)
		.extrude(10.0)
		.translate((xiao_center_x, (inner_y_max + pocket_y_min) / 2, pcb_bottom_z))
	)
	ufl_notch = (
		cq.Workplane("XY")
		.rect(xiao_ufl_notch_width, xiao_front_wall_thickness + 2.0)
		.extrude(10.0)
		.translate((
			xiao_center_x - pocket_x / 2 + xiao_ufl_notch_width / 2,
			pocket_y_min - xiao_front_wall_thickness / 2,
			pcb_top_z,
		))
	)
	tub = tub.union(side_block).union(front_stop).cut(cradle_pocket).cut(ufl_notch)
	# Relief under both long edges so the soldered pin stubs don't rock the board
	for sign in (-1, 1):
		channel = (
			cq.Workplane("XY")
			.rect(xiao_pin_channel_width, inner_y_max - pocket_y_min)
			.extrude(xiao_cradle_floor_height + 0.01)
			.translate((
				xiao_center_x + sign * (pocket_x / 2 - xiao_pin_channel_width / 2),
				(inner_y_max + pocket_y_min) / 2,
				base_floor_thickness,
			))
		)
		tub = tub.cut(channel)
	# Clamp bosses either side of the cradle
	boss_top_z = pcb_top_z + xiao_can_height - xiao_clamp_preload
	for sign in (-1, 1):
		boss_x = xiao_center_x + sign * xiao_clamp_boss_offset
		boss = (
			cq.Workplane("XY")
			.circle(xiao_clamp_boss_diameter / 2)
			.extrude(boss_top_z)
			.translate((boss_x, geometry["clamp_center_y"], 0))
		)
		pilot = (
			cq.Workplane("XY")
			.circle(xiao_clamp_pilot_diameter / 2)
			.extrude(boss_top_z)
			.translate((boss_x, geometry["clamp_center_y"], base_floor_thickness + 0.6))
		)
		tub = tub.union(boss).cut(pilot)

	# Boost module and driver perfboard mounts
	boost_mount, boost_pilots = board_mount(
		boost_board_center, boost_board_length, boost_board_width,
		boost_hole_spacing_long, boost_hole_spacing_short, boost_pad_height, base_floor_thickness,
		boost_screw_pilot_diameter,
	)
	perfboard_mount, perfboard_pilots = board_mount(
		perfboard_center, perfboard_length, perfboard_width,
		perfboard_length - 2 * perfboard_hole_inset, perfboard_width - 2 * perfboard_hole_inset,
		perfboard_pad_height, base_floor_thickness,
		perfboard_screw_pilot_diameter,
	)
	tub = tub.union(boost_mount).union(perfboard_mount).cut(boost_pilots).cut(perfboard_pilots)

	# USB-C port through the back wall, hugging the XIAO's receptacle shell
	usb_center_z = pcb_top_z + xiao_usb_shell_height / 2
	usb_slot = (
		cq.Workplane("XZ")
		.center(xiao_center_x, usb_center_z)
		.rect(xiao_usb_shell_width + 2 * usb_port_clearance, xiao_usb_shell_height + 2 * usb_port_clearance)
		.extrude(-(base_wall_thickness + 2))
		.edges("|Y").fillet(1.9)  # USB-C shell is a stadium
		.translate((0, inner_y_max - 1, 0))
	)
	usb_recess = (
		cq.Workplane("XZ")
		.center(xiao_center_x, usb_center_z)
		.rect(usb_recess_width, usb_recess_height)
		.extrude(-(usb_recess_depth + 0.01))
		.edges("|Y").fillet(3.0)
		.translate((0, base_y_max - usb_recess_depth, 0))
	)
	tub = tub.cut(usb_slot).cut(usb_recess)

	# Mode button: actuator hole in the front wall + a square pocket behind it for the 6x6 switch body
	button_hole = (
		cq.Workplane("XZ")
		.center(button_center_x, button_center_z)
		.circle(button_actuator_hole_diameter / 2)
		.extrude(-(base_wall_thickness + 2))
		.translate((0, base_y_min - 1, 0))
	)
	button_holder = (
		cq.Workplane("XZ")
		.center(button_center_x, button_center_z)
		.rect(button_holder_size, button_holder_size)
		.extrude(-button_holder_depth)
		.translate((0, inner_y_min, 0))
	)
	button_pocket = (
		cq.Workplane("XZ")
		.center(button_center_x, button_center_z)
		.rect(button_pocket_size, button_pocket_size)
		.extrude(-button_holder_depth)
		.translate((0, inner_y_min, 0))
	)
	tub = tub.union(button_holder).cut(button_pocket).cut(button_hole)

	# Hex vents in both end walls (X-) and (X+)
	vent_v_min, vent_v_max = 8.0, base_height - 6.0
	end_wall_vents = hex_grid(inner_y_min + 10, inner_y_max - 10, vent_v_min, vent_v_max)
	left_cutter = hex_vent_cutter("YZ", end_wall_vents, base_wall_thickness + 2, base_x_min - 1)
	right_cutter = hex_vent_cutter("YZ", end_wall_vents, base_wall_thickness + 2, base_x_max - base_wall_thickness - 1)
	tub = tub.cut(left_cutter).cut(right_cutter)

	# Hex vents in the front wall, on either side of the button
	front_vents = [
		center for center in hex_grid(inner_x_min + 14, inner_x_max - 14, vent_v_min, vent_v_max)
		if abs(center[0] - button_center_x) > 12
	]
	# The XZ workplane's normal points toward -Y, so start just inside the wall and extrude outward
	front_cutter = hex_vent_cutter("XZ", front_vents, base_wall_thickness + 2, -(base_y_min + base_wall_thickness + 1))
	tub = tub.cut(front_cutter)

	# Decorative groove around the tub, cyberpunk panel-line style
	groove_z = 7.0
	groove_outer = (
		cq.Workplane("XY")
		.rect(base_length + 2, base_width + 2)
		.extrude(1.2)
		.translate((base_center[0], base_center[1], groove_z))
	)
	groove_keep = (
		cq.Workplane("XY")
		.rect(base_length - 1.2, base_width - 1.2)
		.extrude(1.2)
		.edges("|Z").fillet(base_corner_radius - 0.6)
		.translate((base_center[0], base_center[1], groove_z))
	)
	tub = tub.cut(groove_outer.cut(groove_keep))
	return tub


# ============================================================
# Part 5: base lid with module standoffs
# ============================================================

def build_base_lid():
	lid = (
		cq.Workplane("XY")
		.rect(base_length, base_width)
		.extrude(lid_thickness)
		.edges("|Z").fillet(base_corner_radius)
	)
	lid = lid.faces(">Z").edges().chamfer(0.8)
	lid = lid.translate((base_center[0], base_center[1], base_height))

	# Lid screw holes over the corner posts
	post_inset = base_wall_thickness + corner_post_size / 2 + 1.0
	for corner_x, corner_y in [
		(base_x_min + post_inset, base_y_min + post_inset),
		(base_x_max - post_inset, base_y_min + post_inset),
		(base_x_min + post_inset, base_y_max - post_inset),
		(base_x_max - post_inset, base_y_max - post_inset),
	]:
		screw_hole = (
			cq.Workplane("XY")
			.circle(lid_screw_clearance_diameter / 2)
			.extrude(lid_thickness + 2)
			.translate((corner_x, corner_y, base_height - 1))
		)
		lid = lid.cut(screw_hole)

	# The module features (standoffs, wire slot) sit in the module frame, turned onto the base
	standoff_positions = [module_to_base(hole_x, hole_y) for hole_x, hole_y in mounting_holes]
	wire_slot_center = module_to_base(*lid_wire_slot_center)

	# Hex vent field under the module, keeping solid rings around the standoffs
	vent_centers = [
		center for center in hex_grid(-42.0, 58.0, 2.0, 50.0)
		if all(math.hypot(center[0] - hx, center[1] - hy) > standoff_outer_diameter / 2 + 5 for hx, hy in standoff_positions)
	]
	vent_cutter = hex_vent_cutter("XY", vent_centers, lid_thickness + 2, base_height - 1)
	lid = lid.cut(vent_cutter)

	# Wire slot where the LED wires drop down past the plate edge
	wire_slot = (
		cq.Workplane("XY")
		.slot2D(lid_wire_slot_size[0], lid_wire_slot_size[1], angle=module_twist_deg)
		.extrude(lid_thickness + 2)
		.translate((wire_slot_center[0], wire_slot_center[1], base_height - 1))
	)
	lid = lid.cut(wire_slot)

	# Standoffs up to the module's mounting holes, with pilot holes for the original screws
	for hole_x, hole_y in standoff_positions:
		standoff = (
			cq.Workplane("XY")
			.circle(standoff_outer_diameter / 2)
			.extrude(standoff_height)
			.translate((hole_x, hole_y, base_height + lid_thickness))
		)
		# Wider foot so the standoff doesn't snap off at the lid
		foot = (
			cq.Workplane("XY")
			.circle(standoff_outer_diameter / 2 + 2.5)
			.workplane(offset=4.0)
			.circle(standoff_outer_diameter / 2)
			.loft()
			.translate((hole_x, hole_y, base_height + lid_thickness))
		)
		pilot = (
			cq.Workplane("XY")
			.circle(module_screw_pilot_diameter / 2)
			.extrude(module_screw_pilot_depth)
			.translate((hole_x, hole_y, module_plate_bottom_z - module_screw_pilot_depth))
		)
		lid = lid.union(standoff).union(foot).cut(pilot)
	return lid


# ============================================================
# Module proxy (for assembly renders only — not printed)
# ============================================================

def build_module_proxy():
	"""Rough stand-in for the LED module: plate outline (convex hull), boss, and back fin block."""
	outline_points = []
	for corner in module["fin_block_corners_mm"]:
		outline_points.append(corner)
	for point in module["right_edge_points_mm"]:
		outline_points.append(point)
	for hole_x, hole_y in mounting_holes:
		for angle in range(0, 360, 20):
			outline_points.append((hole_x + 4.5 * math.cos(math.radians(angle)), hole_y + 4.5 * math.sin(math.radians(angle))))
	for angle in range(0, 360, 10):
		radius = ellipse_radius_at_angle(boss_major_diameter / 2 + 3, boss_minor_diameter / 2 + 3, boss_major_axis_angle, angle)
		outline_points.append((boss_center[0] + radius * math.cos(math.radians(angle)), boss_center[1] + radius * math.sin(math.radians(angle))))
	points = np.array(outline_points)
	hull = ConvexHull(points)
	hull_outline = [tuple(points[i]) for i in hull.vertices]

	plate = cq.Workplane("XY").polyline(hull_outline).close().extrude(plate_thickness)
	for hole_x, hole_y in mounting_holes:
		plate = plate.cut(cq.Workplane("XY").circle(2.0).extrude(plate_thickness).translate((hole_x, hole_y, 0)))
	# Boss height (11.9 mm) is measured from the plate's top surface
	boss = (
		cq.Workplane("XY")
		.ellipse(boss_major_diameter / 2, boss_minor_diameter / 2, rotation_angle=boss_major_axis_angle)
		.extrude(boss_height_above_plate)
		.translate((boss_center[0], boss_center[1], plate_thickness))
	)
	# Back fins: rough block, ~27 mm deep. Real footprint near the holes is unverified —
	# the fit-test template and a dry fit on the standoffs will confirm clearance.
	back_block = (
		cq.Workplane("XY")
		.rect(100.0, 42.0)
		.extrude(27.0)
		.translate((3.0, 28.0, -27.0))
	)
	proxy = plate.union(boss).union(back_block)
	return proxy.translate((0, 0, module_plate_bottom_z))


def build_electronics_proxies():
	"""Simple boxes for the three boards (renders only), so the interior layout can be checked."""
	terminal_overhang = 2.9
	boost = (
		cq.Workplane("XY")
		.rect(boost_board_length, boost_board_width)
		.extrude(1.6)
		.translate((boost_board_center[0], boost_board_center[1], base_floor_thickness + boost_pad_height))
	)
	# Terminal blocks overhanging both short ends, and the two tall electrolytic caps
	for sign in (-1, 1):
		terminal = (
			cq.Workplane("XY")
			.rect(7.5, 10.0)
			.extrude(10.0)
			.translate((
				boost_board_center[0] + sign * (boost_board_length / 2 - 7.5 / 2 + terminal_overhang),
				boost_board_center[1],
				base_floor_thickness + boost_pad_height + 1.6,
			))
		)
		capacitor = (
			cq.Workplane("XY")
			.circle(4.0)
			.extrude(11.0)
			.translate((
				boost_board_center[0] + sign * 12.0,
				boost_board_center[1] + 8.0,
				base_floor_thickness + boost_pad_height + 1.6,
			))
		)
		boost = boost.union(terminal).union(capacitor)

	perfboard = (
		cq.Workplane("XY")
		.rect(perfboard_length, perfboard_width)
		.extrude(1.6)
		.translate((perfboard_center[0], perfboard_center[1], base_floor_thickness + perfboard_pad_height))
	)
	# Two LM317s standing upright (TO-220 body + tab)
	for offset in (-12.0, 12.0):
		regulator = (
			cq.Workplane("XY")
			.rect(10.2, 4.6)
			.extrude(19.0)
			.translate((perfboard_center[0] + offset, perfboard_center[1] + 10.0, base_floor_thickness + perfboard_pad_height + 1.6))
		)
		perfboard = perfboard.union(regulator)

	return boost, perfboard, build_xiao_proxy()


def build_xiao_proxy():
	"""XIAO ESP32S3 as photographed: PCB, shield can, USB-C shell, U.FL plug, D0–D3 header housing."""
	geometry = xiao_geometry()
	pcb_y_min, pcb_y_max = geometry["pcb_y_min"], geometry["pcb_y_max"]
	pcb_top_z = geometry["pcb_top_z"]
	x_min = xiao_center_x - xiao_board_width / 2

	def box(x0, x1, y0, y1, z0, z1):
		return (
			cq.Workplane("XY")
			.rect(x1 - x0, y1 - y0)
			.extrude(z1 - z0)
			.translate(((x0 + x1) / 2, (y0 + y1) / 2, z0))
		)

	pcb = box(x_min, x_min + xiao_board_width, pcb_y_min, pcb_y_max, geometry["pcb_bottom_z"], pcb_top_z)
	can = box(xiao_center_x - 6.1, xiao_center_x + 6.1, pcb_y_min + 3.0, pcb_y_min + 13.8, pcb_top_z, pcb_top_z + xiao_can_height)
	usb = box(
		xiao_center_x - xiao_usb_shell_width / 2, xiao_center_x + xiao_usb_shell_width / 2,
		pcb_y_max - 7.3, pcb_y_max + xiao_usb_overhang,
		pcb_top_z, pcb_top_z + xiao_usb_shell_height,
	)
	ufl = box(x_min + 2.5, x_min + 6.4, pcb_y_min - 2.0, pcb_y_min + 3.3, pcb_top_z, pcb_top_z + 2.5)
	header = box(x_min, x_min + 2.5, pcb_y_min + 9.3, pcb_y_max - 0.5, pcb_top_z, pcb_top_z + 2.5)
	return pcb.union(can).union(usb).union(ufl).union(header)


# ============================================================
# Part 6: XIAO hold-down bar
# ============================================================

def build_xiao_clamp():
	"""
	Bar across the XIAO's shield can, screwed to the two bosses beside the cradle.
	Built in place (bottom face on the boss tops) so it can be checked against the tub and proxy.
	"""
	geometry = xiao_geometry()
	center_y = geometry["clamp_center_y"]
	bottom_z = geometry["pcb_top_z"] + xiao_can_height - xiao_clamp_preload
	span = 2 * xiao_clamp_boss_offset
	bar = (
		cq.Workplane("XY")
		.rect(span, xiao_clamp_width)
		.extrude(xiao_clamp_thickness)
	)
	for sign in (-1, 1):
		ear = cq.Workplane("XY").circle(xiao_clamp_boss_diameter / 2).extrude(xiao_clamp_thickness).translate((sign * xiao_clamp_boss_offset, 0, 0))
		hole = cq.Workplane("XY").circle(xiao_clamp_screw_clearance / 2).extrude(xiao_clamp_thickness).translate((sign * xiao_clamp_boss_offset, 0, 0))
		bar = bar.union(ear).cut(hole)
	return bar.translate((xiao_center_x, center_y, bottom_z))


# ============================================================
# Part 7: button retainer caps
# ============================================================

def build_button_cap(clearance, notches):
	"""
	One cap in print orientation: bar on the bed, sleeve walls up. Installed, the bar is against
	the switch's back and the sleeve slides over the holder block.
	"""
	inner = button_holder_size + 2 * clearance
	outer = inner + 2 * button_cap_wall
	height = button_cap_bar_thickness + button_cap_sleeve_depth
	cap = (
		cq.Workplane("XY").rect(outer, outer).extrude(height).edges("|Z").fillet(1.0)
		.cut(cq.Workplane("XY").rect(inner, inner).extrude(height).translate((0, 0, button_cap_bar_thickness)))
	)
	# Open the back except the bar, so the switch legs and wires come straight out
	for sign in (-1, 1):
		window_width = (inner - button_cap_bar_width) / 2
		window = (
			cq.Workplane("XY").rect(inner, window_width).extrude(button_cap_bar_thickness)
			.translate((0, sign * (button_cap_bar_width / 2 + window_width / 2), 0))
		)
		cap = cap.cut(window)
	# Fit marks: notches in the top rim of one wall
	for index in range(notches):
		notch = (
			cq.Workplane("XY").rect(0.8, button_cap_wall + 1).extrude(0.8)
			.translate(((index - (notches - 1) / 2) * 1.8, outer / 2 - button_cap_wall / 2, height - 0.8))
		)
		cap = cap.cut(notch)
	return cap


def build_button_caps():
	"""All fit variants side by side on one plate."""
	caps = None
	pitch = button_holder_size + 2 * button_cap_wall + 2 * max(button_cap_fits) + 4.0
	for index, clearance in enumerate(button_cap_fits):
		cap = build_button_cap(clearance, index + 1).translate(((index - 1) * pitch, 0, 0))
		caps = cap if caps is None else caps.union(cap)
	return caps


# ============================================================
# Export
# ============================================================

def export_part(workplane, name, print_rotation=None):
	"""Write STL + 3MF + STEP. print_rotation=(axis, degrees) puts the part in print orientation."""
	shape = workplane
	if print_rotation is not None:
		axis, degrees = print_rotation
		shape = shape.rotate((0, 0, 0), axis, degrees)
	# Drop onto the build plate at Z=0
	bounding_box = shape.val().BoundingBox()
	shape = shape.translate((0, 0, -bounding_box.zmin))
	for extension in ("stl", "step"):
		cq.exporters.export(shape, str(OUTPUT_DIRECTORY / f"{name}.{extension}"))
	write_welded_3mf(shape, OUTPUT_DIRECTORY / f"{name}.3mf")
	return shape


def write_welded_3mf(shape, path, tolerance=0.1, angular_tolerance=0.1):
	"""
	3MF with shared vertices. CadQuery's own 3MF exporter gives every B-rep face its own copy
	of its edge vertices, and Bambu Studio slices that unstitched mesh as-is: small holes
	(pilots) come out filled at random. STL import gets welded by the slicer, 3MF doesn't.
	"""
	import zipfile

	vertices, triangles = shape.val().tessellate(tolerance, angular_tolerance)
	points = np.array([(v.x, v.y, v.z) for v in vertices])
	_, first_index, welded_index = np.unique(np.round(points, 5), axis=0, return_index=True, return_inverse=True)
	welded_index = welded_index.ravel()
	welded_points = points[first_index]
	faces = welded_index[np.array(triangles)]
	faces = faces[(faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])]

	vertex_xml = "".join(f'<vertex x="{x:.5f}" y="{y:.5f}" z="{z:.5f}"/>' for x, y, z in welded_points)
	triangle_xml = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in faces)
	model_xml = (
		'<?xml version="1.0" encoding="UTF-8"?>\n'
		'<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
		f'<resources><object id="1" type="model"><mesh><vertices>{vertex_xml}</vertices>'
		f'<triangles>{triangle_xml}</triangles></mesh></object></resources>'
		'<build><item objectid="1"/></build></model>'
	)
	content_types = (
		'<?xml version="1.0" encoding="UTF-8"?>\n'
		'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
		'<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
		'<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
		'</Types>'
	)
	relationships = (
		'<?xml version="1.0" encoding="UTF-8"?>\n'
		'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
		'<Relationship Target="/3D/3dmodel.model" Id="rel0" '
		'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>'
	)
	with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as package:
		package.writestr("[Content_Types].xml", content_types)
		package.writestr("_rels/.rels", relationships)
		package.writestr("3D/3dmodel.model", model_xml)


def main():
	OUTPUT_DIRECTORY.mkdir(exist_ok=True)

	fit_rings = build_fit_test_rings()
	fit_template = build_fit_test_template()
	diffuser_cap = build_diffuser_cap()
	base_tub = build_base_tub()
	base_lid = build_base_lid()
	xiao_clamp = build_xiao_clamp()

	export_part(fit_rings, "01_fit_test_rings")
	export_part(fit_template, "02_fit_test_template")
	export_part(build_hole_gauge(), "02b_hole_gauge")
	# Cap prints upside down (closed top on the textured plate = frosted face, no supports)
	export_part(diffuser_cap, "03_diffuser_cap", print_rotation=((1, 0, 0), 180))
	export_part(base_tub, "04_base_tub")
	export_part(base_lid, "05_base_lid")
	export_part(xiao_clamp, "06_xiao_clamp")
	export_part(build_button_caps(), "07_button_cap")

	# Assembly (STEP only) for viewing in Fusion
	twist_axis = ((base_center[0], base_center[1], 0), (base_center[0], base_center[1], 1))
	cap_on_module = diffuser_cap.translate((0, 0, module_plate_bottom_z + plate_thickness)).rotate(*twist_axis, module_twist_deg)
	module_on_lid = build_module_proxy().rotate(*twist_axis, module_twist_deg)
	assembly = (
		cq.Assembly(name="cyberlamp")
		.add(base_tub, name="base_tub", color=cq.Color(0.15, 0.15, 0.17))
		.add(base_lid, name="base_lid", color=cq.Color(0.2, 0.2, 0.22))
		.add(xiao_clamp, name="xiao_clamp", color=cq.Color(0.2, 0.2, 0.22))
		.add(build_xiao_proxy(), name="xiao_proxy", color=cq.Color(0.1, 0.3, 0.6))
		.add(module_on_lid, name="led_module_proxy", color=cq.Color(0.75, 0.75, 0.78))
		.add(cap_on_module, name="diffuser_cap", color=cq.Color(1.0, 0.65, 0.2))
	)
	assembly.save(str(OUTPUT_DIRECTORY / "00_assembly.step"))

	print("Module plate sits", round(module_plate_bottom_z, 1), "mm above the desk")
	print("Overall height ≈", round(module_plate_bottom_z + plate_thickness + cap_inner_height + cap_top_thickness, 1), "mm")


if __name__ == "__main__":
	main()
