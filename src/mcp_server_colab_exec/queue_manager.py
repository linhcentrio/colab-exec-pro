"""Background queue for Colab execution jobs."""

from __future__ import annotations

import json
import queue
import threading
import time
import uuid
from typing import Any, Dict, Optional


class ColabJobQueue:
    def __init__(self, run_func):
        self._run_func = run_func
        self._q: queue.Queue[str] = queue.Queue()
        self._jobs: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.RLock()
        self._worker = threading.Thread(target=self._loop, daemon=True)
        self._worker.start()

    def submit(self, code: str, accelerator: str = "L4", timeout: int = 300, ttl_seconds: int = 3600) -> Dict[str, Any]:
        job_id = str(uuid.uuid4())
        now = time.time()
        with self._lock:
            self._jobs[job_id] = {
                "job_id": job_id,
                "status": "queued",
                "created_at": now,
                "started_at": None,
                "ended_at": None,
                "accelerator": accelerator,
                "timeout": timeout,
                "ttl_seconds": ttl_seconds,
                "result": None,
                "error": None,
                "code_preview": (code or "")[:200],
                "_payload": {
                    "code": code,
                    "accelerator": accelerator,
                    "timeout": timeout,
                    "ttl_seconds": ttl_seconds,
                },
            }
        self._q.put(job_id)
        return {"ok": True, "job_id": job_id, "status": "queued"}

    def get(self, job_id: str) -> Dict[str, Any]:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return {"ok": False, "error": f"job not found: {job_id}"}
            out = dict(job)
            out.pop("_payload", None)
            return out

    def list(self, limit: int = 20) -> Dict[str, Any]:
        with self._lock:
            jobs = sorted(self._jobs.values(), key=lambda j: j["created_at"], reverse=True)[: max(1, limit)]
            cleaned = []
            for j in jobs:
                x = dict(j)
                x.pop("_payload", None)
                cleaned.append(x)
            return {"ok": True, "jobs": cleaned}

    def _loop(self):
        while True:
            job_id = self._q.get()
            with self._lock:
                job = self._jobs.get(job_id)
                if not job:
                    continue
                payload = dict(job.get("_payload", {}))
                job["status"] = "running"
                job["started_at"] = time.time()

            try:
                stdout, stderr, rc = self._run_func(**payload)
                with self._lock:
                    job = self._jobs[job_id]
                    job["status"] = "done" if rc == 0 else "failed"
                    job["result"] = {
                        "stdout": (stdout or "")[:50000],
                        "stderr": (stderr or "")[:15000],
                        "exit_code": rc,
                    }
                    job["ended_at"] = time.time()
            except Exception as e:  # noqa: BLE001
                with self._lock:
                    job = self._jobs[job_id]
                    job["status"] = "error"
                    job["error"] = str(e)
                    job["ended_at"] = time.time()

    def dump_json(self, job_id: str) -> str:
        return json.dumps(self.get(job_id), indent=2)
