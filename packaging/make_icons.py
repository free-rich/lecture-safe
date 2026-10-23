"""Rebuild original Lecture Safe icons: pip install pillow; python packaging/make_icons.py."""
from pathlib import Path
from PIL import Image, ImageDraw

assets=Path(__file__).resolve().parents[1]/'assets'
assets.mkdir(exist_ok=True)
size=1024
im=Image.new('RGBA',(size,size))
mask=Image.new('L',im.size)
ImageDraw.Draw(mask).rounded_rectangle((24,24,1000,1000),radius=218,fill=255)
for y in range(size):
    t=y/(size-1)
    ImageDraw.Draw(im).line((0,y,size,y),fill=(int(23-11*t),int(53-25*t),int(70-27*t),255))
im.putalpha(mask)
d=ImageDraw.Draw(im)
# Film frame, with visible perforations and a clear central play glyph.
d.rounded_rectangle((172,208,852,748),radius=72,fill='#24495B',outline='#4B7182',width=12)
for x in (203,769):
    for y in (266,374,482,590):
        d.rounded_rectangle((x,y,x+50,y+48),radius=12,fill='#102B3A')
d.rounded_rectangle((290,258,734,696),radius=36,fill='#132F40')
d.polygon([(422,347),(422,605),(627,476)],fill='#F3FCFF')
# Safety shield, lower right; does not obscure the play symbol.
d.polygon([(724,555),(871,612),(855,772),(813,847),(724,902),(635,847),(593,772),(577,612)],fill='#42DFC0')
d.line([(659,727),(706,774),(791,675)],fill='#113D42',width=28,joint='curve')
im.save(assets/'lecture-safe.png')
im.save(assets/'lecture-safe.ico',sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
im.save(assets/'lecture-safe.icns')
print('Generated PNG, Windows ICO and macOS ICNS')
