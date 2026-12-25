"""Bake model-authored vector relief into a two-sided metallic/roughness atlas."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageFont

SIZE = 2048
RADIUS = SIZE * .235
SCALE = RADIUS / 100


def _label(mask, xy, height, words, angle=0):
    if not 0 < height <= 160 or not 1 <= len(words) <= 80:
        raise ValueError("Text height must be 0..160, length 1..80.")
    font = ImageFont.truetype("timesbd.ttf", max(4, round(height * SCALE * 1.42)))
    x, y, right, bottom = font.getbbox(words)
    if right - x > SIZE:
        raise ValueError(f"Inscription too long for face: {words[:40]}")
    glyph = Image.new("L", (right-x+8, bottom-y+8))
    ImageDraw.Draw(glyph).text((4-x, 4-y), words, fill=255, font=font)
    if angle:
        glyph = glyph.rotate(-angle, resample=Image.Resampling.BICUBIC, expand=True)
    mask.paste(255, (xy[0]-glyph.width//2, xy[1]-glyph.height//2), glyph)


def _ornament(mask, cx, args):
    """Vector stamps with a common centre and bounding radius, usable on either face."""
    x, y, radius, style = args
    if not 0 < radius <= 100:
        raise ValueError("Select a motif radius in 0..100.")
    scale = radius / 100
    pen = ImageDraw.Draw(mask)

    def p(x0, y0):
        return round(cx+(x+scale*x0)*SCALE), round(.3*SIZE-(y+scale*y0)*SCALE)

    def polar(r, a):
        return r*math.sin(a), r*math.cos(a)

    def stroke(points, width=4, value=255):
        pen.line([p(*pt) for pt in points], fill=value, width=max(2, round(scale*SCALE*width)), joint="curve")

    def disk(x0, y0, r, value=255):
        pen.ellipse([p(x0-r, y0+r), p(x0+r, y0-r)], fill=value)

    def poly(points, value=255):
        pen.polygon([p(*pt) for pt in points], fill=value)

    style = style.lower().replace(" ", "_")
    if style in ("flower", "rose", "tudor_rose", "rosette"):
        count = 8 if style == "rosette" else 5
        for j in range(count):
            angle = math.tau*(j+.5)/count
            poly([polar(r, angle+a) for r, a in [(50, 0), (74, .2), (99, 0), (74, -.2)]])
            stroke([polar(55, angle), polar(89, angle)], 2.5, 0)
        for outer, offset in ((91, 0), (54, math.pi/count)):
            disk(0, 0, outer*.81, 0)
            for j in range(count):
                angle = math.tau*j/count+offset

                def petal(k):
                    return [(0, 0)]+[polar(outer*k*(.86+.15*math.sin(abs(t)*math.pi)-.22*t**6),
                                            angle+t*2.95/count) for t in np.linspace(-1, 1, 55)]

                for k, value in ((1, 0), (.955, 255), (.86, 0), (.80, 255)):
                    poly(petal(k), value)
                for s in (-1, 1):
                    stroke([polar(outer*.48, angle), polar(outer*.69, angle+.16*s),
                            polar(outer*.77, angle+.29*s)], 2.3, 0)
                stroke([polar(outer*.4, angle), polar(outer*.73, angle)], 2, 0)
        for r, value in ((25, 0), (22, 255), (19, 0), (9, 255), (6, 0), (4, 255)):
            disk(0, 0, r, value)
        for j in range(12):
            disk(*polar(14, j*math.pi/6), 2.7)
    elif style == "crown":
        for s in (-1, 1):
            for width in (37, 84):
                stroke([(s*width*math.sin(a), 52*math.cos(a)-5) for a in np.linspace(0, 1.72, 48)], 6)
            for a in np.linspace(.19, 1.39, 10):
                disk(s*92*math.sin(a), 60*math.cos(a)-5, 3)
            stroke([(s*72, -43), (s*87, -6), (s*58, -24), (s*45, 1), (s*28, -24), (0, -3)], 8)
            disk(s*45, 8, 6)
            disk(s*90, -1, 6)
        for dy in (-53, -32):
            stroke([(i, dy-7*(i/74)**2) for i in range(-74, 75)], 4.5)
        for i in range(-64, 65, 11):
            disk(i, -42-7*(i/74)**2, 3)
        for i in (-44, 0, 44):
            poly([(i+u, -42-7*(i/74)**2+v) for u, v in ((-8, 0), (0, 7), (8, 0), (0, -7))])
        stroke([(0, 54), (0, -8)], 7)
        disk(0, 51, 9)
        disk(0, 51, 4, 0)
        poly([(-5, 57), (-4, 66), (-14, 64), (-14, 76), (-4, 74), (-7, 85),
              (7, 85), (4, 74), (14, 76), (14, 64), (4, 66), (5, 57)])
    elif style in ("star", "sun", "compass"):
        count = {"star": 5, "sun": 16, "compass": 8}[style]
        poly([polar(100 if i%2 == 0 else 42, i*math.pi/count) for i in range(2*count)])
        disk(0, 0, 21, 0)
        disk(0, 0, 11)
    else:
        raise ValueError("Unknown motif. Choose crown, rose, rosette, star, sun or compass.")


def _draw(mask, cx, kind, args):
    pen = ImageDraw.Draw(mask)

    def point(x, y):
        if max(abs(x), abs(y)) > 125:
            raise ValueError("Keep artwork coordinates within the face, radius 100.")
        return round(cx+x*SCALE), round(.3*SIZE-y*SCALE)

    def px(v):
        if not 0 < v <= 100:
            raise ValueError("Artwork widths and radii must be positive and at most 100.")
        return max(1, round(v*SCALE))

    if kind == "motif":
        _ornament(mask, cx, args)
    elif kind == "beads":
        r, count, size = args
        if not 3 <= count <= 400:
            raise ValueError("Use 3..400 beads.")
        for i in range(count):
            a = math.tau*i/count
            _draw(mask, cx, "dot", [r*math.sin(a), r*math.cos(a), size])
    elif kind in ("ring", "dot"):
        if kind == "ring":
            r, width = args
            x, y = point(0, 0)
        else:
            x, y, r = args
            x, y = point(x, y)
        a = px(r)
        pen.ellipse((x-a, y-a, x+a, y+a), outline=255, width=px(width) if kind == "ring" else 1,
                    fill=255 if kind == "dot" else None)
    elif kind in ("polygon", "line"):
        points = [point(*p) for p in args[0]]
        if kind == "polygon":
            pen.polygon(points, fill=255)
        else:
            pen.line(points, fill=255, width=px(args[1]), joint="curve")
    elif kind == "text":
        x, y, h, words = args
        _label(mask, point(x, y), h, words)
    elif kind == "arc":
        r, start, end, h, words = args
        if not 1 <= len(words) <= 96:
            raise ValueError("Arc text needs 1..96 characters.")
        for i, c in enumerate(words):
            if not c.isspace():
                a = start + (end-start)*i/max(1, len(words)-int(abs(end-start) < 359))
                t = math.radians(a)
                _label(mask, point(r*math.sin(t), r*math.cos(t)), h, c, a if end >= start else a-180)


def layout(commands):
    """Fit curved legends to their band and keep concentric ornament clear of the letters."""
    changes = []
    bands = []
    for c in commands:
        if c[0] != "arc":
            continue
        _, side, r, start, end, h, words = c
        if not 0 < r < 100 or not 0 < h <= 100 or not words.strip():
            raise ValueError("Arc needs a positive radius, letter height and inscription.")
        if 270 <= start < 360 and 0 <= end <= 90:
            start -= 360  # short top legend crossing twelve o'clock
        n = max(1, len(words)-1)
        span = abs(end-start)
        # Very short inscriptions should read as a group even on a large dial.
        max_span = math.degrees(2.25*h*n/r)
        if span >= 359 and max_span < 265:
            start, end = -max_span/2, max_span/2
        elif span < 359 and span > max_span:
            centre = (start+end)/2
            half = math.copysign(max_span/2, end-start)
            start, end = centre-half, centre+half
        pitch = r * math.radians(abs(end-start)) / (n if abs(end-start) < 359 else n+1)
        height = min(h, pitch*.78, (98-r)*1.7)
        if height < 2:
            raise ValueError("Curved inscription is crowded. Increase the span or shorten the text.")
        if c[3:6] != [start, end, height]:
            changes.append("Adjusted curved lettering on "+side)
            c[3:6] = start, end, height
        bands.append((side, r, height*.6))
    for c in commands:
        if c[0] not in ("beads", "ring"):
            continue
        side, r = c[1:3]
        pad = (c[4] if c[0] == "beads" else c[3])+1.6
        relevant = [(a, b+pad) for s, a, b in bands if "both" in (side, s) or s == side]
        if any(abs(r-a) < b for a, b in relevant):
            candidates = [a+d*b for a, b in relevant for d in (-1, 1)]
            clear = [v for v in candidates if pad < v <= 100-pad and all(abs(v-a)+.001 >= b for a, b in relevant)]
            if not clear:
                raise ValueError("No clear space for the border. Make the inscription smaller.")
            c[2] = min(clear, key=lambda v: abs(r-v))
            changes.append("Separated "+side+" border from lettering")
    return changes


def bake(commands, work: Path, stop):
    if len(commands) > 3000:
        raise ValueError("Limit relief to 3000 commands.")
    mask = Image.new("L", (SIZE, SIZE))
    y, x = np.indices((SIZE, SIZE), dtype="f")
    radius = np.hypot(x % (SIZE//2)-SIZE/4, y-.3*SIZE) / SCALE
    base = np.full((SIZE, SIZE, 3), 182, dtype=np.uint8)
    rough = np.full_like(x, .34)
    metal = np.ones_like(x)
    grooves = 0
    # A smaller disk always sits on top of the larger one regardless of call order.
    for command in sorted(commands, key=lambda c: -c[1] if c[0] == "finish" else 0):
        if stop():
            raise InterruptedError("Surface bake interrupted.")
        kind, *args = command
        if kind == "finish":
            r, colour, ro, me = args
            if not 0 < r <= 100 or not (0 <= ro <= 1 and 0 <= me <= 1):
                raise ValueError("Use finish radii 0..100 and roughness and metallic 0..1.")
            region = radius <= r if r < 100 else slice(None)
            base[region] = ImageColor.getrgb("#" + colour.lstrip("#"))
            rough[region], metal[region] = ro, me
        elif kind == "mill":
            n, groups = args
            if not 1 <= n <= 400 or not 1 <= groups <= 100:
                raise ValueError("Use 1..400 grooves and 1..100 groups.")
            u = (x/SIZE-.02)/.96
            active = (np.floor(u*groups)%2 == 0) & (abs(y/SIZE-.88) < .039)
            grooves = 2.1*np.maximum(0, np.cos(2*math.pi*n*u))*active
        else:
            face, *values = args
            if face not in ("front", "back", "both"):
                raise ValueError("Choose front, back or both for surface artwork.")
            for side, cx in (("front", SIZE//4), ("back", 3*SIZE//4)):
                if face in (side, "both"):
                    _draw(mask, cx, kind, values)

    def soft(width):
        return np.asarray(mask.filter(ImageFilter.GaussianBlur(width)), dtype="f") / 255

    height = soft(1.25)*2.7 + soft(4)*2.4
    patina = np.clip(soft(5)*5-height, 0, 1.5)
    grain = np.random.default_rng(42).standard_normal(x.shape, dtype=np.float32)
    dy, dx = np.gradient(height + grooves + grain*.018)
    normals = np.stack((-dx, dy, np.ones_like(x)), axis=-1)
    normals /= np.linalg.norm(normals, axis=-1, keepdims=True)

    def save(name, values):
        Image.fromarray(np.clip(values, 0, 255).astype("uint8")).save(work / (name + ".png"))

    save("BaseColor", base * (1 + grain*.009 - patina*.26)[:, :, None])
    save("Normal", normals*127.5+127.5)
    rough += patina*.08 - height*.009 + grain*.012
    rough = np.maximum(rough, .26*metal+grain*.012+patina*.05-height*.006)
    save("MetalRough", np.stack((np.ones_like(x), rough, metal), axis=-1)*255)
