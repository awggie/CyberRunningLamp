"""
Hole-by-hole layout for the CyberLamp driver perfboard (70 x 50 mm, PROTO-004).

The layout is defined once here, checked, and drawn into docs/perfboard.html:
	python3 docs/perfboard_layout.py

Checks run before anything is written (the script exits on any failure):
	1. Connectivity: every net (buses, solder bridges, wires) must match the
	   README schematic exactly: nothing missing, nothing extra.
	2. One lead per hole.
	3. Part bodies don't collide and stay on the board.
	4. Report (not fail): adjacent soldered holes on different nets, worst first,
	   so the risky spots can be called out on the page.

Board grid (as printed on the board): columns A–R across the 50 mm side,
rows 1–24 along the 70 mm side. In the base the board sits with row 24 at the
right (toward the boost module) and column A at the front (toward the button).
Drawings use that orientation: back edge (column R) at the top.
"""

import html
import itertools
import math
import sys
from pathlib import Path

PITCH = 2.54
COLUMNS = "ABCDEFGHIJKLMNOPQR"
ROWS = range(1, 25)
BOARD_W, BOARD_L = 50.03, 70.02            # mm: across columns, along rows
COL_MARGIN = (BOARD_W - 17 * PITCH) / 2    # board edge to column A / R hole centers
ROW_MARGIN = (BOARD_L - 23 * PITCH) / 2    # board edge to row 1 / 24 hole centers


def hole(name):
	"""'C14' -> (column index 0–17, row 1–24)."""
	column, row = name[0], int(name[1:])
	assert column in COLUMNS and row in ROWS, name
	return COLUMNS.index(column), row


def hole_mm(name):
	"""Hole center in board mm: x along rows (left→right), y across columns (front→back)."""
	column_index, row = hole(name)
	return ROW_MARGIN + (row - 1) * PITCH, COL_MARGIN + column_index * PITCH


def span(column, first_row, last_row):
	return [f"{column}{row}" for row in range(first_row, last_row + 1)]


def chain(*names):
	"""Solder bridges between consecutive holes: chain('A1','A2','A3')."""
	return list(zip(names, names[1:]))


# ============================================================
# Layout
# ============================================================

# Components: ref -> dict(kind, value, pins {pin: hole}, plus body info)
# Upright resistors: 'body' is the hole the resistor body stands over; the other lead loops over.
components = {}
bridges = []      # solder-side bridges between adjacent holes (blob or bent lead)
wires = []        # insulated hookup wire, soldered pad to pad (on the solder side)
buses = {
	"GND": span("A", 1, 22),     # bare tinned wire along the front edge
	"+30 V": span("R", 1, 21),   # bare tinned wire along the back edge
}
traces = {
	# Bare wire along row 10 from each bus in to the capacitor
	"GND": span("A", 10, 10) + [f"{c}10" for c in "BCDEFGHI"],
	"+30 V": [f"{c}10" for c in "KLMNOPQR"],
}


def upright(ref, value, lead_a, lead_b, body):
	components[ref] = dict(kind="resistor", value=value, pins={"1": lead_a, "2": lead_b}, body=body)


def channel(name, row_offset):
	"""One driver channel. Rows are relative to row_offset (amber 0, white 11)."""
	def h(column, row):
		return f"{column}{row + row_offset}"

	tag = name[0].upper()   # A / W
	# Q1 2N3904, flat face toward the front edge: E-B-C left to right
	components[f"Q1{tag}"] = dict(kind="to92", value="2N3904", pins={"E": h("C", 3), "B": h("C", 4), "C": h("C", 5)}, flat="front")
	bridges.extend(chain(h("C", 3), h("B", 3), h("A", 3)))              # E -> GND bus
	upright(f"R2{tag}", "100k", h("A", 4), h("B", 4), body=h("A", 4))   # base -> GND
	bridges.extend(chain(h("B", 4), h("C", 4)))
	bridges.extend(chain(h("C", 4), h("D", 4), h("E", 4)))
	upright(f"R1{tag}", "4.7k", h("E", 4), h("F", 4), body=h("F", 4))   # signal -> base
	bridges.extend(chain(h("C", 5), h("C", 6)))                         # collector tap
	# R3 = two 4.7k in parallel: collector -> Q2 base
	upright(f"R3{tag}a", "4.7k", h("N", 7), h("M", 7), body=h("M", 7))
	upright(f"R3{tag}b", "4.7k", h("N", 5), h("M", 5), body=h("M", 5))
	bridges.extend(chain(h("M", 5), h("M", 6), h("M", 7)))
	bridges.extend(chain(h("N", 5), h("N", 6), h("N", 7)))
	bridges.extend(chain(h("P", 7), h("O", 7), h("N", 7)))
	wires.append((h("C", 6), h("M", 6), f"{name}: Q1 collector → R3 pair"))
	# Q2 2N5401, flat face toward the back edge (so E-B-C reads right to left from the front)
	components[f"Q2{tag}"] = dict(kind="to92", value="2N5401", pins={"C": h("P", 6), "B": h("P", 7), "E": h("P", 8)}, flat="back")
	bridges.extend(chain(h("P", 8), h("Q", 8), h("R", 8)))              # E -> +30 bus
	upright(f"R4{tag}", "4.7k", h("R", 7), h("Q", 7), body=h("R", 7))   # +30 -> Q2 base
	bridges.extend(chain(h("Q", 7), h("P", 7)))
	# U1 LM317, tab toward the back edge: ADJ-OUT-IN left to right
	components[f"U1{tag}"] = dict(kind="to220", value="LM317", pins={"ADJ": h("P", 2), "OUT": h("P", 3), "IN": h("P", 4)})
	bridges.extend(chain(h("P", 4), h("P", 5), h("P", 6)))              # IN <- Q2 collector
	# R5 = 3.3 + 3.3 in series, OUT -> ADJ
	bridges.extend(chain(h("P", 3), h("O", 3), h("N", 3)))
	upright(f"R5{tag}a", "3.3", h("N", 3), h("M", 3), body=h("M", 3))
	bridges.extend(chain(h("M", 3), h("M", 2), h("M", 1)))
	upright(f"R5{tag}b", "3.3", h("M", 1), h("N", 1), body=h("M", 1))
	bridges.extend(chain(h("N", 1), h("O", 1), h("O", 2), h("P", 2)))   # -> ADJ


channel("amber", 0)
channel("white", 11)

# White only: R6 = 4 x 10 ohm in series from ADJ to the LED output
upright("R6a", "10", "K13", "J13", body="J13")
bridges.extend(chain("J13", "J14", "J15"))
upright("R6b", "10", "J15", "K15", body="J15")
bridges.extend(chain("K15", "K16", "K17"))
upright("R6c", "10", "K17", "J17", body="J17")
bridges.extend(chain("J17", "J18", "J19"))
upright("R6d", "10", "J19", "K19", body="J19")
wires.append(("O13", "K13", "white: LM317 ADJ → R6 chain"))

# Rail capacitor across the buses (via the row-10 traces)
components["C1"] = dict(kind="cap", value="47–100 µF ≥50 V", pins={"-": "I10", "+": "K10"})

# Connectors along the right edge (row 24), wire entries facing the right edge
components["J3"] = dict(kind="term", value="3-pin screw terminal → LED module", pins={"AMB": "B24", "WHT": "D24", "GND": "F24"})
components["J1"] = dict(kind="term", value="2-pin screw terminal ← XL6019 OUT", pins={"GND": "I24", "+30": "K24"})
components["J2"] = dict(kind="header", value="3-pin female header ← XIAO", pins={"D0": "O24", "D1": "P24", "D3": "Q24"})
components["BTN"] = dict(kind="pads", value="button wires", pins={"D3": "Q22", "GND": "A22"})
bridges.extend(chain("Q22", "Q23", "Q24"))

wires.extend([
	("O2", "B24", "amber: LM317 ADJ → J3 amber"),
	("K19", "D24", "white: R6 chain → J3 white"),
	("F24", "A21", "J3 GND → GND bus"),
	("I24", "A20", "J1 GND → GND bus"),
	("K24", "R21", "J1 +30 V → +30 V bus"),
	("O24", "F4", "J2 D0 → amber R1"),
	("P24", "F15", "J2 D1 → white R1"),
])

# ============================================================
# Expected netlist (README per-channel schematic)
# ============================================================

expected = {
	"GND": {"Q1A.E", "R2A.1", "Q1W.E", "R2W.1", "C1.-", "J3.GND", "J1.GND", "BTN.GND"},
	"+30 V": {"Q2A.E", "R4A.1", "Q2W.E", "R4W.1", "C1.+", "J1.+30"},
	"D3": {"J2.D3", "BTN.D3"},
	"white out": {"R6d.2", "J3.WHT"},
	"R6 1-2": {"R6a.2", "R6b.1"}, "R6 2-3": {"R6b.2", "R6c.1"}, "R6 3-4": {"R6c.2", "R6d.1"},
}
for tag, name in (("A", "amber"), ("W", "white")):
	expected[f"{name} D in"] = {f"J2.{'D0' if tag == 'A' else 'D1'}", f"R1{tag}.2"}
	expected[f"{name} Q1 base"] = {f"Q1{tag}.B", f"R1{tag}.1", f"R2{tag}.2"}
	expected[f"{name} Q1 collector"] = {f"Q1{tag}.C", f"R3{tag}a.2", f"R3{tag}b.2"}
	expected[f"{name} Q2 base"] = {f"Q2{tag}.B", f"R3{tag}a.1", f"R3{tag}b.1", f"R4{tag}.2"}
	expected[f"{name} LM317 IN"] = {f"Q2{tag}.C", f"U1{tag}.IN"}
	expected[f"{name} LM317 OUT"] = {f"U1{tag}.OUT", f"R5{tag}a.1"}
	expected[f"{name} R5 mid"] = {f"R5{tag}a.2", f"R5{tag}b.1"}
adj_amber = {"U1A.ADJ", "R5Ab.2", "J3.AMB"}
adj_white = {"U1W.ADJ", "R5Wb.2", "R6a.1"}
expected["amber ADJ / out"] = adj_amber
expected["white ADJ"] = adj_white

# ============================================================
# Checks
# ============================================================

problems = []

# Union-find over holes
parent = {}


def find(node):
	parent.setdefault(node, node)
	while parent[node] != node:
		parent[node] = parent[parent[node]]
		node = parent[node]
	return node


def union(a, b):
	parent[find(a)] = find(b)


for a, b in bridges:
	(ca, ra), (cb, rb) = hole(a), hole(b)
	if abs(ca - cb) + abs(ra - rb) != 1:
		problems.append(f"bridge {a}-{b} is not between adjacent holes")
	union(a, b)
for _, members in list(buses.items()) + list(traces.items()):
	for a, b in zip(members, members[1:]):
		union(a, b)
for a, b, _ in wires:
	union(a, b)

# One lead per hole
lead_holes = {}
for ref, part in components.items():
	for pin, where in part["pins"].items():
		if where in lead_holes:
			problems.append(f"{where} has two leads: {lead_holes[where]} and {ref}.{pin}")
		lead_holes[where] = f"{ref}.{pin}"

# Connectivity
actual = {}
for ref, part in components.items():
	for pin, where in part["pins"].items():
		actual.setdefault(find(where), set()).add(f"{ref}.{pin}")
actual_sets = {frozenset(s) for s in actual.values()}
expected_sets = {frozenset(s) for s in expected.values()}
for name, pins in expected.items():
	if frozenset(pins) not in actual_sets:
		problems.append(f"net '{name}' is wrong: expected {sorted(pins)}")
for pins in actual_sets - expected_sets:
	problems.append(f"unexpected net: {sorted(pins)}")

# Bodies (mm), as polygons approximated by rectangles/circles, for overlap checks


def body_shapes(ref, part):
	"""Return list of ('circle', cx, cy, r) / ('rect', x0, y0, x1, y1)."""
	kind = part["kind"]
	if kind == "resistor":
		cx, cy = hole_mm(part["body"])
		return [("circle", cx, cy, 1.6)]
	if kind == "cap":
		(xa, ya), (xb, yb) = hole_mm(part["pins"]["-"]), hole_mm(part["pins"]["+"])
		return [("circle", (xa + xb) / 2, (ya + yb) / 2, 4.0)]
	pin_points = [hole_mm(h) for h in part["pins"].values()]
	xs = [p[0] for p in pin_points]
	ys = [p[1] for p in pin_points]
	if kind == "to92":       # 4.8 wide; flat face 1.3 mm from the leg line, round back 2.4 mm the other way
		y = ys[0]
		front, back = (y - 1.3, y + 2.4) if part["flat"] == "front" else (y - 2.4, y + 1.3)
		return [("rect", min(xs) - 2.4 + 2.54, front, max(xs) + 2.4 - 2.54, back)]
	if kind == "to220":      # 10.2 wide; front face 2.2 mm ahead of the legs, tab 2.3 mm behind
		middle = sorted(xs)[1]
		return [("rect", middle - 5.1, ys[0] - 2.2, middle + 5.1, ys[0] + 2.3)]
	if kind == "term":       # 5 mm pitch block, 7.6 mm deep, pins centered in its depth
		return [("rect", xs[0] - 3.8, min(ys) - 2.5, xs[0] + 3.8, max(ys) + 2.5)]
	if kind == "header":
		return [("rect", xs[0] - 1.25, min(ys) - 1.27, xs[0] + 1.25, max(ys) + 1.27)]
	return []


def shapes_overlap(a, b):
	def as_rect(s):
		if s[0] == "rect":
			return s[1:]
		_, cx, cy, r = s
		return (cx - r, cy - r, cx + r, cy + r)

	if a[0] == b[0] == "circle":
		return math.hypot(a[1] - b[1], a[2] - b[2]) < a[3] + b[3] - 0.05
	if a[0] == "circle" or b[0] == "circle":
		circle, rect = (a, b) if a[0] == "circle" else (b, a)
		_, cx, cy, r = circle
		x0, y0, x1, y1 = rect[1:]
		nx, ny = min(max(cx, x0), x1), min(max(cy, y0), y1)
		return math.hypot(cx - nx, cy - ny) < r - 0.05
	ax0, ay0, ax1, ay1 = as_rect(a)
	bx0, by0, bx1, by1 = as_rect(b)
	return ax0 < bx1 - 0.05 and bx0 < ax1 - 0.05 and ay0 < by1 - 0.05 and by0 < ay1 - 0.05


shapes = {ref: body_shapes(ref, part) for ref, part in components.items()}
for (ref_a, sa), (ref_b, sb) in itertools.combinations(shapes.items(), 2):
	if any(shapes_overlap(x, y) for x in sa for y in sb):
		problems.append(f"bodies collide: {ref_a} and {ref_b}")
for ref, shape_list in shapes.items():
	for s in shape_list:
		x0, y0, x1, y1 = (s[1] - s[3], s[2] - s[3], s[1] + s[3], s[2] + s[3]) if s[0] == "circle" else s[1:]
		if x0 < -0.5 or y0 < -0.5 or x1 > BOARD_L + 0.5 or y1 > BOARD_W + 0.5:
			problems.append(f"{ref} body runs off the board")

if problems:
	print("Layout check FAILED:")
	for p in problems:
		print("  -", p)
	sys.exit(1)

# Net name per hole (for adjacency report and coloring)
hole_net = {}
for name, pins in expected.items():
	for ref_pin in pins:
		ref, pin = ref_pin.split(".")
		hole_net[find(components[ref]["pins"][pin])] = name
soldered = set(lead_holes) | {h for b in bridges for h in b} | {h for w in wires for h in w[:2]}
soldered |= {h for members in list(buses.values()) + list(traces.values()) for h in members}


def net_of(h):
	return hole_net.get(find(h))


risky = []
for h in soldered:
	c, r = hole(h)
	for dc, dr in ((1, 0), (0, 1)):
		if 0 <= c + dc < 18 and r + dr in ROWS:
			n = f"{COLUMNS[c + dc]}{r + dr}"
			if n in soldered and net_of(h) != net_of(n):
				pair = {net_of(h), net_of(n)}
				severity = 3 if "+30 V" in pair and ({"GND"} & pair or any("D" in (x or "") and "in" in (x or "") for x in pair)) else (2 if "+30 V" in pair else 1)
				risky.append((severity, h, n, net_of(h), net_of(n)))
risky.sort(reverse=True)
print(f"Layout check passed: {len(expected)} nets, {len(components)} parts, {len(bridges)} bridges, {len(wires)} wires.")
print(f"Adjacent soldered holes on different nets: {len(risky)} "
	f"(+30 V next to GND or a XIAO signal: {sum(1 for r in risky if r[0] == 3)})")
for item in risky[:8]:
	print("  ", item)

# ============================================================
# Drawing
# ============================================================

SCALE = 9.0          # px per mm
PAD = 46             # px around the board for labels
NET_CLASS = {"GND": "n-gnd", "+30 V": "n-30", "amber D in": "n-d0", "white D in": "n-d1", "D3": "n-d3"}


def net_class(h):
	name = net_of(h) or ""
	if name in NET_CLASS:
		return NET_CLASS[name]
	if name.startswith("amber"):
		return "n-amb"
	if name.startswith("white") or name.startswith("R6"):
		return "n-wht"
	return "n-other"


def to_px(x_mm, y_mm, mirrored):
	x = BOARD_L - x_mm if mirrored else x_mm
	return PAD + x * SCALE, PAD + (BOARD_W - y_mm) * SCALE   # back edge (high y) at the top


def board_svg(side):
	mirrored = side == "solder"
	width, height = BOARD_L * SCALE + 2 * PAD, BOARD_W * SCALE + 2 * PAD
	out = [f'<svg viewBox="0 0 {width:.0f} {height:.0f}" role="img" aria-label="Perfboard {side} side">']
	x0, y0 = to_px(0, BOARD_W, False)
	out.append(f'<rect class="pcb" x="{x0:.1f}" y="{y0:.1f}" width="{BOARD_L * SCALE:.1f}" height="{BOARD_W * SCALE:.1f}" rx="4"/>')
	# grid labels
	for ci, c in enumerate(COLUMNS):
		x, y = to_px(-1.9 if not mirrored else BOARD_L + 1.9, COL_MARGIN + ci * PITCH, mirrored)
		x, y = to_px(-0.0, COL_MARGIN + ci * PITCH, mirrored)
		lx = PAD - 14 if not mirrored else PAD + BOARD_L * SCALE + 14
		out.append(f'<text class="lbl" x="{lx:.1f}" y="{y + 4:.1f}" text-anchor="middle">{c}</text>')
	for r in ROWS:
		x, _ = to_px(ROW_MARGIN + (r - 1) * PITCH, 0, mirrored)
		out.append(f'<text class="lbl" x="{x:.1f}" y="{PAD - 12}" text-anchor="middle">{r}</text>')
	# edge captions
	cx = PAD + BOARD_L * SCALE / 2
	out.append(f'<text class="cap" x="{cx:.1f}" y="{PAD - 28}" text-anchor="middle">back edge · +30 V bus (column R)</text>')
	out.append(f'<text class="cap" x="{cx:.1f}" y="{height - 14:.1f}" text-anchor="middle">front edge · GND bus (column A) · toward the button</text>')
	edge_text = "→ boost module side" if not mirrored else "boost module side ←"
	edge_x = PAD + BOARD_L * SCALE - 4 if not mirrored else PAD + 4
	out.append(f'<text class="cap" x="{edge_x:.1f}" y="{PAD + BOARD_W * SCALE + 16:.1f}" text-anchor="{"end" if not mirrored else "start"}">{edge_text}</text>')

	def hx(h):
		return to_px(*hole_mm(h), mirrored)

	# solder side: buses, traces, bridges, wires
	if mirrored:
		for name, members in list(buses.items()) + list(traces.items()):
			cls = "n-gnd" if name == "GND" else "n-30"
			pts = " ".join(f"{hx(h)[0]:.1f},{hx(h)[1]:.1f}" for h in members)
			out.append(f'<polyline class="bus {cls}" points="{pts}"/>')
		for a, b in bridges:
			(xa, ya), (xb, yb) = hx(a), hx(b)
			out.append(f'<line class="bridge {net_class(a)}" x1="{xa:.1f}" y1="{ya:.1f}" x2="{xb:.1f}" y2="{yb:.1f}"/>')
		for a, b, _ in wires:
			(xa, ya), (xb, yb) = hx(a), hx(b)
			mx, my = (xa + xb) / 2, (ya + yb) / 2 - 10
			out.append(f'<path class="wire {net_class(a)}" d="M{xa:.1f},{ya:.1f} Q{mx:.1f},{my:.1f} {xb:.1f},{yb:.1f}"/>')
	# holes
	for c in COLUMNS:
		for r in ROWS:
			h = f"{c}{r}"
			x, y = hx(h)
			cls = "hole used" if h in soldered and mirrored else "hole"
			out.append(f'<circle class="{cls}" cx="{x:.1f}" cy="{y:.1f}" r="3.4"/>')
	# component side: bodies and leads
	if not mirrored:
		for ref, part in components.items():
			for s in shapes[ref]:
				if s[0] == "circle":
					x, y = to_px(s[1], s[2], False)
					cls = "body cap" if part["kind"] == "cap" else "body res"
					out.append(f'<circle class="{cls}" cx="{x:.1f}" cy="{y:.1f}" r="{s[3] * SCALE:.1f}"/>')
				else:
					xa, ya = to_px(s[1], s[4], False)
					xb, yb = to_px(s[3], s[2], False)
					out.append(f'<rect class="body {part["kind"]}" x="{xa:.1f}" y="{ya:.1f}" width="{xb - xa:.1f}" height="{yb - ya:.1f}" rx="2"/>')
			if part["kind"] == "resistor":
				(xa, ya), (xb, yb) = hx(part["pins"]["1"]), hx(part["pins"]["2"])
				out.append(f'<line class="lead" x1="{xa:.1f}" y1="{ya:.1f}" x2="{xb:.1f}" y2="{yb:.1f}"/>')
			for pin, h in part["pins"].items():
				x, y = hx(h)
				out.append(f'<circle class="pinmark {net_class(h)}" cx="{x:.1f}" cy="{y:.1f}" r="3.6"/>')
			# label
			if part["kind"] == "resistor":
				x, y = hx(part["body"])
				out.append(f'<text class="ref" x="{x:.1f}" y="{y + 3.5:.1f}" text-anchor="middle">{ref}</text>')
			else:
				pts = [hx(h) for h in part["pins"].values()]
				x = sum(p[0] for p in pts) / len(pts)
				y = sum(p[1] for p in pts) / len(pts)
				dy = {"to92": 0, "to220": 0, "cap": 4, "term": -14, "header": -14, "pads": -12}[part["kind"]]
				if part["kind"] != "pads":
					out.append(f'<text class="ref big" x="{x:.1f}" y="{y + dy:.1f}" text-anchor="middle">{ref}</text>')
				if part["kind"] in ("to92", "to220"):
					for pin, h in part["pins"].items():
						px, py = hx(h)
						out.append(f'<text class="pinlbl" x="{px:.1f}" y="{py + 15:.1f}" text-anchor="middle">{pin}</text>')
				if part["kind"] in ("term", "header", "pads", "cap"):
					for pin, h in part["pins"].items():
						px, py = hx(h)
						anchor, dx = ("end", -8) if part["kind"] != "pads" else ("start", 8)
						text = f"BTN {pin}" if part["kind"] == "pads" else pin
						out.append(f'<text class="pinlbl" x="{px + dx:.1f}" y="{py + 4:.1f}" text-anchor="{anchor}">{html.escape(text)}</text>')
	out.append("</svg>")
	return "\n".join(out)


def placement_rows():
	order = ["J1", "J2", "J3", "BTN", "C1", "U1A", "Q2A", "Q1A", "U1W", "Q2W", "Q1W"]
	notes = {
		"to92": lambda p: f"flat face toward the {p['flat']} edge",
		"to220": lambda p: "metal tab toward the back edge (column R)",
		"term": lambda p: "wire openings face the right edge",
		"header": lambda p: "",
		"cap": lambda p: "long leg (+) in K10",
		"pads": lambda p: "solder the button's two wires here",
	}
	rows = []
	for ref in order:
		part = components[ref]
		pins = ", ".join(f"{pin} {h}" for pin, h in part["pins"].items())
		rows.append((ref, part["value"], pins, notes[part["kind"]](part)))
	resistor_refs = sorted((r for r, p in components.items() if p["kind"] == "resistor"), key=lambda r: (r[:2], r))
	for ref in resistor_refs:
		part = components[ref]
		other = part["pins"]["2"] if part["body"] == part["pins"]["1"] else part["pins"]["1"]
		rows.append((ref, f"{part['value']} Ω", f"{part['body']} + {other}", f"body stands over {part['body']}"))
	return rows


def table(headers, rows):
	head = "".join(f"<th>{h}</th>" for h in headers)
	body = "".join("<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in row) + "</tr>" for row in rows)
	return f'<div class="tbl"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def bridge_groups():
	"""Group bridges into runs per net for a readable list."""
	groups = {}
	for a, b in bridges:
		groups.setdefault(net_of(a) or "?", []).append(f"{a}–{b}")
	return [(net, ", ".join(items)) for net, items in groups.items()]


risky_rows = [(f"{a} / {b}", f"{na} / {nb}") for sev, a, b, na, nb in risky if sev >= 2][:10]

page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CyberLamp Perfboard</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;600&family=IBM+Plex+Sans:wght@400;500;600;700&display=swap">
<style>
:root {{
  --bg: #eef1f4; --panel: #ffffff; --ink: #1b2430; --muted: #5b6676; --rule: #c9d0d8; --accent: #b8680a;
  --pcb: #d9eadf; --hole: #ffffff; --holeused: #c9a86a;
  --n30: #d0342c; --ngnd: #1b2430; --namb: #c8740a; --nwht: #2378b5; --nd0: #c8740a; --nd1: #2378b5; --nd3: #2e9a5a; --nother: #7b4fd6;
  --sans: "IBM Plex Sans", system-ui, sans-serif; --mono: "IBM Plex Mono", ui-monospace, Menlo, monospace;
}}
@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{
  --bg: #12161c; --panel: #1a2029; --ink: #e6ebf1; --muted: #9aa5b3; --rule: #2e3744; --accent: #f0a23b;
  --pcb: #1d3328; --hole: #12161c; --holeused: #b8955a;
  --n30: #ff5a4f; --ngnd: #e6ebf1; --namb: #f0a23b; --nwht: #4fb0f0; --nd0: #f0a23b; --nd1: #4fb0f0; --nd3: #4fcf86; --nother: #a585ff; color-scheme: dark }} }}
:root[data-theme="dark"] {{
  --bg: #12161c; --panel: #1a2029; --ink: #e6ebf1; --muted: #9aa5b3; --rule: #2e3744; --accent: #f0a23b;
  --pcb: #1d3328; --hole: #12161c; --holeused: #b8955a;
  --n30: #ff5a4f; --ngnd: #e6ebf1; --namb: #f0a23b; --nwht: #4fb0f0; --nd0: #f0a23b; --nd1: #4fb0f0; --nd3: #4fcf86; --nother: #a585ff; color-scheme: dark }}
body {{ margin: 0; background: var(--bg); color: var(--ink); font-family: var(--sans); font-size: 15px; line-height: 1.55; }}
.wrap {{ max-width: 1080px; margin: 0 auto; padding: 32px 16px 64px; display: grid; gap: 36px; }}
header {{ display: grid; gap: 8px; }}
.eyebrow {{ font-family: var(--mono); font-size: 12px; letter-spacing: .08em; text-transform: uppercase; color: var(--accent); }}
h1 {{ font-size: clamp(28px, 5vw, 40px); line-height: 1.1; margin: 0; }}
h2 {{ font-size: 21px; margin: 0; }}
p {{ margin: 0; max-width: 72ch; }}
.lede {{ color: var(--muted); }}
section {{ display: grid; gap: 14px; min-width: 0; }}
.sheet {{ background: var(--panel); border: 1px solid var(--rule); border-radius: 6px; overflow-x: auto; }}
.sheet svg {{ display: block; width: 100%; min-width: 720px; height: auto; }}
.tbl {{ overflow-x: auto; border: 1px solid var(--rule); border-radius: 6px; background: var(--panel); }}
table {{ border-collapse: collapse; width: 100%; font-size: 14px; }}
th, td {{ text-align: left; padding: 8px 12px; border-bottom: 1px solid var(--rule); vertical-align: top; }}
td:nth-child(3) {{ font-family: var(--mono); font-size: 13px; }}
th {{ font-size: 12px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); font-weight: 600; }}
tr:last-child td {{ border-bottom: 0; }}
ol, ul {{ margin: 0; padding-left: 22px; display: grid; gap: 6px; max-width: 76ch; }}
code {{ font-family: var(--mono); font-size: 13px; }}
.legend {{ display: flex; flex-wrap: wrap; gap: 8px 18px; font-size: 13px; color: var(--muted); }}
.legend span {{ display: inline-flex; align-items: center; gap: 8px; }}
.legend i {{ width: 22px; height: 4px; border-radius: 2px; display: inline-block; }}
.warn {{ border-left: 3px solid var(--n30); padding: 10px 14px; background: var(--panel); border-radius: 0 6px 6px 0; }}
svg text {{ font-family: var(--sans); fill: var(--ink); }}
svg .lbl {{ font-family: var(--mono); font-size: 10px; fill: var(--muted); }}
svg .cap {{ font-size: 12px; fill: var(--muted); }}
svg .pcb {{ fill: var(--pcb); stroke: var(--rule); stroke-width: 1.5; }}
svg .hole {{ fill: var(--hole); stroke: var(--muted); stroke-width: .8; opacity: .8; }}
svg .hole.used {{ fill: var(--holeused); opacity: 1; }}
svg .body {{ fill: var(--panel); stroke: var(--ink); stroke-width: 1.4; fill-opacity: .92; }}
svg .body.cap {{ stroke-dasharray: 4 3; }}
svg .body.term {{ fill: #4a7fc1; fill-opacity: .28; }}
svg .lead {{ stroke: var(--muted); stroke-width: 1.6; }}
svg .pinmark {{ fill: none; stroke-width: 2.2; }}
svg .ref {{ font-family: var(--mono); font-size: 8.5px; font-weight: 600; }}
svg .ref.big {{ font-size: 11px; }}
svg .pinlbl {{ font-family: var(--mono); font-size: 8.5px; fill: var(--muted); }}
svg .bus {{ fill: none; stroke-width: 5; stroke-linecap: round; stroke-linejoin: round; opacity: .85; }}
svg .bridge {{ stroke-width: 4; stroke-linecap: round; }}
svg .wire {{ fill: none; stroke-width: 2.2; stroke-dasharray: 7 4; }}
svg .n-30 {{ stroke: var(--n30); }} svg .n-gnd {{ stroke: var(--ngnd); }} svg .n-amb {{ stroke: var(--namb); }}
svg .n-wht {{ stroke: var(--nwht); }} svg .n-d0 {{ stroke: var(--nd0); }} svg .n-d1 {{ stroke: var(--nd1); }}
svg .n-d3 {{ stroke: var(--nd3); }} svg .n-other {{ stroke: var(--nother); }}
</style>
</head>
<body>
<div class="wrap">
<header>
  <div class="eyebrow">CyberLamp · driver perfboard · 70 × 50 mm</div>
  <h1>Perfboard layout</h1>
  <p class="lede">Hole-by-hole layout for both driver channels, using the README schematic exactly. Hole names match the letters and numbers printed on the board. In the base, the board sits with <b>row 24 on the right</b> (toward the boost module) and <b>column A at the front</b> (toward the button). Generated and checked by <code>docs/perfboard_layout.py</code>: all {len(expected)} nets match the schematic, no hole has two leads, and no part bodies collide.</p>
</header>

<section>
  <h2>Component side</h2>
  <p>Looking down at the parts. Amber channel on the left (rows 1–8), white on the right (rows 12–21), connectors along the right edge. Colored rings mark each lead's net.</p>
  <div class="sheet">{board_svg("component")}</div>
  <div class="legend">
    <span><i style="background:var(--n30)"></i>+30 V</span><span><i style="background:var(--ngnd)"></i>GND</span>
    <span><i style="background:var(--namb)"></i>amber channel</span><span><i style="background:var(--nwht)"></i>white channel</span>
    <span><i style="background:var(--nd3)"></i>D3 / button</span><span><i style="background:var(--nother)"></i>other nodes</span>
  </div>
</section>

<section>
  <h2>Solder side</h2>
  <p>The board flipped left to right like turning a page, so row 24 is now on the <b>left</b>. Thick lines are bare buses and traces. Short solid links are solder bridges between neighboring holes (a blob, or bend the lead over). Dashed curves are insulated wires.</p>
  <div class="sheet">{board_svg("solder")}</div>
</section>

<section>
  <h2>Where each part goes</h2>
  {table(["Ref", "Part", "Holes", "Orientation"], placement_rows())}
  <p>Transistor pinout (flat face toward you, legs down) is <b>E–B–C</b>. LM317 (tab away from you, legs down) is <b>ADJ–OUT–IN</b>. Check both against the datasheets for the parts you actually pull.</p>
</section>

<section>
  <h2>Solder bridges (solder side)</h2>
  {table(["Net", "Bridges"], bridge_groups())}
  <p>Buses: bare tinned wire along <b>A1–A22</b> (GND) and <b>R1–R21</b> (+30 V), plus row 10 from each bus in to C1 (<b>A10–I10</b> GND, <b>K10–R10</b> +30 V). The +30 V bus stops at R21 and GND at A22, so the J2 header pins have no rail next to them.</p>
</section>

<section>
  <h2>Insulated wires</h2>
  {table(["From", "To", "What"], wires)}
</section>

<section>
  <h2>Watch these spots</h2>
  <p class="warn">These holes sit next to each other on the solder side but carry different voltages, with +30 V on one side. Keep the solder small there and check each one with a meter before power-up. A bridge between +30 V and anything else can damage the board or the XIAO.</p>
  {table(["Holes", "Nets"], risky_rows)}
</section>

<section>
  <h2>Build order</h2>
  <ol>
    <li><b>Buses first:</b> lay bare wire along A1–A22, R1–R21, A10–I10 and K10–R10 on the solder side, soldering every few holes.</li>
    <li><b>Low parts next:</b> resistors (upright, body over the hole listed), then the transistors, then the LM317s with their tabs toward the back edge. The two LM317 tabs are at their OUT voltage, so keep them from touching anything.</li>
    <li><b>Solder bridges</b> from the table, one net at a time.</li>
    <li><b>Connectors and C1</b> last (they're tallest), then the insulated wires on the solder side. Each one connects only at its two ends; it can lie over other joints as long as its insulation is whole and the leads under it are clipped short.</li>
    <li><b>Before power:</b> meter check: +30 V bus to GND should not read as a short, and no XIAO pin on J2 should connect to +30 V. Then follow the README bring-up (one channel at a time, 189 mA check).</li>
  </ol>
</section>
</div>
</body>
</html>
"""

out_path = Path(__file__).resolve().parent / "perfboard.html"
out_path.write_text(page, encoding="utf-8")
print("Wrote", out_path)
