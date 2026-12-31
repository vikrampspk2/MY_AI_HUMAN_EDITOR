"""Stage 1: push a GPU kernel, watch it, and hand over to CPU after 3 minutes of queue.
Writes engine=cpu or engine=kaggle_done to GITHUB_OUTPUT and always exits 0."""
import json, os, re, shutil, subprocess, sys, time
from pathlib import Path

SLUG = "devi-70mm-4k-master"
POLL, QUEUE_LIMIT, RUN_LIMIT, STALE_GRACE = 15, 180, 40 * 60, 30
DEAD = {"error", "cancelacknowledged", "cancelrequested"}

KERNEL = '''import os, shutil, subprocess, sys, time
if time.time() > {deadline}:
    sys.exit("Started after the failover deadline; GitHub CPU already owns this render.")
def sh(*c): subprocess.run(c, check=True)
sh("git", "clone", "--quiet", "https://github.com/{repo}.git", "/kaggle/tmp_repo")
os.chdir("/kaggle/tmp_repo")
sh("git", "checkout", "--quiet", "{sha}")
os.environ["AUDIO_START"] = {audio!r}
sh("bash", "pipeline/run_all.sh", "all")
for name in os.listdir("out"):
    shutil.copy2("out/" + name, "/kaggle/working/" + name)
open("/kaggle/working/run_id.txt", "w").write("{run_id}")
'''


def normalise(output):
    """'... has status "KernelWorkerStatus.QUEUED"' or 'queued' -> 'queued'; anything else 'unknown'."""
    m = re.search(r'has status\s+"?([A-Za-z_.]+)', output) or re.fullmatch(r"\s*([A-Za-z_.]+)\s*", output)
    return m.group(1).split(".")[-1].lower().replace("_", "") if m else "unknown"


def watch(status, now=time.monotonic, sleep=time.sleep):
    """Returns (engine_ready, reason). status() returns the raw CLI output."""
    start, running_since, last_alive = now(), None, None
    while True:
        state, t = normalise(status()), now()
        print(f"[kaggle] t+{t - start:4.0f}s status={state}", flush=True)
        early = last_alive is None and t - start < STALE_GRACE  # may still show the previous version
        if state == "complete" and not early:
            return True, "complete"
        if state in DEAD and not early:
            return False, f"kernel reported {state}"
        if state == "running":
            running_since = t if running_since is None else running_since
            last_alive = t
        elif state == "queued":
            last_alive = t
        if running_since is None:
            if t - start >= QUEUE_LIMIT:
                return False, f"not running after {QUEUE_LIMIT}s (last status: {state})"
        elif t - running_since >= RUN_LIMIT:
            return False, "exceeded 40 minute run limit"
        elif t - last_alive >= QUEUE_LIMIT:
            return False, f"unresponsive for {QUEUE_LIMIT}s"
        sleep(POLL)


def cli(*args, timeout=600):
    try:
        p = subprocess.run(["kaggle", *args], capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout + p.stderr
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, f"CLI failure: {e}"


def attempt():
    env = os.environ
    if env.get("FORCE_CPU") == "true":
        return "cpu", "force_cpu requested"
    if env.get("RENDER_MODE") == "preview":
        return "cpu", "preview mode goes straight to CPU"
    user = env.get("KAGGLE_USERNAME", "").strip().lower()
    if not user or not (env.get("KAGGLE_KEY") or env.get("KAGGLE_API_TOKEN")):
        return "cpu", "Kaggle secrets are missing"
    for empty in ("KAGGLE_KEY", "KAGGLE_API_TOKEN"):
        if not env.get(empty):
            env.pop(empty, None)
    ref, run_id = f"{user}/{SLUG}", f"{env['GITHUB_RUN_ID']}-{env.get('GITHUB_RUN_ATTEMPT', '1')}"
    kdir = Path("kaggle_build")
    kdir.mkdir(exist_ok=True)
    (kdir / "kernel.py").write_text(KERNEL.format(
        deadline=int(time.time()) + QUEUE_LIMIT + 60, repo=env["GITHUB_REPOSITORY"], sha=env["GITHUB_SHA"],
        audio=env.get("AUDIO_START", "auto"), run_id=run_id))
    (kdir / "kernel-metadata.json").write_text(json.dumps({
        "id": ref, "title": SLUG, "code_file": "kernel.py", "language": "python", "kernel_type": "script",
        "is_private": True, "enable_gpu": True, "enable_internet": True, "dataset_sources": [],
        "competition_sources": [], "kernel_sources": []}, indent=1))
    code, text = cli("kernels", "push", "-p", str(kdir))
    print(text)
    if code != 0 or re.search(r"push error|\b40[13]\b|unauthorized|forbidden|maximum", text, re.I):
        return "cpu", "kernel push failed"
    done, why = watch(lambda: cli("kernels", "status", ref, timeout=60)[1])
    if not done:
        return "cpu", why
    out = Path("out")
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir()
    code, text = cli("kernels", "output", ref, "-p", str(out), "-o", timeout=900)
    print(text[-2000:])
    stamp = out / "run_id.txt"
    if not stamp.exists() or stamp.read_text().strip() != run_id:
        return "cpu", "outputs are missing or belong to another run"
    import composite
    for name in (composite.C.CLEAN, composite.C.MARKED):
        composite.validate(out / name)
    return "kaggle_done", "both masters verified"


def main():
    try:
        engine, why = attempt()
    except Exception as e:
        engine, why = "cpu", f"{type(e).__name__}: {e}"
    print(f"::notice::engine={engine} ({why})")
    with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a") as f:
        f.write(f"engine={engine}\n")


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    main()
