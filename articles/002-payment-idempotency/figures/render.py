#!/usr/bin/env python3
"""Render original figures for Article 002 using Pillow (Python 3)."""
from pathlib import Path
from math import atan2, cos, sin, pi
from PIL import Image, ImageDraw, ImageFont
import os

OUT = Path(__file__).resolve().parent
FONT = Path(os.environ.get("INTER_FONT_DIR", "/usr/share/fonts/truetype/artifacts/inter"))
W, H = 1600, 930
BG = "#F5F3EF"
INK = "#20272B"
MUTED = "#596369"
STROKE = "#D9D6CE"
WHITE = "#FFFFFF"
ORANGE = "#AA4326"
ORANGE_BG = "#FFF0E6"
GREEN = "#20684D"
GREEN_BG = "#E9F5EE"
GRAY_BG = "#F1F3F3"

def font(size, bold=False):
    name = "Inter_700Bold.ttf" if bold else "Inter_400Regular.ttf"
    if (FONT / name).exists():
        return ImageFont.truetype(str(FONT / name), size)
    return ImageFont.truetype("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf", size)

def rect(d, box, fill=WHITE, outline=STROKE, radius=18, width=2):
    d.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)

def text(d, x, y, s, size=30, bold=False, color=INK, anchor="lt"):
    d.text((x,y), s, font=font(size,bold), fill=color, anchor=anchor)

def lines(d, x, y, texts, size=27, color=INK, bold=False, leading=37, anchor="lt"):
    for index, s in enumerate(texts):
        text(d, x, y + index * leading, s, size, bold, color, anchor)

def center(d, box, title, sub=None, fill=WHITE, outline=STROKE, titlecolor=INK):
    rect(d, box, fill, outline, 14)
    x=(box[0]+box[2])/2
    y=(box[1]+box[3])/2
    if sub:
        text(d,x,y-19,title,29,True,titlecolor,"mm")
        text(d,x,y+18,sub,23,False,MUTED,"mm")
    else:
        text(d,x,y,title,28,True,titlecolor,"mm")

def arrow(d, start, end, color=MUTED, width=4):
    d.line([start,end],fill=color,width=width)
    a=atan2(end[1]-start[1],end[0]-start[0])
    length=15
    d.polygon([end,(end[0]-length*cos(a-pi/6),end[1]-length*sin(a-pi/6)),
                   (end[0]-length*cos(a+pi/6),end[1]-length*sin(a+pi/6))],fill=color)

def base(title, subtitle):
    img=Image.new("RGB",(W,H),BG)
    d=ImageDraw.Draw(img)
    text(d,58,43,title,48,True)
    text(d,60,108,subtitle,26,False,MUTED)
    return img,d

def race():
    img,d=base("A read is not a reservation","E03 · Two requests arrive with the same idempotency key")
    for x, title, color, tint, atomic in [
        (58,"S02 · Check then act",ORANGE,ORANGE_BG,False),
        (814,"S03 · Atomic claim + charge",GREEN,GREEN_BG,True),
    ]:
        panel=(x,168,x+728,856)
        rect(d,panel,WHITE,STROKE,24)
        text(d,x+28,192,title,31,True)
        lane1=x+28;lane2=x+378
        boxes=[(lane1, lane1+322),(lane2,lane2+322)]
        for i,(l,r) in enumerate(boxes):
            center(d,(l,247,r,310),"Request "+("A" if i==0 else "B"),fill=GRAY_BG,outline=GRAY_BG)
            arrow(d,((l+r)//2,310),((l+r)//2,337))
            center(d,(l,342,r,414),"Lookup: missing",fill=WHITE)
            arrow(d,((l+r)//2,414),((l+r)//2,450))
        # Both reads were missing; difference is whether the write claims the identity.
        if not atomic:
            center(d,(lane1,458,lane1+322,544),"Create charge A","Save intent separately",ORANGE_BG,ORANGE,ORANGE)
            center(d,(lane2,458,lane2+322,544),"Create charge B","Save intent separately",ORANGE_BG,ORANGE,ORANGE)
            for l,r in boxes: arrow(d,((l+r)//2,545),((l+r)//2,585),ORANGE)
            center(d,(lane1,590,lane1+322,655),"Receipt A",fill=ORANGE_BG,outline=ORANGE_BG,titlecolor=ORANGE)
            center(d,(lane2,590,lane2+322,655),"Receipt B",fill=ORANGE_BG,outline=ORANGE_BG,titlecolor=ORANGE)
        else:
            center(d,(lane1,458,lane1+322,544),"Transaction wins","Claim + charge A",GREEN_BG,GREEN,GREEN)
            center(d,(lane2,458,lane2+322,544),"Claim rejected","No new charge",GRAY_BG,STROKE,INK)
            for l,r in boxes: arrow(d,((l+r)//2,545),((l+r)//2,585),GREEN)
            center(d,(lane1,590,lane1+322,655),"Receipt A",fill=GREEN_BG,outline=GREEN_BG,titlecolor=GREEN)
            center(d,(lane2,590,lane2+322,655),"Replay receipt A",fill=GREEN_BG,outline=GREEN_BG,titlecolor=GREEN)
        rect(d,(x+28,694,x+700,824),tint,tint,16)
        text(d,x+53,717,"1" if atomic else "2",64,True,color)
        text(d,x+126,733,"effective charge" if atomic else "effective charges",33,True,color)
        text(d,x+126,778,"Same intent, same receipt" if atomic else "Same intent, two receipts",24,False,MUTED)
    text(d,60,881,"Illustrative interleaving; either caller can win. Observed in all three repetitions per strategy.",23,False,MUTED)
    img.save(OUT/"local-race.png",optimize=True)

def recovery():
    img,d=base("Same retry. Different side effects.","E07 / E08 · The provider charged, but the API has not saved its confirmation")
    top=[(58,166,516,292),(571,166,1029,292),(1084,166,1542,292)]
    center(d,top[0],"Provider records charge A","$49.90 persisted",WHITE)
    center(d,top[1],"Outcome unresolved","Timeout or API stops",ORANGE_BG,ORANGE,ORANGE)
    center(d,top[2],"Client retries","Same client intent key",WHITE)
    arrow(d,(516,229),(565,229))
    arrow(d,(1029,229),(1078,229))
    for x,title,accent,tint,protected in [
        (58,"S04 · Local protection only",ORANGE,ORANGE_BG,False),
        (814,"S05 · Provider identity enforced",GREEN,GREEN_BG,True),
    ]:
        rect(d,(x,344,x+728,855),WHITE,STROKE,24)
        text(d,x+27,371,title,30,True)
        text(d,x+28,424,"Retry to provider",24,True,MUTED)
        center(d,(x+28,461,x+700,530),
               "Reuse persisted provider key" if protected else "No provider idempotency key",
               fill=GRAY_BG,outline=GRAY_BG)
        arrow(d,(x+364,531),(x+364,552))
        center(d,(x+28,557,x+700,636),
               "Return existing charge A" if protected else "Create new charge B",
               "No additional effect" if protected else "Second $49.90 effect",
               tint,accent,accent)
        # Side-by-side authoritative totals with explicit labels.
        for offset, number, label, col, bg in [
            (28,"1","API confirmation",INK,GRAY_BG),
            (374,"1" if protected else "2","Provider charges",accent,tint),
        ]:
            l=x+offset; r=l+326
            rect(d,(l,673,r,813),bg,bg,15)
            text(d,l+23,690,number,64,True,col)
            text(d,l+23,768,label,25,True,col)
    text(d,60,881,"Final counts after retry. Both strategies made two provider HTTP calls per case.",23,False,MUTED)
    img.save(OUT/"external-recovery.png",optimize=True)

if __name__ == "__main__":
    race()
    recovery()
