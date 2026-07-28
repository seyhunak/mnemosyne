#!/usr/bin/env python3
"""Render assets/hero.gif — the animated README banner.

A rotating 3-D knowledge graph: nodes are notes, edges are ``[[wiki-links]]``,
and the gold nodes pulse like memories being recalled. Palette is sampled from
``assets/logo.png`` so the banner and the wordmark stay in the same family.

    pip install pillow
    python assets/generate_hero.py

Deterministic: a fixed RNG seed and a whole number of rotations mean the same
bytes come out every run, and the loop is seamless.
"""

from __future__ import annotations

import math
import random
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

# ----------------------------------------------------------------- palette

BG = (6, 19, 23)          # #061317 — logo background
SAGE = (84, 101, 80)      # #546550 — logo wordmark
GOLD = (201, 178, 143)    # #C9B28F — logo accent stroke (rules, hairlines)
AMBER = (214, 168, 92)    # saturated cousin, so recalled nodes read warm vs sage
SAGE_HI = (124, 152, 116)  # lifted sage for near nodes (kept well below white)

# ------------------------------------------------------------------ canvas

W, H = 1000, 360
SS = 2                    # supersample factor — Pillow has no line antialiasing
FRAMES = 48
FRAME_MS = 70

# Banner layout: wordmark on the left, graph orbiting on the right.
GRAPH_CX = 0.700          # fraction of width
TEXT_X = 0.075

CAM = 3.1                 # camera distance in graph units
FOCAL = 2.05
# Perspective divides by ~(CAM/FOCAL), so oversize the radius to fill the frame.
RADIUS = 1.06 * (H * SS) / 2
# Perspective makes the cloud project slightly high; nudge it back to optical centre.
GRAPH_CY_OFFSET = 45

N_NODES = 46
N_GOLD = 5
SEED = 7

OUT = Path(__file__).with_name("hero.gif")


# ------------------------------------------------------------------- graph


def build_graph() -> tuple[list[list[float]], list[tuple[int, int]], set[int]]:
    """Points in a ball, linked to their nearest neighbours."""
    rng = random.Random(SEED)

    points: list[list[float]] = []
    while len(points) < N_NODES:
        x, y, z = (rng.uniform(-1, 1) for _ in range(3))
        if x * x + y * y + z * z <= 1.0:
            # Push outward a little so the centre doesn't clot.
            scale = 0.45 + 0.55 * (x * x + y * y + z * z) ** 0.25
            points.append([x * scale, y * scale, z * scale])

    def dist2(a: list[float], b: list[float]) -> float:
        return sum((p - q) ** 2 for p, q in zip(a, b, strict=True))

    edges: set[tuple[int, int]] = set()
    for i, p in enumerate(points):
        order = sorted(range(N_NODES), key=lambda j: dist2(p, points[j]))
        for j in order[1:3]:                       # two nearest neighbours
            edges.add((min(i, j), max(i, j)))

    # A few long-range links, the way a real vault has cross-topic references.
    for _ in range(7):
        i, j = rng.randrange(N_NODES), rng.randrange(N_NODES)
        if i != j:
            edges.add((min(i, j), max(i, j)))

    # Centre the cloud on its centroid, or the whole graph sits off to one side.
    for axis in range(3):
        mean = sum(p[axis] for p in points) / N_NODES
        for p in points:
            p[axis] -= mean

    degree = [0] * N_NODES
    for i, j in edges:
        degree[i] += 1
        degree[j] += 1

    # The best-connected nodes are the ones worth highlighting.
    gold = set(sorted(range(N_NODES), key=lambda i: -degree[i])[:N_GOLD])

    return points, sorted(edges), gold


def mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return tuple(round(p + (q - p) * t) for p, q in zip(a, b, strict=True))  # type: ignore[return-value]


# ---------------------------------------------------------------- backdrop


def backdrop() -> Image.Image:
    """Vertical wash plus a vignette, so the graph sits in depth."""
    w, h = W * SS, H * SS
    img = Image.new("RGB", (w, h), BG)
    draw = ImageDraw.Draw(img)

    for y in range(h):
        t = y / h
        glow = math.exp(-((t - 0.45) ** 2) / 0.10) * 0.32
        draw.line([(0, y), (w, y)], fill=mix(BG, (14, 34, 38), glow))

    vignette = Image.new("L", (w, h), 0)
    ImageDraw.Draw(vignette).ellipse(
        [-w * 0.15, -h * 0.55, w * 1.15, h * 1.55], fill=255
    )
    vignette = vignette.filter(ImageFilter.GaussianBlur(w * 0.06))

    return Image.composite(img, Image.new("RGB", (w, h), BG), vignette)


FONT_CANDIDATES = (
    "/System/Library/Fonts/Supplemental/Futura.ttc",
    "/System/Library/Fonts/Supplemental/Avenir Next.ttc",
    "/System/Library/Fonts/HelveticaNeue.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)


def _font(size: int):
    for path in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(path, size, index=0)
        except OSError:
            continue
    return None                                     # pragma: no cover - host-dependent


def _tracked(draw, xy, text, font, fill, tracking: int) -> None:
    """Letter-spaced text — the logo is set wide, so tight type looks wrong beside it."""
    x, y = xy
    for ch in text:
        draw.text((x, y), ch, font=font, fill=fill)
        x += draw.textlength(ch, font=font) + tracking


def wordmark(img: Image.Image) -> None:
    """Left-hand lockup: wordmark, gold rule, tagline."""
    title_font = _font(int(44 * SS))
    tag_font = _font(int(14 * SS))
    if title_font is None or tag_font is None:
        return

    draw = ImageDraw.Draw(img)
    x = int(W * SS * TEXT_X)
    y = int(H * SS * 0.34)

    _tracked(draw, (x, y), "mnemosyne", title_font, mix(BG, SAGE, 1.10), int(6 * SS))

    rule_y = y + int(66 * SS)
    draw.line([(x + 2 * SS, rule_y), (x + int(172 * SS), rule_y)],
              fill=mix(BG, GOLD, 0.65), width=max(1, SS))

    _tracked(draw, (x + 2 * SS, rule_y + int(16 * SS)),
             "LOCAL-FIRST MEMORY FOR AI AGENTS",
             tag_font, mix(BG, SAGE, 0.78), int(2 * SS))


# ------------------------------------------------------------------ render


def render_frame(points, edges, gold, phase: float, base: Image.Image) -> Image.Image:
    """One frame at rotation ``phase`` (0..1 of a full turn)."""
    w, h = W * SS, H * SS
    cx, cy = w * GRAPH_CX, h / 2 + GRAPH_CY_OFFSET

    angle = phase * 2 * math.pi
    cos_a, sin_a = math.cos(angle), math.sin(angle)

    # Rotate about Y, then project.
    projected = []
    for x, y, z in points:
        rx = x * cos_a + z * sin_a
        rz = -x * sin_a + z * cos_a
        s = FOCAL / (CAM - rz)
        projected.append((cx + rx * s * RADIUS, cy - y * s * RADIUS, rz, s))

    glow = Image.new("RGB", (w, h), (0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    layer = base.copy()
    draw = ImageDraw.Draw(layer)

    # Edges first, far to near.
    for i, j in sorted(edges, key=lambda e: projected[e[0]][2] + projected[e[1]][2]):
        x1, y1, z1, _ = projected[i]
        x2, y2, z2, _ = projected[j]
        depth = (((z1 + z2) / 2) + 1) / 2                  # 0 far … 1 near
        colour = mix(BG, SAGE, 0.30 + 0.85 * depth)
        draw.line([(x1, y1), (x2, y2)], fill=colour, width=max(SS, int((0.9 + 1.9 * depth) * SS)))

    # Nodes on top, far to near.
    for idx in sorted(range(len(points)), key=lambda i: projected[i][2]):
        x, y, z, s = projected[idx]
        depth = (z + 1) / 2
        r = (3.4 + 7.0 * depth) * SS

        if idx in gold:
            # Two pulses per rotation keeps the loop seamless.
            pulse = 0.5 + 0.5 * math.sin(phase * 4 * math.pi + idx)
            colour = mix(mix(BG, AMBER, 0.50), AMBER, 0.35 + 0.65 * pulse * depth)
            r *= 1.25 + 0.3 * pulse
            gdraw.ellipse([x - r * 2.6, y - r * 2.6, x + r * 2.6, y + r * 2.6],
                          fill=mix((0, 0, 0), AMBER, (0.12 + 0.20 * pulse) * depth))
        else:
            colour = mix(mix(BG, SAGE, 0.5), SAGE_HI, depth)
            gdraw.ellipse([x - r * 2.0, y - r * 2.0, x + r * 2.0, y + r * 2.0],
                          fill=mix((0, 0, 0), SAGE, 0.13 * depth))

        draw.ellipse([x - r, y - r, x + r, y + r], fill=colour)

    glow = glow.filter(ImageFilter.GaussianBlur(5 * SS))
    frame = ImageChops.add(layer, glow)             # additive bloom, clamped by Pillow

    wordmark(frame)
    return frame.resize((W, H), Image.LANCZOS)


def main() -> None:
    points, edges, gold = build_graph()
    base = backdrop()

    frames = [render_frame(points, edges, gold, f / FRAMES, base) for f in range(FRAMES)]

    # A shared adaptive palette keeps the file small and stops colour flicker.
    palette_source = frames[0].quantize(colors=72, method=Image.MEDIANCUT)
    frames = [f.quantize(palette=palette_source, dither=Image.FLOYDSTEINBERG)
              for f in frames]

    frames[0].save(
        OUT,
        save_all=True,
        append_images=frames[1:],
        duration=FRAME_MS,
        loop=0,
        optimize=True,
        disposal=2,
    )
    print(f"wrote {OUT}  ({OUT.stat().st_size / 1024:.0f} KiB, {len(frames)} frames)")


if __name__ == "__main__":
    main()
