"""Draw the closer look: commits, pull requests, working hours, languages and kinds of work.

    python details.py [--draw-only]

Run this by hand, on a computer where the GitHub command line (gh) is signed in.
It needs to read private repositories, so the daily job does not run it and no
key for it is stored online. It keeps only totals: details.json and the card
hold no repository, project or people names.

The history of each repository is copied to a folder on this computer, without
file contents, so that the next run only has to collect what is new. The kind of
work comes from kinds.local.json, a map of repository name to kind, which git
ignores. A repository that is not in it counts as "Other".
"""
import argparse
import collections
import datetime as dt
import json
import math
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from city import FONT, ROOT, THEMES, text
from years import PAD, W, WEEKDAYS, bar, column, day_name, nice

START = 2024
CACHE = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/.cache"), "profile-details")
KINDS = os.path.join(ROOT, "kinds.local.json")
BULK = 500  # a commit with more files than this is an import or a move, and says nothing about languages
SKIP = ("node_modules/", "vendor/", "dist/", "/bin/", "/obj/", "packages/", "site-packages/", ".venv/")
LOCKS = ("package-lock.json", "pnpm-lock.yaml", "yarn.lock", "poetry.lock", "uv.lock", "cargo.lock", "packages.lock.json")
LANGUAGES = {
    "TypeScript": "ts tsx mts cts", "C# and .NET": "cs csproj sln slnx xaml cshtml razor props targets resx vb fs",
    "Python": "py pyi ipynb", "JavaScript and Vue": "js jsx mjs cjs vue", "Rust": "rs",
    "C and C++": "c cc cpp cxx h hh hpp", "Docs": "md mdx rst txt", "Config and CI": "json yml yaml toml ini cfg xml config env conf bicep tf addin gitignore gitattributes dockerfile dockerignore example",
    "Shell and scripts": "sh bash ps1 psm1 bat cmd", "HTML and CSS": "html htm css scss sass less", "SQL": "sql cypher", "Grasshopper": "gh ghx ghuser",
}
# models, pictures, built files and data: not something a commit wrote
ASSETS = set("""3dm 3dmbak dll png webp jpg jpeg gif svg ico pdf gha rhp mp4 mov webm wav mp3 exe msi zip 7z nupkg pdb pyc ji backup jsonl csv tsv
xlsx docx pptx rte rft rfa rvt log woff woff2 ttf otf eot glb gltf obj fbx stl bin dat db lock map cache tif tiff psd ai indd hdr exr skp dwg
dxf parquet npy pkl so lib""".split())
BY_END = {end: name for name, ends in LANGUAGES.items() for end in ends.split()}


def gh(path, *more):
    result = subprocess.run(["gh", "api", path, *more], capture_output=True, text=True, check=False, encoding="utf-8", timeout=120)
    if result.returncode:
        raise RuntimeError(f"gh api {path.split('?')[0]}: {result.stderr.strip()[:160]}")
    return json.loads(result.stdout)


def git(folder, *args):
    return subprocess.run(["git", "-C", folder, *args], capture_output=True, text=True, check=False, encoding="utf-8", errors="replace", timeout=900)


def repositories(login):
    """Every repository with commits by this account, leaving out forks of one that is already listed."""
    with ThreadPoolExecutor(8) as pool:
        pages, page = [], 1
        while not pages or len(pages[-1]) == 100:
            pages += pool.map(lambda number: gh(f"user/repos?per_page=100&page={number}"), range(page, page + 4))
            page += 4
        found = [repo for group in pages for repo in group if repo["size"]]
        mine = pool.map(lambda repo: bool(gh(f"repos/{repo['full_name']}/commits?author={login}&per_page=1")), found)
        found = [repo for repo, has in zip(found, mine) if has]
    originals = {repo["name"].lower() for repo in found if not repo["fork"]}
    return [repo for repo in found if not repo["fork"] or repo["name"].lower().lstrip(".") not in {name.lstrip(".") for name in originals}]


def collect(repo, emails):
    """The commits by these addresses in one repository, each with its date, subject and files."""
    folder = os.path.join(CACHE, repo["full_name"].replace("/", "__") + ".git")
    if os.path.isdir(folder):
        done = git(folder, "fetch", "--quiet", "--prune", "origin", "+refs/heads/*:refs/heads/*")
    else:
        done = subprocess.run(["git", "clone", "--quiet", "--bare", "--filter=blob:none", "--no-tags", f"https://github.com/{repo['full_name']}.git", folder],
                              capture_output=True, text=True, check=False, timeout=900)
    if done.returncode:
        raise RuntimeError(done.stderr.strip()[:200])
    log = git(folder, "log", "--branches", "--no-merges", "--no-renames", "--name-only", f"--since={START - 1}-12-01", "--regexp-ignore-case",
              *[f"--author=<{email}>" for email in emails], "--format=%x01%H%x02%aI%x02%s%x02")
    if log.returncode:
        raise RuntimeError(log.stderr.strip()[:200])
    commits = []
    for block in log.stdout.split("\x01")[1:]:
        sha, when, subject, files = block.split("\x02", 3)
        commits.append((sha, when, subject, [name for name in files.splitlines() if name]))
    return commits


def language(path):
    low = "/" + path.lower().strip('"')
    if any(part in low for part in SKIP) or low.endswith(LOCKS):
        return None
    end = low.rsplit("/", 1)[1].rsplit(".", 1)[-1]
    return None if end in ASSETS else BY_END.get(end, "Other")


def measure():
    user = gh("user")
    login = user["login"]
    emails = [f"{user['id']}+{login}@users.noreply.github.com"]
    emails += [subprocess.run(["git", "config", "--global", "user.email"], capture_output=True, text=True, check=False).stdout.strip()]
    repos = repositories(login)
    kinds = {}
    if os.path.exists(KINDS):
        with open(KINDS, encoding="utf-8") as handle:
            kinds = {name.lower(): kind for name, kind in json.load(handle).items()}
    os.makedirs(CACHE, exist_ok=True)
    print(f"{len(repos)} repositories to read", flush=True)

    def one(repo):
        try:
            return repo, collect(repo, [email for email in emails if email]), None
        except (RuntimeError, subprocess.TimeoutExpired) as problem:
            return repo, [], str(problem)

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(one, repos))
    failed = [(repo["full_name"], problem) for repo, _, problem in results if problem]
    if failed:  # a card with a repository missing would look right and be wrong
        sys.exit("Stopped, nothing changed. Could not read:\n" + "\n".join(f"  {name}: {problem}" for name, problem in failed))

    months, hours, files, work = (collections.Counter() for _ in range(4))
    shas, same, active, used = set(), set(), set(), set()
    unnamed = set()
    for repo, commits, _ in sorted(results, key=lambda item: item[0]["fork"]):
        name = repo["name"].lower()
        for sha, when, subject, paths in commits:
            moment = dt.datetime.fromisoformat(when)
            # a rebased or copied commit keeps its author date and subject
            if moment.year < START or sha in shas or (when, subject) in same:
                continue
            shas.add(sha)
            same.add((when, subject))
            active.add(moment.date())
            used.add(name)
            months[f"{moment:%Y-%m}"] += 1
            hours[f"{moment.weekday()}-{moment.hour}"] += 1
            work[kinds.get(name, "Other")] += 1
            if name not in kinds:
                unnamed.add(name)
            if len(paths) <= BULK:
                files.update(filter(None, map(language, paths)))
    if unnamed:
        print("Counted as Other, not in kinds.local.json: " + ", ".join(sorted(unnamed)))

    def search(query):
        return gh("search/issues", "-X", "GET", "-f", f"q={query} created:>={START}-01-01", "-f", "per_page=1", "--jq", "{total_count}")["total_count"]

    def releases(repo):
        rows = gh(f"repos/{repo['full_name']}/releases?per_page=100")
        return sum(1 for row in rows if not row["draft"] and (row["author"] or {}).get("login") == login and int(row["created_at"][:4]) >= START)

    with ThreadPoolExecutor(8) as pool:
        released = sum(pool.map(releases, repos))
    return {"until": dt.date.today().isoformat(), "commits": sum(months.values()), "pulls": search(f"author:{login} type:pr"),
            "reviews": search(f"reviewed-by:{login} -author:{login} type:pr"), "releases": released, "repositories": len(used),
            "active_days": len(active), "months": dict(sorted(months.items())), "hours": dict(sorted(hours.items())),
            "languages": dict(files.most_common()), "kinds": dict(work.most_common())}


def shares(title, note, counts, x, y, width, t):
    """Bars for shares of a whole, largest first, with Other last."""
    whole = sum(counts.values())
    rows = sorted(((name, count) for name, count in counts.items() if name != "Other" and count / whole >= 0.01), key=lambda row: -row[1])
    rest = whole - sum(count for _, count in rows)
    rows += [("Other", rest)] if rest else []
    out = [text(x, y, title, 14, t["ink"], 600), text(x + width, y, note, 12, t["muted"], anchor="end")]
    most = max(count for _, count in rows)
    for index, (name, count) in enumerate(rows):
        top = y + 18 + index * 22
        size = max(2, (width - 170) * count / most)
        out += [text(x, top + 12, name, 12, t["ink2"]), bar(x + 130, top + 1, size, 14, t["ramp"][2]),
                text(x + 138 + size, top + 12, f"{100 * count / whole:.0f}%" if count / whole >= 0.005 else "<1%", 12, t["ink"])]
    return out, y + 18 + len(rows) * 22


def draw(data, t):
    until = dt.date.fromisoformat(data["until"])
    out = [text(PAD, 50, "A closer look", 20, t["ink"], 600),
           text(PAD, 70, f"{START} to {day_name(until)}. My own work, across public and private repositories.", 13, t["ink2"]),
           text(PAD, 104, "Commits", 12, t["ink2"]), text(PAD, 150, f"{data['commits']:,}", 48, t["ink"], 600)]
    for x, name, key in [(232, "Pull requests", "pulls"), (348, "Reviews", "reviews"), (464, "Releases", "releases"),
                         (580, "Repositories", "repositories"), (696, "Active days", "active_days")]:
        out += [text(x, 104, name, 12, t["ink2"]), text(x, 136, f"{data[key]:,}", 24, t["ink"], 600)]

    months = [(year, month) for year in range(START, until.year + 1) for month in range(1, 13) if (year, month) <= (until.year, until.month)]
    count = {month: data["months"].get(f"{month[0]}-{month[1]:02}", 0) for month in months}
    top, base, tall, left = max(count.values()), 342, 120, PAD + 40
    slot = (W - PAD - left) / len(months)
    wide = min(24, max(1, slot - 2))
    out.append(text(PAD, 192, "Commits per month", 14, t["ink"], 600))
    step = nice(top)
    for line in range(int(top // step) + 1):
        y = base - tall * line * step / top
        out += [f'<path d="M{left},{y:.1f}H{W - PAD}" stroke="{t["lot"]}" stroke-width="1"/>',
                text(left - 8, y + 4, f"{int(line * step):,}", 11, t["muted"], anchor="end")]
    every = -(-(until.year - START + 1) // 12)
    for index, month in enumerate(months):
        x = left + index * slot
        if count[month]:
            out.append(column(x + (slot - wide) / 2, base, wide, max(1, tall * count[month] / top), t["ramp"][2]))
        if month[1] == 1 and (month[0] - START) % every == 0:
            end = x > W - PAD - 26
            out.append(text(W - PAD if end else x, base + 18, month[0], 11, t["muted"], anchor="end" if end else "start"))
    peak = max(months, key=count.get)
    out.append(text(min(max(left + (months.index(peak) + 0.5) * slot, left + 50), W - PAD - 50), base - tall - 8,
                    f"{top:,} in {dt.date(*peak, 1):%b %Y}", 11, t["ink2"], 600, "middle"))

    y0, x0, cell = 400, PAD + 40, (W - 2 * PAD - 40) / 24
    out += [text(PAD, y0, "When the commits land", 14, t["ink"], 600), text(W - PAD, y0, "weekday by hour, local time", 12, t["muted"], anchor="end")]
    most = max(data["hours"].values())
    for weekday in range(7):
        y = y0 + 18 + weekday * 18
        out.append(text(x0 - 8, y + 12, WEEKDAYS[weekday], 11, t["muted"], anchor="end"))
        for hour in range(24):
            value = data["hours"].get(f"{weekday}-{hour}", 0)
            shade = t["ramp"][min(4, int(5 * math.sqrt(value / most)))] if value else t["lot"]
            out.append(f'<rect x="{x0 + hour * cell:.1f}" y="{y}" width="{cell - 2:.1f}" height="16" rx="3" fill="{shade}"/>')
    under = y0 + 18 + 7 * 18
    for hour in range(0, 24, 3):
        out.append(text(x0 + hour * cell, under + 13, f"{hour % 12 or 12}{'am' if hour < 12 else 'pm'}", 11, t["muted"]))
    out.append(text(W - PAD - 120, under + 33, "fewer", 11, t["muted"], anchor="end"))
    for index, shade in enumerate(t["ramp"]):
        out.append(f'<rect x="{W - PAD - 114 + index * 16}" y="{under + 23}" width="14" height="12" rx="2" fill="{shade}"/>')
    out.append(text(W - PAD, under + 33, "more", 11, t["muted"], anchor="end"))

    one, low = shares("What the commits touched", "share of code and text files changed", data["languages"], PAD, under + 74, 376, t)
    two, lower = shares("Kind of work", "share of commits", data["kinds"], 436, under + 74, 376, t)
    H = max(low, lower) + 44
    out += one + two + [text(PAD, H - 18, "Built from my own commit history. Repository, project and people names are left out on purpose.", 11, t["muted"])]
    return "\n".join([f"<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 {W} {H}\" width=\"{W}\" height=\"{H}\" font-family='{FONT}' role=\"img\" "
                      f'aria-label="A closer look at my work from {START} to {day_name(until)}, in counts and shapes">',
                      f'<rect width="{W}" height="{H}" rx="12" fill="{t["surface"]}"/>', *out, "</svg>"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--draw-only", action="store_true", help="redraw from details.json without reading GitHub")
    args = parser.parse_args()
    path = os.path.join(ROOT, "details.json")
    if not args.draw_only:
        data = measure()
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(data, handle, indent=1)
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    for name, theme in THEMES.items():
        with open(os.path.join(ROOT, f"details-{name}.svg"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(draw(data, theme))
    print(f"{data['commits']:,} commits, {data['pulls']:,} pull requests, up to {data['until']}")


if __name__ == "__main__":
    main()
