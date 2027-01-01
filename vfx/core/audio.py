"""Find the biggest drop and place it on 14.000 s. Input: mono float array."""
import numpy as np

def energy_db(x, sr, hop=0.01):
    h = int(sr*hop); m = len(x)//h
    e = (x[:m*h].reshape(m, h)**2).mean(1)
    return 10*np.log10(e + 1e-9)

def find_drop(x, sr, hop=0.01, win=0.6, min_t=1.0, min_pre_db=-55.0):
    d = energy_db(x, sr, hop); k = int(win/hop)
    c = np.concatenate([[0], np.cumsum(d)])
    i = np.arange(k, len(d)-k)
    pre_mean = (c[i] - c[i-k]) / k
    post_mean = (c[i+k] - c[i]) / k
    score = post_mean - pre_mean
    # Ignore any candidate at t < min_t or where preceding win seconds is silence (< -55 dB)
    valid = (i * hop >= min_t) & (pre_mean >= min_pre_db)
    if not np.any(valid):
        valid = (i * hop >= min_t)
    score = np.where(valid, score, -np.inf)
    best = int(i[score.argmax()])
    near = np.arange(max(1, best-int(.15/hop)), min(len(d), best+int(.15/hop)))
    return float(near[(d[near]-d[near-1]).argmax()] * hop)      # snap to the transient itself

def ffmpeg_filter(drop_s, target=14.0, dur=19.875):
    off = drop_s - target
    head = f"atrim=start={off:.3f},asetpts=PTS-STARTPTS" if off >= 0 else f"adelay={int(round(-off*1000))}:all=1"
    return (f"{head},apad,atrim=end={dur},asetpts=PTS-STARTPTS,"
            f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000,afade=t=out:st={dur-0.6:.3f}:d=0.6")

def similarity(a, b, sr, max_lag=5.0):
    """Peak normalised correlation of onset envelopes; > 0.6 means the same recording."""
    def onset(x):
        o = np.maximum(np.diff(energy_db(x, sr)), 0); o -= o.mean()
        return o
    a, b = onset(a), onset(b); best, L = 0.0, int(max_lag/0.01)
    for lag in range(-L, L+1):
        u, v = (a[lag:], b) if lag >= 0 else (a, b[-lag:])
        n = min(len(u), len(v))
        if n > 200:
            u, v = u[:n]-u[:n].mean(), v[:n]-v[:n].mean()
            best = max(best, float(u@v / (np.linalg.norm(u)*np.linalg.norm(v) + 1e-9)))
    return best
