#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse
import json
import os
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_EXERCISE_DIR = "./exercise"
DEFAULT_DATA_DIR = "./data"


def _read_json(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _parse_date(s: str) -> date:
    s = s.strip().replace(".", "-").replace("/", "-")
    return date.fromisoformat(s)


def _list_json_files(dir_path: str) -> List[str]:
    if not os.path.isdir(dir_path):
        return []
    return [os.path.join(dir_path, x) for x in os.listdir(dir_path) if x.lower().endswith(".json")]


def _pick_latest_plan(exercise_dir: str) -> str:
    files = _list_json_files(exercise_dir)
    if not files:
        raise FileNotFoundError(f"No plan json found under {exercise_dir}")

    best: Optional[Tuple[date, float, str]] = None
    for p in files:
        try:
            obj = _read_json(p)
            sd = _parse_date(obj.get("start_date", "1900-01-01"))
            mtime = os.path.getmtime(p)
            key = (sd, mtime, p)
        except Exception:
            key = (date(1900, 1, 1), os.path.getmtime(p), p)

        if best is None or key > best:
            best = key
    assert best is not None
    return best[2]


def _task_key(task: Dict[str, Any]) -> str:
    t = task.get("type")
    if t == "new":
        p = task.get("problem", {})
        return f'LC#{p.get("id")}:{p.get("title")}'
    if t == "review":
        targets = task.get("targets", [])
        ids = []
        for x in targets:
            if isinstance(x, dict) and "id" in x:
                ids.append(str(x["id"]))
            else:
                ids.append(str(x))
        return "REVIEW:" + ",".join(ids)
    return "UNKNOWN"


def _plan_days(plan: Dict[str, Any]) -> List[Tuple[date, Dict[str, Any]]]:
    out = []
    for d in plan.get("days", []):
        try:
            dd = _parse_date(d["date"])
            task = d.get("task", {})
            out.append((dd, task))
        except Exception:
            continue
    out.sort(key=lambda x: x[0])
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="Analyze exercise logs for a plan (bi-weekly)")
    ap.add_argument("-l", "--plan", help="Plan json path (default: latest under ./exercise)")
    ap.add_argument("--exercise-dir", default=DEFAULT_EXERCISE_DIR)
    ap.add_argument("--data-dir", default=DEFAULT_DATA_DIR)
    ap.add_argument("--start", help="Override start date (YYYY-MM-DD) for analysis window")
    ap.add_argument("--end", help="Override end date (YYYY-MM-DD) for analysis window (inclusive)")
    args = ap.parse_args()

    plan_path = args.plan or _pick_latest_plan(args.exercise_dir)
    plan = _read_json(plan_path)
    days = _plan_days(plan)
    if not days:
        print("[ERROR] plan has no valid days")
        return

    start = _parse_date(args.start) if args.start else days[0][0]
    end = _parse_date(args.end) if args.end else days[-1][0]

    # map date -> task
    plan_map: Dict[str, Dict[str, Any]] = {}
    for dd, task in days:
        if start <= dd <= end:
            plan_map[dd.isoformat()] = task

    # read records
    records: Dict[str, Dict[str, Any]] = {}
    if os.path.isdir(args.data_dir):
        for p in _list_json_files(args.data_dir):
            name = os.path.basename(p)
            if not name[:10].count("-") == 2:
                continue
            dstr = name[:10]
            if dstr in plan_map:
                try:
                    records[dstr] = _read_json(p)
                except Exception:
                    pass

    total = len(plan_map)
    done = 0
    missing_days: List[str] = []
    unsolved_days: List[str] = []
    times: List[int] = []

    # per-problem aggregation for NEW tasks
    per_problem: Dict[str, Dict[str, Any]] = {}

    for dstr, task in sorted(plan_map.items()):
        rec = records.get(dstr)
        if rec is None:
            missing_days.append(dstr)
            continue

        done += 1
        tmin = int(rec.get("time_min", 0))
        solved = bool(rec.get("solved", False))
        if tmin >= 0:
            times.append(tmin)
        else:
            unsolved_days.append(dstr)

        # aggregate if new
        if task.get("type") == "new":
            p = task.get("problem", {})
            pid = p.get("id")
            title = p.get("title")
            key = f"LC#{pid}:{title}"
            slot = per_problem.setdefault(key, {
                "id": pid,
                "title": title,
                "difficulty": p.get("difficulty"),
                "tags": p.get("tags", []),
                "attempts": 0,
                "solved": 0,
                "fail": 0,
                "time_min_list": [],
                "dates": [],
            })
            slot["attempts"] += 1
            slot["dates"].append(dstr)
            if solved and tmin >= 0:
                slot["solved"] += 1
                slot["time_min_list"].append(tmin)
            else:
                slot["fail"] += 1

    completion_rate = (done / total * 100.0) if total else 0.0
    avg_time = (sum(times) / len(times)) if times else 0.0

    print(f"Plan: {os.path.basename(plan_path)}")
    print(f"Window: {start.isoformat()} ~ {end.isoformat()} (inclusive)")
    print(f"Days in plan window: {total}")
    print(f"Logged days: {done}  Completion: {completion_rate:.1f}%")
    if times:
        print(f"Avg time (excluding -1): {avg_time:.1f} min  (n={len(times)})")
    else:
        print("Avg time: N/A")

    if missing_days:
        print("\nMissing days (no record):")
        print("  " + ", ".join(missing_days))

    if unsolved_days:
        print("\nUnsolved days (time_min = -1):")
        print("  " + ", ".join(unsolved_days))

    # suggest review list
    # heuristic: include NEW tasks that failed or took too long (>=45)
    review_candidates: List[str] = []
    for k, v in per_problem.items():
        if v["fail"] > 0:
            review_candidates.append(f"{k} (FAILED)")
            continue
        if v["time_min_list"] and max(v["time_min_list"]) >= 45:
            review_candidates.append(f"{k} (SLOW max={max(v['time_min_list'])}m)")

    if review_candidates:
        print("\nSuggested review candidates (failed / slow>=45m):")
        for x in review_candidates:
            print("  - " + x)

    # print per-problem summary sorted by id
    if per_problem:
        print("\nPer-problem summary (NEW tasks):")
        rows = sorted(per_problem.values(), key=lambda x: (x["id"] if x["id"] is not None else 10**9))
        for r in rows:
            tlist = r["time_min_list"]
            tinfo = f"avg={sum(tlist)/len(tlist):.1f}m max={max(tlist)}m" if tlist else "N/A"
            print(f'  - LC#{r["id"]} {r["title"]}: solved={r["solved"]}/{r["attempts"]}, fail={r["fail"]}, time({tinfo})')


if __name__ == "__main__":
    main()
