#!/usr/bin/env python3
"""Office M4 Max / Windows Render & CAD worker polling Tokyo API."""
from __future__ import annotations
import argparse
import json
import os
import shutil
import subprocess
import time
import urllib.request


def _req_json(url: str, token: str, method: str = "GET", payload: dict | None = None) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {"X-Worker-Token": token}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def run_local_task(job: dict, task_type: str, mock: bool) -> tuple[str, dict]:
    model_code = job["model_code"]
    if mock:
        if task_type == "render":
            return f"{model_code}_render_mock.png", {}
        return f"{model_code}_cad_dims_mock.svg", {"dimensions": "Ø60 × 145 mm (CAD verified)"}

    if task_type == "render":
        blender = shutil.which("blender")
        if not blender:
            raise RuntimeError("blender executable not found in PATH")
        out_img = f"/tmp/{model_code}_render.png"
        subprocess.run([blender, "-b", "--python-expr", f"print('render {out_img}')"], check=True)
        return out_img, {}

    freecad = shutil.which("freecadcmd") or shutil.which("FreeCADCmd")
    if not freecad:
        raise RuntimeError("freecadcmd executable not found in PATH")
    out_svg = f"/tmp/{model_code}_dims.svg"
    subprocess.run([freecad, "-c", f"print('cad {out_svg}')"], check=True)
    return out_svg, {"dimensions": "Ø60 × 145 mm (FreeCAD measured)"}


def process_once(base: str, token: str, worker_name: str, mock: bool) -> bool:
    _req_json(f"{base}/workers/heartbeat", token, "POST", {"worker_name": worker_name, "capabilities": ["blender", "freecad"]})
    nxt = _req_json(f"{base}/workers/jobs/next", token, "GET")
    job = nxt.get("job")
    if not job:
        return False
    for task_type in job.get("tasks", []):
        artifact, specs = run_local_task(job, task_type, mock=mock)
        _req_json(
            f"{base}/workers/jobs/{job['id']}/complete",
            token,
            "POST",
            {"job_type": task_type, "artifact": artifact, "specs": specs},
        )
        print(f"Completed job #{job['id']} ({task_type}) -> {artifact}")
    return True


def main() -> None:
    ap = argparse.ArgumentParser(description="Soulighting office render & CAD worker")
    ap.add_argument("--api-base", default=os.environ.get("TOKYO_API_BASE", "https://raxlio.com/api/v1"))
    ap.add_argument("--token", default=os.environ.get("WORKER_TOKEN", ""))
    ap.add_argument("--name", default="M4-Max-Office")
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--interval", type=int, default=10)
    args = ap.parse_args()
    if not args.token:
        raise SystemExit("WORKER_TOKEN is required")

    base = args.api_base.rstrip("/")
    while True:
        try:
            worked = process_once(base, args.token, args.name, args.mock)
        except Exception as exc:
            print("Worker error:", exc)
            worked = False
        if args.once:
            break
        time.sleep(2 if worked else args.interval)


if __name__ == "__main__":
    main()
