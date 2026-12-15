# -*- coding: utf-8 -*-
from PIL import Image, ImageDraw
import os, math
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
icons=os.path.join(ROOT,"src-tauri","icons"); os.makedirs(icons,exist_ok=True)
S=512
img=Image.new("RGBA",(S,S),(0,0,0,0)); d=ImageDraw.Draw(img)
# rounded square gradient
grad=Image.new("RGB",(S,S)); gd=grad.load()
for y in range(S):
    for x in range(S):
        t=(x+y)/(2*S)
        r=int(0x2f+(0x5b-0x2f)*t); g=int(0x7a+(0xa8-0x7a)*t); b=int(0xf6+(0xff-0xf6)*t)
        gd[x,y]=(r,g,b)
mask=Image.new("L",(S,S),0); md=ImageDraw.Draw(mask); md.rounded_rectangle((28,28,S-28,S-28),radius=112,fill=255)
img.paste(grad,(0,0),mask)
d=ImageDraw.Draw(img)
# paper sheet
d.rounded_rectangle((140,118,372,394),radius=26,fill=(255,255,255,245))
d.rounded_rectangle((140,118,372,394),radius=26,outline=(255,255,255,255),width=8)
# lines on paper
for i,y in enumerate((196,246,296,346)):
    d.rounded_rectangle((178,y,334 if i!=3 else 268,y+12),radius=6,fill=(110,140,210,210))
# route pin / check badge
d.ellipse((286,300,412,426),fill=(255,255,255,255))
d.ellipse((300,314,398,412),fill=(47,122,246,255))
d.line((324,364,344,386),fill=(255,255,255,255),width=14)
d.line((344,386,376,342),fill=(255,255,255,255),width=14)
img.save(os.path.join(icons,"icon.png"))
img.resize((32,32),Image.LANCZOS).save(os.path.join(icons,"32x32.png"))
img.resize((128,128),Image.LANCZOS).save(os.path.join(icons,"128x128.png"))
img.resize((256,256),Image.LANCZOS).save(os.path.join(icons,"128x128@2x.png"))
img.save(os.path.join(icons,"icon.ico"), sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
img.save(os.path.join(ROOT,"public","icon.png"))
print("icons ok")
