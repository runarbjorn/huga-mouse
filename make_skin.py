"""Build native Tk artwork from vector primitives. Pillow is needed only for this build."""
from PIL import Image, ImageDraw
from math import sin, cos, pi, exp, hypot
from zipfile import ZipFile, ZIP_STORED

ink='#10151f'
bg='#10151f'
side='#151c28'
panel='#1b2432'
pale='#b4c2d6'
white='#eff6ff'
mint='#65e1c0'
field='#273448'
deep='#102f30'
line='#2a384c'
selected='#203d40'


def mark(n):
    im=Image.new('RGBA',(512,512))
    d=ImageDraw.Draw(im)
    d.rounded_rectangle((4,4,507,507),radius=142,fill='#65e1c0')
    d.arc((78,78,434,434),94,356,fill=ink,width=37)
    d.ellipse((327,65,418,156),fill='#6251c7')
    d.polygon([(184,180),(246,405),(284,325),(368,415),(412,371),(325,285),(404,247)],ink)
    return im.resize((n,n),Image.Resampling.LANCZOS)


def pictogram(key,color,n):
    im=Image.new('RGBA',(120,120))
    d=ImageDraw.Draw(im)
    def path(*coords,width=9):
        points=[(x*5,y*5) for x,y in zip(coords[::2],coords[1::2])]
        d.line(points,fill=color,width=width,joint='curve')
        for x,y in points:
            r=width//2
            d.ellipse((x-r,y-r,x+r,y+r),fill=color)
    def circle(x,y,r,fill=None):
        d.ellipse(((x-r)*5,(y-r)*5,(x+r)*5,(y+r)*5),outline=color,width=9,fill=fill)
    def box(x,y,a,b,r=2):
        d.rounded_rectangle((x*5,y*5,a*5,b*5),r*5,outline=color,width=9)
    if key=='move':
        path(4,3,20,10,14,13,20,19,17,22,11,16,8,21,4,3)
    if key=='click':
        box(5,2,19,22,7);path(12,6,12,10);path(2,4,3,5);path(21,5,22,4)
    if key=='keys':
        box(1.5,5,22.5,19,3)
        for i in range(4):
            for j in range(2):
                path(5+i*4.5,9+j*3,5.4+i*4.5,9+j*3)
        path(8,15,16,15)
    if key=='sliders':
        for y,x in ((5,8),(12,16),(19,10)):
            path(2,y,x-2,y);path(x+2,y,22,y);circle(x,y,2.6)
    if key=='camera':
        path(3,7,7,7,9,4,15,4,17,7,21,7,22,8,22,19,21,20,3,20,2,19,2,8,3,7)
        circle(12,13,4.4)
    if key=='settings':
        circle(12,12,3.5)
        pts=[]
        for i in range(8):
            for a,r in ((-.39,8),(-.22,8),(-.15,10.4),(.15,10.4),(.22,8)):
                ang=i*pi/4+a
                pts.extend((12+r*cos(ang),12+r*sin(ang)))
        path(*pts,*pts[:2])
    if key=='bar':
        box(2,5,22,19,3)
        for i in (7,12,17):path(i,10,i,14,width=11)
    if key=='mini':
        box(2,4,22,20,3);box(11,11,19,17,1)
    if key=='back':
        path(8,4,3,9,8,14);path(3,9,15,9,18,10,20,12,21,15,20,18,18,20,10,20)
    if key=='pause':
        for x in (8,16):path(x,5,x,19,width=15)
    if key=='play':path(6,4,20,12,6,20,6,4)
    if key=='center':
        circle(12,12,8)
        for x,y in ((0,1),(0,-1),(1,0),(-1,0)):
            path(12+x*7,12+y*7,12+x*11,12+y*11)
        circle(12,12,1.5,color)
    if key=='precision':
        circle(10,10,7.5);path(15.5,15.5,21,21);path(7,10,13,10);path(10,7,10,13)
    if key=='scroll':
        path(7,7,12,2,17,7);path(7,17,12,22,17,17);path(12,3,12,21)
    if key=='save':
        path(3,3,16,3,21,8,21,21,3,21,3,3);path(8,3,8,9,15,9,15,3);path(7,21,7,14,17,14,17,21)
    if key=='tray':
        path(3,15,3,20,21,20,21,15);path(12,3,12,15);path(7,10,12,15,17,10)
    if key=='profile':
        box(2,4,22,20,3);circle(9,10,2.6);path(5,16,6,14.5,9,14,12,14.5,13,16);path(15.5,10,18,10);path(15.5,14,18,14)
    if key=='exit':
        path(12,2,12,12,width=10);d.arc((12,14,108,110),-55,235,fill=color,width=10)
    if key=='plus':path(5,12,19,12);path(12,5,12,19)
    if key=='minus':path(5,12,19,12)
    if key=='chevron':path(6,9,12,15,18,9)
    if key=='radio':
        circle(12,12,2,color)
        for r in (6,10.5):
            for start in (134,-46):d.arc(((12-r)*5,(12-r)*5,(12+r)*5,(12+r)*5),start,start+92,fill=color,width=8)
    if key=='check':path(4,12,10,18,20,6,width=12)
    return im.resize((n,n),Image.Resampling.LANCZOS)


def radar():
    w,h=800,600
    img=Image.new('RGB',(w,h))
    p=img.load()
    for y in range(h):
        for x in range(w):
            u,v=(x-w/2)/w,(y-h/2)/h
            a=exp(-8*((u+.28)**2+(v+.28)**2))
            b=exp(-7*((u-.45)**2+(v-.4)**2))
            p[x,y]=(int(13+4*a+20*b),int(25+26*a+9*b),int(40+25*a+37*b))
    d=ImageDraw.Draw(img,'RGBA')
    for x in range(0,w,40):
        for y in range(0,h,40):
            d.ellipse((x-2,y-2,x+2,y+2),fill=(163,223,249,58))
    for r in (75,150,225,300,375):
        d.ellipse((400-r,300-r,400+r,300+r),outline=(135,214,231,50),width=2)
    for i in range(72):
        a=i*pi/36
        r=232 if i%3 else 242
        d.line((400+225*cos(a),300+225*sin(a),400+r*cos(a),300+r*sin(a)),fill=(143,220,229,94),width=2)
    d.line((0,300,800,300),fill=(133,205,221,66),width=2)
    d.line((400,0,400,600),fill=(133,205,221,66),width=2)
    for x,y in ((32,32),(768,32),(768,568),(32,568)):
        d.line((x+(37 if x<400 else -37),y,x,y,x,y+(37 if y<300 else -37)),fill=(173,232,242,185),width=4)
    return img


def waves():
    img=Image.new('RGB',(600,390),side)
    d=ImageDraw.Draw(img,'RGBA')
    for j in range(29):
        path=[]
        for x in range(601):
            f=x/600
            y=185+4.3*j+61*sin(f*5-1.2+j*.076)+40*sin(f*8.5+j*.08)
            path.append((x,y))
        d.line(path,fill=(int(95+2*j),int(222-3*j),224,125-j*3),width=2)
    return img


def plate(w,h,r,bg,fill,edge=None):
    im=Image.new('RGBA',(4*w,4*h),bg)
    ImageDraw.Draw(im).rounded_rectangle((0,0,4*w-1,4*h-1),r*4,fill,outline=edge,width=4)
    return im


def build():
    mark(256).save('hugamus.ico',sizes=[(n,n) for n in (16,20,24,32,40,48,64,128,256)])
    mark(128).save('hugamus.png')
    grid,art=radar(),waves()
    with ZipFile('controls.zip','w',ZIP_STORED) as z:
        for percent in (100,125,150,175,200):
            def px(n):return round(n*percent/100)
            def save(key,im,w=None,h=None):
                if w is not None:im=im.resize((px(w),px(h)),Image.Resampling.LANCZOS)
                with z.open(f'{percent}/{key}.png','w') as f:im.save(f,format='PNG')
            save('brand',mark(px(39)))
            save('radar',grid,244,183)
            save('wave',art,202,131)
            for name in 'move click keys sliders camera settings bar mini back pause play center precision scroll save tray profile exit plus minus chevron radio check'.split():
                for shade,col in [('light',pale),('mint',mint),('dark',ink)]:
                    save(name+shade,pictogram(name,col,px(19 if name not in ('chevron','plus','minus') else 15)))
            for key,col,edge,r in [('card',panel,line,15),('btn',field,'#35455a',10),('hover','#344459','#526580',10),
                                   ('hold',selected,'#428875',10),('accent',mint,mint,10),('bright','#94efd6',mint,10),
                                   ('ghost',side,side,10),('nav',selected,selected,10),('flat',panel,panel,10),
                                   ('tag','#2a374b',None,6),('focus',field,mint,10),('active','#1b3939',None,12)]:
                # Tk tiles the middle of an image element. Tiny translucent tiles
                # make every full-panel redraw perform thousands of alpha blends.
                w,h=(360,210) if key=='card' else (180,46)
                base=bg if key=='card' else side if key in ('nav','ghost') else panel
                save(key,plate(w,h,r,base,col,edge).convert('RGB'),w,h)
            for state,col in [('off','#495972'),('on',mint),('onfocus','#a0f5dd'),('offfocus','#7187ab')]:
                im=plate(39,22,11,None,col)
                x=20 if state.startswith('on') else 3
                ImageDraw.Draw(im).ellipse((x*4,12,(x+16)*4-1,75),fill=ink if x==20 else white)
                save(state,im,39,22)
            for name,col in [('thumb',mint),('thumbfocus','#b2ffeb')]:
                im=plate(20,20,10,None,col)
                ImageDraw.Draw(im).ellipse((25,25,54,54),fill=deep)
                save(name,im,20,20)
            for name,colour in [('point',(97,249,209)),('reject',(255,185,93))]:
                im=Image.new('RGBA',(180,180))
                d=ImageDraw.Draw(im)
                for r in range(89,0,-1):
                    d.ellipse((90-r,90-r,90+r,90+r),fill=(*colour,int(150*(1-r/90)**2)))
                d.ellipse((49,49,131,131),outline=(*colour,190),width=4)
                d.ellipse((68,68,112,112),fill=colour)
                d.ellipse((79,79,101,101),fill=white)
                save(name,im,48,48)


if __name__=='__main__':
    build()
