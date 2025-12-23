#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse
import json
import os
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

DEFAULT_EXERCISE_DIR = "./exercise"
DEFAULT_DATA_DIR = "./data"
DEFAULT_TZ = "Europe/Stockholm"


def _read_json(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _write_json(path: str, obj: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _parse_date(s: str) -> date:
    # accept YYYY-MM-DD or YYYY.MM.DD
    s = s.strip().replace(".", "-").replace("/", "-")
    return date.fromisoformat(s)


def _iso_now_with_offset_hint() -> str:
    # we avoid tz libs; store local wall time with a best-effort offset hint.
    # user is in Europe/Stockholm; if you want perfect offset, add zoneinfo.
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _list_json_files(dir_path: str) -> List[str]:
    if not os.path.isdir(dir_path):
        return []
    out = []
    for name in os.listdir(dir_path):
        if name.lower().endswith(".json"):
            out.append(os.path.join(dir_path, name))
    return out


def _pick_latest_plan(exercise_dir: str) -> str:
    files = _list_json_files(exercise_dir)
    if not files:
        raise FileNotFoundError(f"No plan json found under {exercise_dir}")

    # prefer parsing start_date; fallback to mtime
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


def _find_task_for_day(plan: Dict[str, Any], day: date) -> Optional[Dict[str, Any]]:
    for d in plan.get("days", []):
        try:
            dd = _parse_date(d["date"])
        except Exception:
            continue
        if dd == day:
            return d.get("task")
    return None


def _describe_task(task: Dict[str, Any]) -> str:
    t = task.get("type")
    if t == "new":
        p = task.get("problem", {})
        return f'NEW #{p.get("id")} {p.get("title")} ({p.get("difficulty")})'
    if t == "review":
        targets = task.get("targets", [])
        ids = []
        for x in targets:
            if isinstance(x, dict) and "id" in x:
                ids.append(str(x["id"]))
            else:
                ids.append(str(x))
        return "REVIEW " + ",".join(ids)
    return f"UNKNOWN_TASK {t}"


def _task_id_string(task: Dict[str, Any]) -> str:
    t = task.get("type")
    if t == "new":
        return str(task.get("problem", {}).get("id"))
    if t == "review":
        targets = task.get("targets", [])
        ids = []
        for x in targets:
            if isinstance(x, dict) and "id" in x:
                ids.append(str(x["id"]))
            else:
                ids.append(str(x))
        return "review:" + ",".join(ids)
    return "unknown"


def main() -> None:
    ap = argparse.ArgumentParser(description="Daily LeetCode exercise logger")
    ap.add_argument("-l", "--plan", help="Plan json path (default: latest under ./exercise)")
    ap.add_argument("-t", "--time", type=int, help="Time spent in minutes; -1 means cannot solve")
    ap.add_argument("-n", "--note", default="", help="Optional note (short)")
    ap.add_argument("-D", "--date", dest="day", help="Override date (YYYY-MM-DD) for testing")
    ap.add_argument("--exercise-dir", default=DEFAULT_EXERCISE_DIR, help="Plan directory")
    ap.add_argument("--data-dir", default=DEFAULT_DATA_DIR, help="Data directory")
    ap.add_argument("--id-only", action="store_true", help="Print only today's problem id(s)")
    args = ap.parse_args()

    plan_path = args.plan or _pick_latest_plan(args.exercise_dir)
    plan = _read_json(plan_path)

    tz = plan.get("timezone", DEFAULT_TZ)
    day = _parse_date(args.day) if args.day else date.today()

    task = _find_task_for_day(plan, day)
    if task is None:
        msg = f"[ERROR] No task found for {day.isoformat()} in plan: {os.path.basename(plan_path)}"
        print(msg)
        return

    if args.time is None:
        # show only
        if args.id_only:
            print(_task_id_string(task))
        else:
            print(f"Date: {day.isoformat()}  Plan: {os.path.basename(plan_path)}")
            print(_describe_task(task))
        return

    # log
    time_min = int(args.time)
    solved = (time_min >= 0)

    record = {
        "schema_version": 1,
        "timezone": tz,
        "date": day.isoformat(),
        "plan_file": os.path.basename(plan_path),
        "task": task,
        "time_min": time_min,
        "solved": bool(solved),
        "note": args.note.strip(),
        "created_at": _iso_now_with_offset_hint(),
    }

    out_path = os.path.join(args.data_dir, f"{day.isoformat()}.json")
    _write_json(out_path, record)

    if args.id_only:
        print(_task_id_string(task))
    else:
        print(f"[OK] wrote {out_path}")
        print(_describe_task(task))
        print(f"time_min={time_min} solved={solved}")


if __name__ == "__main__":
    main()
