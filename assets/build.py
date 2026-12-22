#!/usr/bin/env python3
"""Generate the figures used by the profile README.

Look: the Oberdiek brand's dark theme, the same one oberdiek.net uses. README images cannot follow the theme chosen in GitHub's settings, so every figure is a single version that brings its own ground.

Text is converted to outlines, because GitHub serves README images in a sandbox that cannot load web fonts. Barlow (SIL Open Font License) comes from Fontsource:

    mkdir -p assets/.fonts && cd assets/.fonts
    npm pack @fontsource/barlow
    tar xzf fontsource-barlow-*.tgz --strip-components=2 --wildcards '*/barlow-latin-[456]00-normal.woff2'

Then, from the repository root:

    pip install numpy fonttools brotli uharfbuzz
    python3 assets/build.py
"""

from __future__ import annotations

import io
import math
import os
from pathlib import Path

import numpy as np
import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "svg"
FONT_DIR = Path(os.environ.get("FONT_DIR", ROOT / ".fonts"))

# Brand role tokens, dark theme.
PRIEL = "#1e3a40"
SEENEBEL = "#dde4e2"
SURFACE = "#1a282c"
BORDER = "#2c3d41"
TEXT = "#e4eceb"
MUTED = "#9aaeb0"
ACTION = "#afc9cc"
ACCENT = "#d6a32e"
SERIES = "#21abb8"

RADIUS_PILL, RADIUS_CONTROL, RADIUS_CARD, RADIUS_PANEL = 6, 7, 10, 16


def num(v: float) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


# --------------------------------------------------------------------------- type


class Face:
    """A font that shapes text with HarfBuzz and hands out glyph outlines."""

    def __init__(self, key: str, filename: str):
        self.key = key
        tt = TTFont(FONT_DIR / filename)
        tt.flavor = None  # woff2 -> sfnt, so HarfBuzz can read it
        buf = io.BytesIO()
        tt.save(buf)
        data = buf.getvalue()
        self.tt = TTFont(io.BytesIO(data))
        self.glyphs = self.tt.getGlyphSet()
        self.order = self.tt.getGlyphOrder()
        self.upm = self.tt["head"].unitsPerEm
        self.hb = hb.Font(hb.Face(hb.Blob(data)))

    def wrap(self, s: str, size: float, max_width: float) -> list[str]:
        lines, line = [], ""
        for word in s.split():
            trial = f"{line} {word}".strip()
            if line and self.width(trial, size) > max_width:
                lines.append(line)
                line = word
            else:
                line = trial
        return lines + ([line] if line else [])

    def shape(self, s: str, size: float):
        buf = hb.Buffer()
        buf.add_str(s)
        buf.guess_segment_properties()
        hb.shape(self.hb, buf, {"kern": True, "liga": True})
        scale = size / self.upm
        out, x = [], 0.0
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            out.append((info.codepoint, x + pos.x_offset * scale, pos.y_offset * scale))
            x += pos.x_advance * scale
        return out, x

    def width(self, s: str, size: float) -> float:
        return self.shape(s, size)[1]

    def outline(self, gid: int) -> str:
        pen = SVGPathPen(self.glyphs, ntos=lambda v: str(round(v)))
        self.glyphs[self.order[gid]].draw(pen)
        return pen.getCommands()


REGULAR = Face("r", "barlow-latin-400-normal.woff2")
MEDIUM = Face("m", "barlow-latin-500-normal.woff2")
SEMIBOLD = Face("b", "barlow-latin-600-normal.woff2")


class Doc:
    """One SVG figure. Glyphs are defined once and placed with <use>, which keeps files small."""

    def __init__(self, width: int, height: int, label: str = ""):
        self.w, self.h, self.label = width, height, label
        self.defs: dict[str, str] = {}
        self.body: list[str] = []

    def add(self, *parts: str):
        self.body.extend(parts)

    def glyph_ref(self, face: Face, gid: int) -> str | None:
        ref = f"{face.key}{gid}"
        if ref not in self.defs:
            d = face.outline(gid)
            if not d:
                return None  # spaces
            self.defs[ref] = f'<path id="{ref}" d="{d}"/>'
        return ref

    def run(self, face: Face, s: str, x: float, y: float, size: float):
        glyphs, w = face.shape(s, size)
        k = f"{size / face.upm:.5g}"
        uses = []
        for gid, gx, gy in glyphs:
            ref = self.glyph_ref(face, gid)
            if ref:
                uses.append(f'<use href="#{ref}" transform="matrix({k} 0 0 -{k} {num(x + gx)} {num(y - gy)})"/>')
        return "".join(uses), w

    def text(self, face, s, x, y, size, fill, anchor="start"):
        return self.rich([(face, s)], x, y, size, fill, anchor)

    def rich(self, segments, x, y, size, fill, anchor="start"):
        """Set a line made of (face, text) runs and (shape, None) symbols drawn by hand."""

        def seg_width(face, s):
            return SHAPES[face][0] * size if isinstance(face, str) else face.width(s, size)

        total = sum(seg_width(f, s) for f, s in segments)
        x -= {"start": 0, "middle": total / 2, "end": total}[anchor]
        out = []
        for face, s in segments:
            if isinstance(face, str):
                advance, draw = SHAPES[face]
                out.append(draw(x, y, size, fill))
                x += advance * size
            else:
                part, w = self.run(face, s, x, y, size)
                out.append(part)
                x += w
        return f'<g fill="{fill}">{"".join(out)}</g>'

    def panel(self, radius, fill=SURFACE, stroke=BORDER):
        """The figure's own ground, edge to edge, with a 1 px border inside it."""
        self.add(
            f'<rect x=".5" y=".5" width="{self.w - 1}" height="{self.h - 1}" rx="{radius}" '
            f'fill="{fill}" stroke="{stroke}"/>'
        )

    def pill(self, label, x, y, color, anchor="start"):
        """An outlined tag, 24 px high; (x, y) is its top-left or top-right corner."""
        w = MEDIUM.width(label, 13) + 20
        x -= w if anchor == "end" else 0
        self.add(
            f'<rect x="{num(x)}" y="{num(y)}" width="{num(w)}" height="24" rx="{RADIUS_PILL}" '
            f'fill="none" stroke="{BORDER}"/>',
            self.text(MEDIUM, label, x + 10, y + 16.5, 13, color),
        )

    def render(self) -> str:
        defs = f'<defs>{"".join(self.defs.values())}</defs>' if self.defs else ""
        aria = f'role="img" aria-label="{self.label}"><title>{self.label}</title>' if self.label else 'aria-hidden="true">'
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
            f'viewBox="0 0 {self.w} {self.h}" {aria}{defs}{"".join(self.body)}</svg>\n'
        )


def _approx(x, y, size, color):
    w, a, sw = size * 0.52, size * 0.05, size * 0.06
    x0 = x + size * 0.12
    out = []
    for dy in (-0.4, -0.2):
        yy = y + dy * size
        out.append(
            f"M{num(x0)} {num(yy + a)}C{num(x0 + w * 0.3)} {num(yy - 3 * a)} {num(x0 + w * 0.7)} "
            f"{num(yy + 3 * a)} {num(x0 + w)} {num(yy - a)}"
        )
    return f'<path d="{"".join(out)}" fill="none" stroke="{color}" stroke-width="{num(sw)}" stroke-linecap="round"/>'


def _arrow_right(x, y, size, color):
    yy, x0, x1, h = y - size * 0.3, x + size * 0.12, x + size * 0.82, size * 0.18
    return (
        f'<path d="M{num(x0)} {num(yy)}H{num(x1)}M{num(x1 - h)} {num(yy - h)}L{num(x1)} {num(yy)}'
        f'L{num(x1 - h)} {num(yy + h)}" fill="none" stroke="{color}" stroke-width="{num(size * 0.065)}" '
        f'stroke-linecap="round" stroke-linejoin="round"/>'
    )


def _sigma(x, y, size, color):
    r, sw = size * 0.2, size * 0.09
    cx, cy = x + size * 0.3, y - r - sw / 2
    return (
        f'<path d="M{num(x + size * 0.62)} {num(cy - r)}H{num(cx)}a{num(r)} {num(r)} 0 1 0 {num(r * 0.8)} {num(r * 0.4)}" '
        f'fill="none" stroke="{color}" stroke-width="{num(sw)}"/>'
    )


SHAPES = {"approx": (0.76, _approx), "arrow": (0.94, _arrow_right), "sigma": (0.64, _sigma)}


def mark(x, y, size):
    """The Schnitt mark for dark grounds, on its 56-unit square."""
    ring = 'cx="28" cy="28" r="16" fill="none" stroke-width="5.5"'
    return (
        '<clipPath id="upper"><path d="M0 0H56V26.4H0z"/></clipPath>'
        '<clipPath id="lower"><path d="M0 29.6H56V56H0z"/></clipPath>'
        f'<g transform="translate({num(x)} {num(y)}) scale({num(size / 56)})">'
        f'<circle {ring} stroke="{ACCENT}" clip-path="url(#upper)"/>'
        f'<circle {ring} stroke="{SEENEBEL}" clip-path="url(#lower)"/></g>'
    )


def write(name: str, doc: Doc):
    OUT.mkdir(exist_ok=True)
    (OUT / name).write_text(doc.render(), encoding="utf-8")


# ------------------------------------------------------------------------- header


def gp_posterior():
    """A Gaussian-process posterior that stays low under the name and rises to a peak on the right."""

    def truth(x):
        return 0.16 + 0.05 * np.sin(14 * x) + 0.74 * np.exp(-(((x - 0.84) / 0.13) ** 2))

    obs_x = np.array([0.02, 0.09, 0.16, 0.25, 0.33, 0.41, 0.49, 0.57, 0.84])
    jitter = np.array([0.012, -0.01, 0.008, -0.006, 0.01, -0.012, 0.006, -0.004, 0.0])
    obs_y = truth(obs_x) + jitter

    ell, sf, noise, prior = 0.075, 0.24, 2e-5, 0.16

    def k(a, b):
        return sf**2 * np.exp(-((a[:, None] - b[None, :]) ** 2) / (2 * ell**2))

    xs = np.linspace(0, 1, 201)
    kxx = k(obs_x, obs_x) + noise * np.eye(len(obs_x))
    ks = k(xs, obs_x)
    mu = prior + ks @ np.linalg.solve(kxx, obs_y - prior)
    cov = k(xs, xs) - ks @ np.linalg.solve(kxx, ks.T)
    std = np.sqrt(np.clip(np.diag(cov), 0, None))

    w, v = np.linalg.eigh((cov + cov.T) / 2)
    root = v * np.sqrt(np.clip(w, 0, None))  # root @ root.T == cov
    return xs, mu, std, root, obs_x, obs_y


def header():
    W, H, PAD = 846, 400, 32
    X0, X1, AXIS = PAD, W - PAD, 352
    doc = Doc(W, H, "Hi, I’m Philipp Oberdiek.")
    doc.panel(RADIUS_PANEL, PRIEL, BORDER)
    xs, mu, std, root, obs_x, obs_y = gp_posterior()

    def px(x):
        return X0 + x * (X1 - X0)

    def py(f):
        return AXIS - 8 - f * 172

    def line(ys):
        return "M" + "L".join(f"{num(px(x))} {num(py(y))}" for x, y in zip(xs, ys))

    def band(k):
        up = [f"{num(px(x))} {num(py(y))}" for x, y in zip(xs, mu + k * std)]
        lo = [f"{num(px(x))} {num(py(y))}" for x, y in zip(xs[::-1], (mu - k * std)[::-1])]
        return "M" + "L".join(up + lo) + "Z"

    # lockup: name at 0.45 x the mark's height, gap 0.25 x; the ring's edge sits on the left margin
    size = 128
    mx, my = PAD - size * 9.25 / 56, 16
    tx, ts = mx + size * 1.25, size * 0.45
    doc.add(mark(mx, my, size))
    doc.add(doc.text(SEMIBOLD, "Philipp Oberdiek", tx, my + size / 2 + ts * 0.35, ts, TEXT))
    doc.add(doc.text(REGULAR, "Hi, I’m", tx + 3, my + size / 2 - ts * 0.35 - 14, 20, MUTED))

    # posterior
    doc.add(f'<clipPath id="plot"><path d="M{X0} 0H{X1}V{AXIS}H{X0}z"/></clipPath><g clip-path="url(#plot)">')
    doc.add(f'<path d="{band(2)}" fill="{SERIES}" fill-opacity=".16"/>')
    doc.add(f'<path d="{band(1)}" fill="{SERIES}" fill-opacity=".22"/>')
    for seed in (7, 11, 19):
        sample = mu + root @ np.random.default_rng(seed).standard_normal(len(mu))
        doc.add(f'<path d="{line(sample)}" fill="none" stroke="{SERIES}" stroke-opacity=".45"/>')
    doc.add(
        f'<path d="{line(mu)}" fill="none" stroke="{ACCENT}" stroke-width="2.5" '
        f'stroke-linecap="round" stroke-linejoin="round"/></g>'
    )
    for x, y in zip(obs_x[:-1], obs_y[:-1]):
        doc.add(f'<circle cx="{num(px(x))}" cy="{num(py(y))}" r="4" fill="{TEXT}" stroke="{PRIEL}" stroke-width="1.5"/>')

    # the one observation that matters, labelled underneath
    cx, cy = px(obs_x[-1]), py(obs_y[-1])
    doc.add(f'<circle cx="{num(cx)}" cy="{num(cy)}" r="6.5" fill="{TEXT}" stroke="{PRIEL}" stroke-width="2"/>')
    label = [(MEDIUM, "n = 1, "), ("sigma", None), (MEDIUM, " "), ("approx", None), (MEDIUM, " 0")]
    doc.add(doc.rich(label, cx, cy + 78, 14, TEXT, anchor="middle"))

    # axis
    ticks = "".join(f"M{num(X0 + i * (X1 - X0) / 12)} {AXIS}v5" for i in range(13))
    doc.add(f'<path d="M{X0} {AXIS}H{X1}{ticks}" stroke="{MUTED}" stroke-opacity=".5"/>')
    doc.add(doc.rich([(REGULAR, "time "), ("arrow", None)], X1, AXIS + 25, 13, MUTED, anchor="end"))
    return doc


# -------------------------------------------------------------- illustrations
# Each one draws into a 120 x 72 box, in the same line style as the cards on oberdiek.net.


def draw(d, color=ACTION, extra=""):
    return (
        f'<path d="{d}" fill="none" stroke="{color}" stroke-width="1.5" '
        f'stroke-linecap="round" stroke-linejoin="round"{extra}/>'
    )


def dots(points):
    return "".join(f'<circle cx="{x}" cy="{y}" r="2.2" fill="{MUTED}"/>' for x, y in points)


def ill_uqgan():
    inliers = [(22, 44), (28, 52), (18, 56), (30, 42), (24, 60), (14, 48)]
    others = [(88, 20), (96, 26), (84, 28), (92, 14), (100, 18), (90, 32)]
    angles = [2 * math.pi * i / 10 for i in range(10)]
    ring = "".join(f"M{num(20 + 20 * math.cos(t))} {num(50 + 15 * math.sin(t))}l4 4m0 -4l-4 4" for t in angles)
    return draw("M8 8L112 66") + dots(inliers + others) + draw(ring, ACCENT)


def ill_ood():
    cluster = [(30, 30), (36, 38), (42, 28), (48, 36), (38, 46), (52, 44), (44, 52), (34, 22), (28, 42), (50, 24), (40, 36)]
    return (
        dots(cluster)
        + draw("M62 6H116V66H62Z", extra=' stroke-dasharray="2 4"')
        + f'<circle cx="96" cy="22" r="3" fill="{ACCENT}"/>'
        + f'<circle cx="96" cy="22" r="9" fill="none" stroke="{ACCENT}" stroke-width="1.5"/>'
    )


def ill_bnn():
    layers = [[(54, 14), (54, 36), (54, 58)], [(84, 20), (84, 52)], [(114, 36)]]
    edges = "".join(f"M{x0} {y0}L{x1} {y1}" for a, b in zip(layers, layers[1:]) for x0, y0 in a for x1, y1 in b)
    nodes = "".join(
        f'<circle cx="{x}" cy="{y}" r="3.2" fill="{SURFACE}" stroke="{MUTED}" stroke-width="1.5"/>'
        for layer in layers for x, y in layer
    )
    xs = np.linspace(4, 38, 41)
    bell = "M" + "L".join(f"{num(x)} {num(50 - 26 * math.exp(-(((x - 21) / 8) ** 2)))}" for x in xs)
    return draw(edges) + nodes + draw("M4 50H38") + draw(bell, ACCENT)


def ill_gradients():
    out = []
    for i in range(6):
        for j in range(3):
            x, y = 14 + 18 * i, 16 + 20 * j
            angle = math.degrees(math.atan2(36 - y, 59 - x)) + 55
            color = ACCENT if (i, j) == (4, 0) else ACTION
            out.append(draw("M-6 0H6M2 -3L6 0L2 3", color, f' transform="translate({x} {y}) rotate({num(angle)})"'))
    return "".join(out)


def ill_annotation():
    xs = np.linspace(4, 116, 90)
    ys = 36 + 9 * np.sin(xs / 3.6) + 5 * np.sin(xs / 1.7 + 1)
    signal = "M" + "L".join(f"{num(x)} {num(y)}" for x, y in zip(xs, ys))
    return draw(signal) + f'<rect x="58" y="12" width="26" height="48" rx="2" fill="none" stroke="{ACCENT}" stroke-width="1.5"/>'


def ill_sensor():
    probe = "M52 6H68V48L60 64L52 48ZM57 14V44M63 14V44"
    ground = "M8 52H46M74 52H112"
    waves = "M76 20q6 8 0 16M84 14q10 14 0 28M92 8q14 20 0 40"
    return draw(probe + ground) + draw(waves, ACCENT)


# --------------------------------------------------------------- project cards


PROJECTS = [
    ("uqgan", ill_uqgan, "Research, Python", "UQGAN",
     "Unified uncertainty quantification for deep classifiers, trained via conditional GANs.",
     "RonMcKay/UQGAN", "NeurIPS 2022"),
    ("oodretrieval", ill_ood, "Research, Python", "OODRetrieval",
     "Detection and retrieval of out-of-distribution objects in semantic segmentation.",
     "RonMcKay/OODRetrieval", "CVPR Workshops 2020"),
    ("bnn", ill_bnn, "Library, Python", "bnn",
     "Bayesian neural networks for PyTorch, with aleatoric and epistemic uncertainty for every prediction.",
     "RonMcKay/bnn", "PyPI bnn-pytorch"),
    ("gradient-metrics", ill_gradients, "Library, Python", "gradient_metrics",
     "Gradient-based uncertainty metrics for neural networks, built on PyTorch.",
     "RonMcKay/gradient_metrics", "ANNPR 2018"),
    ("annotation-tool", ill_annotation, "Tool, Python", "annotation-tool",
     "Annotate time-series data from sources such as motion capture and video.",
     "TUD-Patrec/annotation-tool", None),
    ("soil-sensor", ill_sensor, "Hardware, IoT", "Soil moisture sensor",
     "A compact, battery-powered capacitive soil moisture sensor.",
     "RonMcKay/capacitive-soil-moisture-sensor", None),
]


def card(letter, illustration, tag, title, desc, repo, badge):
    W, H, PAD = 415, 224, 24
    doc = Doc(W, H, f"{title}: {desc}" + (f" {badge}." if badge else ""))
    doc.panel(RADIUS_CARD)
    doc.add(doc.text(SEMIBOLD, f"({letter})", PAD, 36, 13, ACCENT))
    doc.add(doc.text(REGULAR, tag, PAD + SEMIBOLD.width(f"({letter})", 13) + 6, 36, 13, MUTED))
    doc.add(f'<g transform="translate({W - PAD - 108} 20) scale(.9)">{illustration()}</g>')
    doc.add(doc.text(SEMIBOLD, title, PAD, 104, 25, TEXT))
    for i, ln in enumerate(REGULAR.wrap(desc, 16, W - 2 * PAD)):
        doc.add(doc.text(REGULAR, ln, PAD, 134 + 24 * i, 16, MUTED))
    doc.add(doc.text(REGULAR, repo, PAD, 200, 13, MUTED))
    if badge:
        doc.pill(badge, W - PAD, 183.5, TEXT, anchor="end")
    return doc


# -------------------------------------------------------------- toolbox, links


TOOLBOX = [
    ("Model", ["PyTorch", "Jupyter", "NumPy"]),
    ("Run", ["Proxmox", "Docker", "Ansible"]),
    ("Observe", ["Grafana", "Prometheus"]),
    ("Write", ["LaTeX", "Vim", "VS Code"]),
    ("Always", ["Linux", "Git", "GitHub"]),
]


def toolbox():
    W, PAD, STEP = 846, 24, 32
    col = (W - 2 * PAD) / len(TOOLBOX)
    top = PAD + 28  # first pill row, below the category labels
    H = top + max(len(items) for _, items in TOOLBOX) * STEP - 8 + PAD
    names = ". ".join(f"{label}: {', '.join(items)}" for label, items in TOOLBOX)
    doc = Doc(W, H, f"Toolbox. {names}.")
    doc.panel(RADIUS_PANEL)
    for i, (label, items) in enumerate(TOOLBOX):
        x = PAD + i * col
        doc.add(doc.text(SEMIBOLD, label, x, PAD + 12, 14, ACCENT))
        for j, item in enumerate(items):
            doc.pill(item, x + 0.5, top + j * STEP + 0.5, TEXT)
    return doc


LINKS = [("linkedin", "LinkedIn"), ("homepage", "oberdiek.net"), ("scholar", "Google Scholar"), ("email", "Email")]


def link_button(label: str):
    doc = Doc(math.ceil(MEDIUM.width(label, 14)) + 32, 36, label)
    doc.panel(RADIUS_CONTROL, SURFACE, ACTION)
    doc.add(doc.text(MEDIUM, label, doc.w / 2, 23, 14, ACTION, anchor="middle"))
    return doc


def main():
    for old in OUT.glob("*.svg"):
        old.unlink()
    write("header.svg", header())
    for letter, (slug, *rest) in zip("ABCDEF", PROJECTS):
        write(f"card-{slug}.svg", card(letter, *rest))
    for slug, label in LINKS:
        write(f"link-{slug}.svg", link_button(label))
    write("toolbox.svg", toolbox())
    print(f"wrote {len(list(OUT.glob('*.svg')))} files to {OUT}")


if __name__ == "__main__":
    main()
