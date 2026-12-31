"""Render a self-contained product page or a host-specific deployment in a new directory."""

import argparse
import json
import re
from pathlib import Path

from batchrift.gate import load

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "evidence/v10"
NAMES = {
    "requests": "Service requests",
    "snapshot": "Order snapshots",
    "orders": "Order events",
    "events": "Event activity",
    "commerce": "E-commerce",
    "lakehouse": "Lakehouse",
}
ICON = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 36 36"><rect width="36" height="36" rx="7" fill="#0b2229"/><path fill="#95f6cf" d="M4 6h12v6H4zm0 9h10v6H4zm0 9h8v6H4zm18-18h10v6H22zm-2 9h12v6H20zm-2 9h14v6H18z"/></svg>'


def render():
    old = (ROOT / "docs/site-0.9.0.html").read_text(encoding="utf8")
    data = json.loads(
        old.split('<script id="data" type="application/json">', 1)[1].split("</script>", 1)[0]
    )
    data["arrivals"] = []
    for k, title in NAMES.items():
        late, ordered = (load(BASE / f"{mode}/{k}.json") for mode in ("real", "ordered"))
        data["arrivals"].append(
            dict(title=title, late=late["verdict"], ordered=ordered["verdict"], model=late["model"])
        )
    for row, k in zip(data["reviews"], ["pull_request", "merge_group"], strict=True):
        d = load(BASE / f"queue/{k}.json")
        row.update(
            base=d["baseline_ms"] / 1000, head=d["elapsed_ms"] / 1000, decision=d["decision"]
        )
    for m, bench in data["majors"].items():
        for model, key in zip(
            bench["models"], ("payments", "energy", "industrial", "territories"), strict=True
        ):
            d = load(BASE / f"matrix/{key}-{m}.json")
            model[1:] = [sum(c["equal"] for c in d["comparisons"]), d["verdict"]]
    payload = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    return (
        Path(__file__).with_suffix(".html").read_text(encoding="utf8").replace("@@DATA@@", payload)
    )


def deploy(host, repository, out):
    if len(host) > 253 or not re.fullmatch(
        r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host
    ):
        raise ValueError("Use a bare lowercase DNS host.")
    if not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9][A-Za-z0-9._-]{0,99}", repository
    ):
        raise ValueError("Use owner/repository.")
    url = "https://" + host + "/"
    repo = "https://github.com/" + repository
    page = render().replace(
        "</head>",
        f'<link rel="canonical" href="{url}"><meta property="og:url" content="{url}"><link rel="icon" href="/favicon.svg"></head>',
    )
    page = page.replace(
        '<a href="#top">Back to top',
        f'<a href="{repo}">Source on GitHub</a><a href="#top">Back to top',
    )
    out.mkdir(parents=True, exist_ok=False)
    for name, body in {
        "index.html": page,
        "favicon.svg": ICON,
        "CNAME": host + "\n",
        "robots.txt": f"User-agent: *\nAllow: /\nSitemap: {url}sitemap.xml\n",
        "sitemap.xml": f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{url}</loc></url></urlset>',
        ".nojekyll": "",
    }.items():
        (out / name).write_text(body, encoding="utf8")
    card = f'''<section id="batchrift" data-group="Databases" data-keywords="BatchRift dbt incremental DuckDB PostgreSQL replay testing">
<h2><a class="item" href="#batchrift">{ICON}BatchRift</a></h2>
<article aria-label="BatchRift overview"><div class="kicker">Databases<span>Apache-2.0</span></div>
<h3>{ICON}BatchRift</h3><p>Replay incremental dbt models across batch boundaries. Compare the result with a clean build and find missing rows.</p>
<div class="actions"><a class="primary" href="{url}">Open demo</a><a href="{repo}">Source</a></div>
<div class="demo"><h4>Transfer replay<span>Example</span></h4>
<table aria-label="Balances by schedule"><thead><tr><th>Schedule</th><th>Bin A</th><th>Bin B</th></tr></thead><tbody><tr><td>Full refresh</td><td>55</td><td>145</td></tr><tr><td>Split after one</td><td class="diff">80</td><td class="diff">120</td></tr></tbody></table></div></article></section>'''
    with (out.parent / (out.name + "-directory.html")).open("x", encoding="utf8") as stream:
        stream.write(card + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--host")
    p.add_argument("--repository")
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    if args.host is None and args.repository is None and args.out is None:
        (ROOT / "site/index.html").write_text(render(), encoding="utf8")
    elif all((args.host, args.repository, args.out)):
        deploy(args.host, args.repository, args.out)
    else:
        p.error("Provide host, repository and out together.")
