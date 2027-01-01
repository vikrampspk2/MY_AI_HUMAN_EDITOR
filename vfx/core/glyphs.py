"""Octagonal athletic condensed glyphs. Units: cap height 1000, y up. No font, no rounding."""
H, S, C, K = 1000, 185, 115, 55          # height, stroke, outer chamfer, inner chamfer
SHEAR = 0.26                              # italic: x += SHEAR*y

def _oct(x0, y0, x1, y1, c):
    return [(x0+c,y0),(x1-c,y0),(x1,y0+c),(x1,y1-c),(x1-c,y1),(x0+c,y1),(x0,y1-c),(x0,y0+c)]

def _D(w=540):
    return w, [[(0,0),(w-C,0),(w,C),(w,H-C),(w-C,H),(0,H)],
               [(S,S),(w-S-K,S),(w-S,S+K),(w-S,H-S-K),(w-S-K,H-S),(S,H-S)]]
def _O(w=540):
    return w, [_oct(0,0,w,H,C), _oct(S,S,w-S,H-S,K)]
def _E(w=440):
    m0, m1 = (H-S)/2, (H+S)/2
    return w, [[(0,0),(w,0),(w,S),(S,S),(S,m0),(w-40,m0),(w-40,m1),(S,m1),(S,H-S),(w,H-S),(w,H),(0,H)]]
def _L(w=420):
    return w, [[(0,0),(w,0),(w,S),(S,S),(S,H),(0,H)]]
def _C(w=520, t=335):
    return w, [[(C,0),(w-C,0),(w,C),(w,t),(w-S,t),(w-S,S+K),(w-S-K,S),(S+K,S),(S,S+K),(S,H-S-K),
                (S+K,H-S),(w-S-K,H-S),(w-S,H-S-K),(w-S,H-t),(w,H-t),(w,H-C),(w-C,H),(C,H),(0,H-C),(0,C)]]
def _I():
    return S, [[(0,0),(S,0),(S,H),(0,H)]]
def _V(w=580):
    return w, [[(0,H),(S+10,H),(w/2,330),(w-S-10,H),(w,H),(w/2+110,0),(w/2-110,0)]]
def _W(w=800):
    return w, [[(110,0),(0,H),(170,H),(250,320),(320,780),(480,780),(550,320),(630,H),(800,H),
                (690,0),(500,0),(400,520),(300,0)]]
def _M(w=640):
    return w, [[(0,0),(0,H),(200,H),(320,620),(440,H),(640,H),(640,0),(465,0),(465,640),
                (370,350),(270,350),(175,640),(175,0)]]
def _7(w=480):
    return w, [[(0,H),(w,H),(w,850),(270,0),(55,0),(270,800),(0,800)]]

GLYPHS = {"D":_D(),"O":_O(),"0":_O(),"E":_E(),"L":_L(),"C":_C(),"I":_I(),"V":_V(),"W":_W(),"M":_M(),"7":_7()}

def layout(word, track=70, shear=SHEAR):
    """-> [(char, [outer, hole...])], total_width. Polygons are sheared and placed on the baseline."""
    out, x = [], 0.0
    for ch in word:
        if ch == " ":
            x += 260; continue
        w, loops = GLYPHS[ch]
        out.append((ch, [[(px + x + shear*py, py) for px, py in L] for L in loops]))
        x += w + track
    return out, x - track + shear*H
