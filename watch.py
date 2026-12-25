"""GitHub's timer often starts runs hours late. So once Chester is awake and something is due
within 10 hours, it stays awake, does each job on time, and hands over to a fresh run before
GitHub's 6-hour limit. With nothing due, it stops and waits for the timer."""
import os, subprocess, sys, time
LIMIT = float(os.environ.get("MAX_MINUTES") or 315)*60; AHEAD = 10*3600; T0 = time.time(); fails = 0
sh = lambda *a: subprocess.run(a, text=True, capture_output=True)

def save():
    if sh("git", "diff", "--quiet", "data.json").returncode == 0: return
    sh("git", "commit", "-q", "-m", "Chester update", "data.json")
    for i in range(3):
        if sh("git", "pull", "-q", "--rebase").returncode == 0 and sh("git", "push", "-q").returncode == 0: print("pushed", flush=True); return
        time.sleep(10)
    raise RuntimeError("could not save to GitHub")

while True:
    try:
        sh("git", "pull", "-q", "--rebase"); p = sh(sys.executable, "chester.py", *sys.argv[1:]); print(p.stdout, p.stderr[-2000:], flush=True); sys.argv[1:] = []
        if p.returncode: raise RuntimeError("chester.py failed")
        save(); out = sh(sys.executable, "chester.py", "--next").stdout.strip()
        if out != "none": wait = int(out)
        fails = 0
    except Exception as x:
        fails += 1; print("problem:", x, flush=True); sh("git", "rebase", "--abort"); sh("git", "checkout", "--", "data.json"); out, wait = "retry", 300
        if fails == 4: sys.exit("four problems in a row")          # GitHub then emails the owner
    if out == "none" or wait > AHEAD: print("nothing due soon, stopping", flush=True); break
    left = LIMIT-(time.time()-T0); print(f"next job in {wait/60:.0f} min", flush=True)
    if wait > left:
        time.sleep(max(left, 0)); q = sh("gh", "workflow", "run", "chester.yml", "--ref", "main"); print("handed over", q.returncode, q.stderr, flush=True); sys.exit(q.returncode)
    time.sleep(max(wait, 5))
