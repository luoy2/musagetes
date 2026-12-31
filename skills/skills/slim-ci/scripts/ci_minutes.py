#!/usr/bin/env python3
"""Where do a repository's GitHub Actions minutes go? Reads recent workflow runs and their jobs with `gh`.

    python3 ci_minutes.py --repo OWNER/REPO [--runs 100] [--branch main] [--event pull_request] [--json]

Needs the GitHub CLI, signed in with read access to the repository's Actions. Standard library only.
Run minutes are each job's start to finish; queue is the job's creation to its start. "Billed" rounds each
job up to the whole minute, the way GitHub-hosted runners are billed; it is an estimate, not your invoice.
"""

import argparse
import json
import math
import statistics
import subprocess
import sys
from collections import defaultdict
from datetime import datetime


def gh(path: str):
    out = subprocess.run(["gh", "api", "-H", "Accept: application/vnd.github+json", path],
                         check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def when(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")) if text else None


def recent_runs(repo: str, count: int, branch, event) -> list:
    runs, page = [], 1
    while len(runs) < count:
        query = f"repos/{repo}/actions/runs?status=completed&per_page=100&page={page}"
        if branch:
            query += f"&branch={branch}"
        if event:
            query += f"&event={event}"
        batch = gh(query).get("workflow_runs", [])
        if not batch:
            break
        runs.extend(batch)
        page += 1
    return runs[:count]


def jobs_of(repo: str, run_id: int) -> list:
    jobs, page = [], 1
    while True:
        batch = gh(f"repos/{repo}/actions/runs/{run_id}/jobs?filter=all&per_page=100&page={page}").get("jobs", [])
        jobs.extend(batch)
        if len(batch) < 100:
            return jobs
        page += 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Summarize GitHub Actions minutes by workflow, event and job.")
    parser.add_argument("--repo", required=True, help="OWNER/REPO")
    parser.add_argument("--runs", type=int, default=100, help="how many recent completed runs to read (default 100)")
    parser.add_argument("--branch")
    parser.add_argument("--event", help="push, pull_request, schedule, ...")
    parser.add_argument("--json", action="store_true", help="print the rows as JSON instead of a table")
    args = parser.parse_args()

    try:
        runs = recent_runs(args.repo, args.runs, args.branch, args.event)
    except subprocess.CalledProcessError as error:
        print(f"gh api failed: {error.stderr.strip()}", file=sys.stderr)
        return 1
    if not runs:
        print("no completed runs found", file=sys.stderr)
        return 1

    rows = defaultdict(lambda: {"jobs": 0, "minutes": [], "queue_s": [], "billed": 0, "cancelled": 0})
    for run in runs:
        for job in jobs_of(args.repo, run["id"]):
            created, started, completed = when(job.get("created_at")), when(job.get("started_at")), when(job.get("completed_at"))
            if not started or not completed or completed < started:
                continue
            row = rows[(run["name"], run["event"], job["name"])]
            minutes = (completed - started).total_seconds() / 60
            row["jobs"] += 1
            row["minutes"].append(minutes)
            row["billed"] += math.ceil(minutes) if minutes > 0 else 0
            if created and started >= created:
                row["queue_s"].append((started - created).total_seconds())
            if job.get("conclusion") == "cancelled":
                row["cancelled"] += 1

    table = []
    for (workflow, event, job), row in rows.items():
        table.append({
            "workflow": workflow, "event": event, "job": job, "jobs": row["jobs"],
            "total_min": round(sum(row["minutes"]), 1),
            "median_min": round(statistics.median(row["minutes"]), 1),
            "billed_min": row["billed"],
            "median_queue_s": round(statistics.median(row["queue_s"])) if row["queue_s"] else None,
            "cancelled": row["cancelled"],
        })
    table.sort(key=lambda item: item["total_min"], reverse=True)

    if args.json:
        print(json.dumps(table, indent=2))
        return 0
    first = min(run["created_at"] for run in runs)
    last = max(run["created_at"] for run in runs)
    total = sum(item["total_min"] for item in table) or 1
    print(f"{len(runs)} runs from {first} to {last}; {round(total)} run minutes, "
          f"{sum(item['billed_min'] for item in table)} billed (rounded per job)\n")
    print(f"{'share':>6} {'total':>8} {'median':>7} {'queue':>6} {'jobs':>5} {'cxl':>4}  workflow / event / job")
    for item in table[:30]:
        queue = "-" if item["median_queue_s"] is None else f"{item['median_queue_s']}s"
        print(f"{item['total_min'] / total:6.1%} {item['total_min']:8.1f} {item['median_min']:7.1f} {queue:>6} "
              f"{item['jobs']:5d} {item['cancelled']:4d}  {item['workflow']} / {item['event']} / {item['job']}")
    if len(table) > 30:
        print(f"... {len(table) - 30} more rows; use --json for all")
    return 0


if __name__ == "__main__":
    sys.exit(main())
