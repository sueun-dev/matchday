#!/usr/bin/env python3
"""Render docs/images/architecture.png for MatchDay (Pillow; asset tooling only)."""
import math
import os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
BG = (11, 16, 32); PANEL = (18, 26, 51); TXT = (232, 237, 255); MUTED = (139, 153, 192)
LINE = (35, 48, 79); GREEN = (22, 196, 127); BLUE = (91, 140, 255); AMBER = (245, 183, 61)
PURPLE = (180, 140, 255)
MONO = "/System/Library/Fonts/Menlo.ttc"


def F(sz, bold=False):
    try:
        return ImageFont.truetype(MONO, sz, index=1 if bold else 0)
    except Exception:
        return ImageFont.truetype(MONO, sz)


def head(d, p1, p2, color, s=13):
    a = math.atan2(p2[1] - p1[1], p2[0] - p1[0])
    d.polygon([p2, (p2[0] - s * math.cos(a - .5), p2[1] - s * math.sin(a - .5)),
               (p2[0] - s * math.cos(a + .5), p2[1] - s * math.sin(a + .5))], fill=color)


def main():
    W, Hh = 1680, 820
    img = Image.new("RGB", (W, Hh), BG)
    d = ImageDraw.Draw(img)
    ft = F(34, True); fb = F(22, True); fs = F(17); fe = F(16)
    d.text((W // 2, 42), "MatchDay  -  human-in-the-loop agent architecture", font=ft, fill=TXT, anchor="mm")
    d.text((W // 2, 82), "Gemini brain (Agent Development Kit)  ·  MongoDB MCP data superpower  ·  nothing is booked until you approve",
           font=fs, fill=MUTED, anchor="mm")

    def box(cx, cy, w, h, title, sub, edge, tcol=TXT):
        d.rounded_rectangle([cx - w // 2, cy - h // 2, cx + w // 2, cy + h // 2], radius=12,
                            fill=PANEL, outline=edge, width=3)
        d.text((cx, cy - (12 if sub else 0)), title, font=fb, fill=tcol, anchor="mm")
        if sub:
            d.text((cx, cy + 17), sub, font=fs, fill=MUTED, anchor="mm")

    def hl(x1, x2, y, color, label):
        d.line([x1, y, x2, y], fill=color, width=3); head(d, (x1, y), (x2, y), color)
        d.text(((x1 + x2) // 2, y - 20), label, font=fe, fill=color, anchor="mm")

    # top pipeline
    box(150, 240, 200, 86, "Fan", "teams · budget · window", (120, 130, 160))
    box(470, 240, 250, 104, "Orchestrator", "control plane · authority", BLUE, BLUE)
    box(800, 240, 210, 86, "Proposed plan", "itinerary + cost", (120, 130, 160))
    box(1110, 240, 220, 104, "APPROVAL GATE", "you stay in control", AMBER, AMBER)
    box(1430, 240, 190, 86, "Booked", "writes commit", GREEN, GREEN)
    hl(252, 343, 240, MUTED, "request")
    hl(597, 693, 240, MUTED, "proposes")
    hl(907, 998, 240, MUTED, "review")
    hl(1222, 1333, 240, GREEN, "approve")

    # re-plan loop over the top
    d.line([1110, 188, 1110, 140], fill=AMBER, width=3)
    d.line([1110, 140, 470, 140], fill=AMBER, width=3)
    d.line([470, 140, 470, 188], fill=AMBER, width=3); head(d, (470, 160), (470, 190), AMBER)
    d.text((790, 122), "disruption  ->  re-plan   (agent re-proposes; you approve again)", font=fe, fill=AMBER, anchor="mm")

    # brain + data below the orchestrator
    d.line([470, 292, 470, 360], fill=MUTED, width=3)
    d.line([300, 360, 720, 360], fill=MUTED, width=3)
    d.line([300, 360, 300, 408], fill=MUTED, width=3); head(d, (300, 380), (300, 410), MUTED)
    d.line([720, 360, 720, 408], fill=MUTED, width=3); head(d, (720, 380), (720, 410), MUTED)
    box(300, 460, 270, 96, "Brain", "Gemini via ADK / offline policy", BLUE, BLUE)
    d.text((300, 528), "decides: which match, flight, hotel", font=fe, fill=MUTED, anchor="mm")
    box(720, 460, 300, 96, "MongoDB MCP tools", "find · aggregate · insert · update", GREEN, GREEN)
    # mcp -> mongodb
    d.line([720, 508, 720, 588], fill=GREEN, width=3); head(d, (720, 560), (720, 590), GREEN)
    d.text((830, 548), "read", font=fe, fill=GREEN, anchor="lm")
    box(720, 632, 300, 84, "MongoDB / Atlas", "matches · transit · lodging", GREEN, GREEN)

    # writes only after approval: Gate -> MCP (dashed L-route)
    pts = [(1110, 292), (1110, 700), (720, 700), (720, 510)]
    for i in range(len(pts) - 1):
        x1, y1 = pts[i]; x2, y2 = pts[i + 1]
        n = 26
        for k in range(0, n, 2):
            xa = x1 + (x2 - x1) * k / n; ya = y1 + (y2 - y1) * k / n
            xb = x1 + (x2 - x1) * (k + 1) / n; yb = y1 + (y2 - y1) * (k + 1) / n
            d.line([xa, ya, xb, yb], fill=AMBER, width=2)
    head(d, (720, 540), (720, 510), AMBER)
    d.text((915, 716), "writes (insert/update) only after approval", font=fe, fill=AMBER, anchor="mm")

    # audit caption
    d.text((300, 612), "every MCP call is traced", font=fe, fill=PURPLE, anchor="mm")
    d.text((300, 636), "-> the whole plan is auditable", font=fe, fill=PURPLE, anchor="mm")

    img.save(os.path.join(HERE, "architecture.png"))
    print("wrote architecture.png", img.size)


if __name__ == "__main__":
    main()
