from pathlib import Path
from PIL import Image, ImageDraw
import math
import shutil

ROOT = Path(__file__).resolve().parents[1]
NAVY = "#081B36"
JADE = "#338781"
MINT = "#65C2B0"
WHITE = "#F7FAFC"
# The approved vane: two aerodynamic blades align around an intuition pivot.
UPPER = [(220,232), ((304,112),(371,84),(456,84)), ((576,84),(626,80),(700,54)),
         ((641,103),(567,134),(495,158)), ((487,145),(476,140),(465,141)),
         ((446,141),(434,155),(433,176)), ((356,185),(291,197),(220,232))]
LOWER = [(248,279), ((318,231),(370,209),(440,188)), ((449,203),(472,209),(488,197)),
         ((502,187),(501,176),(495,170)), ((559,148),(605,129),(642,115)),
         ((599,207),(547,258),(478,261)), ((392,264),(321,241),(248,279))]
VIEW = (200, 40, 520, 260)
PIVOT = (465, 173, 18)

def svg_path(segments):
    x,y=segments[0]
    return 'M' + f'{x} {y}' + ''.join(' C'+' '.join(f'{x} {y}' for x,y in c) for c in segments[1:]) + ' Z'

def svg_body(dark=False):
    return (f'<path d="{svg_path(UPPER)}" fill="{WHITE if dark else NAVY}"/>'
            f'<path d="{svg_path(LOWER)}" fill="{MINT if dark else JADE}"/>'
            f'<circle cx="{PIVOT[0]}" cy="{PIVOT[1]}" r="{PIVOT[2]}" fill="{WHITE if dark else NAVY}"/>')

def write_svg(path, dark=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="200 40 520 260" role="img" aria-label="Intuvane">{svg_body(dark)}</svg>\n', encoding="utf-8")

def points(segments):
    result=[segments[0]]
    p0=segments[0]
    for p1,p2,p3 in segments[1:]:
        for step in range(1,51):
            t=step/50; u=1-t
            result.append(tuple(u**3*p0[k]+3*u*u*t*p1[k]+3*u*t*t*p2[k]+t**3*p3[k] for k in (0,1)))
        p0=p3
    return result

def raster(width, height, *, dark=False, icon=False, maskable=False):
    scale=4
    im=Image.new('RGBA',(width*scale,height*scale),(0,0,0,0))
    d=ImageDraw.Draw(im)
    if icon:
        d.rectangle((0,0,width*scale,height*scale),fill=NAVY)
        # Preserve the entire mark within the PWA maskable safe zone.
        target_w=width*(0.72 if maskable else 0.84); target_h=target_w/2
        ox=(width-target_w)/2; oy=(height-target_h)/2
    else:
        target_w=width; target_h=height; ox=oy=0
    x0,y0,vw,vh=VIEW
    def tr(p):
        return ((ox+(p[0]-x0)*target_w/vw)*scale,(oy+(p[1]-y0)*target_h/vh)*scale)
    d.polygon([tr(p) for p in points(UPPER)],fill=WHITE if dark else NAVY)
    d.polygon([tr(p) for p in points(LOWER)],fill=MINT if dark else JADE)
    x,y,r=PIVOT; d.ellipse([tr((x-r,y-r)),tr((x+r,y+r))],fill=WHITE if dark else NAVY)
    return im.resize((width,height),Image.Resampling.LANCZOS)

def main():
    assets=ROOT/'Frontend/assets/branding'; assets.mkdir(parents=True,exist_ok=True)
    frontend=ROOT/'Frontend/web/brand'; frontend.mkdir(parents=True,exist_ok=True)
    backend=ROOT/'Backend/static/brand'; backend.mkdir(parents=True,exist_ok=True)
    docs=ROOT/'docs/brand'; docs.mkdir(parents=True,exist_ok=True)
    for suffix,dark in [('',False),('-dark',True)]:
        name=f'intuvane-mark{suffix}.svg'
        write_svg(docs/name,dark)
        shutil.copyfile(docs/name,frontend/name)
        shutil.copyfile(docs/name,backend/name)
        raster(512,256,dark=dark).save(assets/f'intuvane-mark{suffix}.png')
        # Horizontal vector lockup for branding packs. UI uses live accessible text.
        logo=f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 220" role="img" aria-label="Intuvane"><g transform="translate(-125 5) scale(.63)">{svg_body(dark)}</g><text x="350" y="144" font-family="Inter, Segoe UI, Arial, sans-serif" font-weight="600" font-size="95" fill="{WHITE if dark else NAVY}">Intuvane</text></svg>\n'
        (docs/f'intuvane-logo{suffix}.svg').write_text(logo,encoding='utf-8')
    icon_svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" role="img" aria-label="Intuvane"><rect width="100" height="100" rx="18" fill="{NAVY}"/><g transform="translate(-22 24) scale(.16)">{svg_body(True)}</g></svg>\n'
    for folder in (docs,frontend,backend):
        (folder/'intuvane-app-icon.svg').write_text(icon_svg,encoding='utf-8')
    for size in (192,512):
        raster(size,size,dark=True,icon=True).save(ROOT/f'Frontend/web/icons/Icon-{size}.png')
        raster(size,size,dark=True,icon=True,maskable=True).save(ROOT/f'Frontend/web/icons/Icon-maskable-{size}.png')
    raster(32,32,dark=True,icon=True).save(ROOT/'Frontend/web/favicon.png')
    shutil.copyfile(ROOT/'Frontend/web/favicon.png',backend/'favicon.png')
    for density,size in [('mdpi',48),('hdpi',72),('xhdpi',96),('xxhdpi',144),('xxxhdpi',192)]:
        raster(size,size,dark=True,icon=True).save(ROOT/f'Frontend/android/app/src/main/res/mipmap-{density}/ic_launcher.png')
    shutil.copyfile(ROOT/'Frontend/web/icons/Icon-512.png',docs/'intuvane-app-icon.png')

if __name__ == '__main__':
    main()
