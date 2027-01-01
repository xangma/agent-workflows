"""Use the pinned HTCondor replay controls with a seven-event Git timeline."""
import json
from pathlib import Path


EVENTS = [
    ["Two worktrees", "Ada lowers the free shipping threshold. Ben reduces the express fee in the same file.",
     "agent-coordination ada\nagent-coordination ben", "2 agents / 1 Git project"],
    ["Overlap detected", "Both agents see the overlap before they commit. The demo saves their history so we can test each revision.",
     "shipping.py\nAda    50 → 40\nBen     8 → 6", "Advisory only / no file lock"],
    ["Baseline failed", "A Linux worker tests the original files. The completion watch reports failure and the test output confirms why.",
     "Free threshold      FAIL\nExpress fee         FAIL", "Exit 1 / 2 failed"],
    ["First pass", "Git can combine the two edits. HTCondor runs both tests against that tree and returns hashes for the files it ran.",
     "Free threshold      PASS\nExpress fee         PASS", "Exit 0 / both input hashes verified"],
    ["Merge conflict", "Ben also changes the threshold to 45. Agent Handoff finds a conflict before another job is submitted.",
     "shipping.py\nAda    40\nBen    45", "Conflict / no candidate to test"],
    ["Stale result", "Ben agrees on 40. The files are identical to the first passing version, yet Ben's commit changed. The old result is rejected.",
     "Source commit       changed\nTarget commit       same\nCombined files      same", "Stale / retest required"],
    ["Handoff verified", "Both tests pass again. The final check matches both commits and the merged tree. The temporary pool shuts down.",
     "Source commit       MATCH\nTarget commit       MATCH\nTested tree         MATCH", "3 jobs / 2 passing tests / exit 0"],
]


def save(path, times, jobs):
    if (len(times) != len(EVENTS) or any(type(t) not in (int, float) or not 0 <= t < 3600 for t in times)
            or times != sorted(set(times)) or len(jobs) != 3
            or any(type(n) is not int or n <= 0 for n in jobs)):
        raise ValueError("Unexpected pipeline timeline")
    pool = Path(__file__).resolve().parent / "pool"
    template = (pool / "sandbox/replay.html").read_text(encoding="utf-8")
    license_text = (pool / "LICENSE").read_text(encoding="utf-8")

    def replace(start, end, content):
        nonlocal template
        first = template.index(start)
        last = template.index(end, first + len(start))
        template = template[:first] + content + template[last:]

    template = template.replace("HTCondor job replay", "Agent Workflows")
    template = template.replace("A real scheduler run with a scripted coding client.",
                                "Two scripted agents. Real Git and HTCondor.")
    template = template.replace("Coding client", "Ada &amp; Ben")
    template = template.replace("docker compose run --rm --build sandbox", "python3 setup.py demo pipeline")
    # Consecutive Git decisions can be milliseconds apart. Give each event
    # reading time by default while retaining real timestamps and 1x playback.
    template = template.replace('<option value="1">1x',
                                '<option value="tour">Tour</option><option value="1">1x')
    replace("position = Math.min(end,", "last = now;", """
  const speed = $("speed").value;
  const next = times[active + 1] ?? end;
  const rate = speed === "tour" ? (next - times[active]) / 5 : Number(speed);
  position = Math.min(speed === "tour" ? next : end,
                      position + Math.max(now - last, 0) * rate / 1000);
  """)
    template = template.replace("</style>", """
nav { display:flex; gap:1.6rem; flex-wrap:wrap; font-size:1.15rem; margin:1rem 0 }
nav a { color:var(--teal); font-weight:bold; text-underline-offset:.2em }
footer code { overflow-wrap:anywhere }
</style>""")
    replace('<section id="experiment"', "</main>", "")
    template = template.replace("<noscript>", """<nav aria-label="Project links">
<a href="https://github.com/xangma/agent-workflows#quick-start">Get started</a>
<a href="https://github.com/xangma/agent-coordination">Agent Coordination</a>
<a href="https://github.com/xangma/agent-handoff">Agent Handoff</a>
<a href="https://github.com/xangma/htcondor-agent">HTCondor Agent</a>
</nav><noscript>""")
    data = json.dumps(dict(times=times, jobs=jobs, events=EVENTS)).replace("<", "\\u003c")
    replace("const run =", "const times =", "const run = " + data + ";\n"
            "{\nconst $ = id => document.getElementById(id);\nconst events = run.events;\n")
    replace("if (attempts &&", 'row.classList.add("failed")', "if ([2, 4, 5].includes(i)) {\n    ")
    replace("const lastEvent =", '["title", "summary"', """
  $("client").textContent = ["Editing", "Overlap", "Fixing", "Testing", "Conflict", "Retesting", "Verified"][i];
  const index = [-1, -1, 0, 1, -1, -1, 2][i];
  $("job").textContent = index < 0 ? "Idle" : "Job " + run.jobs[index] + ".0";
  """)
    template = template.replace("<head>", "<head>\n<!--\n" + license_text + "-->")
    with path.open("x", encoding="utf-8") as f:
        f.write(template)
    print("Saved the offline replay to", path)
