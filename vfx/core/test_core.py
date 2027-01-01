import numpy as np, cv2, timeline as T, audio as A, comp as C, lightning as Lg
from glyphs import GLYPHS, layout

def cross(o,a,b): return (a[0]-o[0])*(b[1]-o[1])-(a[1]-o[1])*(b[0]-o[0])
def hit(p1,p2,p3,p4):
    return cross(p3,p4,p1)*cross(p3,p4,p2) < 0 and cross(p1,p2,p3)*cross(p1,p2,p4) < 0
for ch,(w,loops) in GLYPHS.items():
    E = [(L[i], L[(i+1)%len(L)]) for L in loops for i in range(len(L))]
    for i in range(len(E)):
        for j in range(i+1, len(E)):
            assert not hit(*E[i], *E[j]), f"self-intersection in {ch}"
    for x,y in sum(loops, []): assert 0 <= x <= w and 0 <= y <= 1000, ch

assert T.N/T.FPS == 19.875
assert [n for s,a,b in T.SHOTS for n in range(a,b+1)] == list(range(T.N)), "shot map gap/overlap"
assert sorted(sum((T.shard_frames(i) for i in range(16)), [])) == list(range(T.N))
assert abs(T.zoom(336)-2.15) < 1e-9 and T.zoom(408) == 1.0 and T.zoom(476) == 1.0
assert all(T.zoom(n) >= T.zoom(n+1) for n in range(336, 476))

sr = 48000; rng = np.random.default_rng(1)
for drop in (8.0, 17.3):
    x = rng.standard_normal(sr*30)*0.02
    x[int(4*sr):int(5*sr)] *= 2; x[int(drop*sr):] *= 15
    got = A.find_drop(x, sr); assert abs(got-drop) < 0.03, (drop, got)
    assert A.similarity(x, x, sr) > 0.99
    assert A.similarity(x, rng.standard_normal(sr*30)*0.1, sr) < 0.4

# Verify find_drop ignores leading silence (< -55 dB) and t < 1.0s
x_sil = rng.standard_normal(sr*30)*0.02
x_sil[:int(0.8*sr)] = 0.0
x_sil[int(16.0*sr):] *= 15
got_sil = A.find_drop(x_sil, sr)
assert abs(got_sil - 16.0) < 0.05, f"find_drop latched onto leading silence: {got_sil}"

a = Lg.render(Lg.bolt((100,760),(1500,40), 5, 10), 1920, 810)
b = Lg.render(Lg.bolt((100,760),(1500,40), 5, 11), 1920, 810)
assert np.abs(a-b).sum() > 100, "bolt is frozen"
g = lambda v: cv2.GaussianBlur(v, (0,0), 25)
assert np.abs(g(a)-g(b)).max() < 0.30*g(a).max(), "bolt jumps instead of crackling"
assert np.array_equal(a, Lg.render(Lg.bolt((100,760),(1500,40), 5, 10), 1920, 810))
assert np.array_equal(C.sparks(50,1920,810), C.sparks(50,1920,810))
print("ALL CORE TESTS PASSED")

# --- proof image ---
def draw_word(word, capH, cx, cy, w=1920, h=810):
    glyphs, tw = layout(word); s = capH/1000; ss = 4
    m = np.zeros((h*ss, w*ss), np.uint8)
    for _, loops in glyphs:
        P = [np.array([((cx - tw*s/2 + x*s)*ss, (cy + capH/2 - y*s)*ss) for x,y in L], np.int32) for L in loops]
        cv2.fillPoly(m, [P[0]], 255)
        for hole in P[1:]:
            cv2.fillPoly(m, [hole], 0)
    return cv2.resize(m, (w,h), interpolation=cv2.INTER_AREA).astype(np.float32)/255

sheet = []
for words in ([("WELCOME",330,960,405)], [("DEVI",390,960,300),("70 MM",120,960,620)]):
    al = np.zeros((810,1920), np.float32)
    for w_ in words: al = np.maximum(al, draw_word(*w_))
    bg = Lg.render(Lg.bolt((520,800),(1420,30), 11, 3), 1920, 810) + 0.35*C.sparks(9,1920,810)
    img = C.over(np.repeat((al*0.23)[...,None],3,2), al, np.repeat(C.shoulder(bg)[...,None],3,2))
    sheet.append(C.to_u8(img, 1))
cv2.imwrite("proof.png", np.vstack(sheet))

# Verify hollow counters in D, O, 0 punched to 0
m_o = draw_word("O", 390, 960, 405)
assert m_o[405, 960] == 0.0, f"O counter not punched: {m_o[405, 960]}"

assert not T.active_strikes(348) and not T.active_strikes(420)
for f in sorted({s[0] for s in T.STRIKES}): assert max(b for *_, b in T.active_strikes(f)) > 0.85, f
assert max(T.flash(348)) == 0 and max(T.flash(420)) == 0 and min(T.flash(468)) > 0.85
blk = C.to_u8(np.zeros((810,1920,3), np.float32), 5); assert blk.max() == 0, "void not pure black"
g = C.to_u8(np.full((810,1920,3), 0.23, np.float32), 5); assert (g[...,0]==g[...,2]).all() and 128 <= np.median(g) <= 137

# Verify zoom_about INTER_LINEAR bounds on step edge alpha
step_a = np.zeros((100, 100), np.float32); step_a[50:, :] = 1.0
z_a = C.zoom_about(step_a, 2.15, 50, 50, interp=cv2.INTER_LINEAR, clip=(0.0, 1.0))
assert z_a.min() >= 0.0 and z_a.max() <= 1.0
print("CUES, BLACK LEVEL, MONO AND SILVER TARGET PASSED")
