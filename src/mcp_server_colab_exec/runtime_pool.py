"""Persistent Colab runtime manager (warm session + smart retry + TTL cleanup)."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Optional

from .colab_runtime import (
    allocate_runtime,
    create_session,
    execute_code,
    get_credentials,
    start_keepalive,
    unassign_runtime,
)


@dataclass
class ActiveRuntime:
    accelerator: str
    endpoint: str
    proxy_url: str
    proxy_token: str
    kernel_id: str
    stop_event: threading.Event
    created_at: float
    expires_at: float
    last_used_at: float
    runs: int = 0


class PersistentRuntimeManager:
    """Keeps a warm Colab runtime/kernel for re-use across requests."""

    def __init__(self):
        self._lock = threading.RLock()
        self._exec_lock = threading.Lock()
        self._active: Optional[ActiveRuntime] = None
        self._cleanup_stop = threading.Event()
        self._cleanup_thread = threading.Thread(target=self._cleanup_loop, daemon=True)
        self._cleanup_thread.start()

    def _token(self) -> str:
        return get_credentials().token

    def _cleanup_loop(self):
        while not self._cleanup_stop.is_set():
            try:
                st = self.status()
                if st.get("active") and st.get("expired"):
                    self.release()
            except Exception:
                pass
            self._cleanup_stop.wait(20)

    def warm(
        self,
        accelerator: str = "L4",
        ttl_seconds: int = 3600,
        max_retries: int = 8,
    ) -> dict:
        now = time.time()
        with self._lock:
            if (
                self._active
                and self._active.accelerator.upper() == accelerator.upper()
                and now < self._active.expires_at
            ):
                self._active.last_used_at = now
                return {
                    "ok": True,
                    "reused": True,
                    "accelerator": self._active.accelerator,
                    "endpoint": self._active.endpoint,
                    "kernel_id": self._active.kernel_id,
                    "expires_in_sec": int(self._active.expires_at - now),
                }

            # recycle mismatched/expired runtime
            if self._active:
                self._release_locked()

            token = self._token()
            assignment = allocate_runtime(
                token,
                accelerator=accelerator,
                max_retries=max_retries,
                smart_retry=True,
            )
            stop_event = start_keepalive(token, assignment["endpoint"])
            kernel_id = create_session(assignment["proxy_url"], assignment["proxy_token"])

            self._active = ActiveRuntime(
                accelerator=accelerator.upper(),
                endpoint=assignment["endpoint"],
                proxy_url=assignment["proxy_url"],
                proxy_token=assignment["proxy_token"],
                kernel_id=kernel_id,
                stop_event=stop_event,
                created_at=now,
                expires_at=now + max(120, ttl_seconds),
                last_used_at=now,
                runs=0,
            )

            return {
                "ok": True,
                "reused": False,
                "accelerator": self._active.accelerator,
                "endpoint": self._active.endpoint,
                "kernel_id": self._active.kernel_id,
                "expires_in_sec": int(self._active.expires_at - now),
            }

    def _release_locked(self):
        if not self._active:
            return
        runtime = self._active
        self._active = None
        try:
            runtime.stop_event.set()
        except Exception:
            pass
        try:
            unassign_runtime(self._token(), runtime.endpoint)
        except Exception:
            pass

    def release(self) -> dict:
        with self._lock:
            if not self._active:
                return {"ok": True, "released": False, "message": "no active runtime"}
            endpoint = self._active.endpoint
            self._release_locked()
            return {"ok": True, "released": True, "endpoint": endpoint}

    def status(self) -> dict:
        with self._lock:
            if not self._active:
                return {"active": False}
            now = time.time()
            return {
                "active": True,
                "accelerator": self._active.accelerator,
                "endpoint": self._active.endpoint,
                "kernel_id": self._active.kernel_id,
                "created_at": self._active.created_at,
                "last_used_at": self._active.last_used_at,
                "runs": self._active.runs,
                "expires_at": self._active.expires_at,
                "expires_in_sec": int(self._active.expires_at - now),
                "expired": now >= self._active.expires_at,
            }

    def execute(
        self,
        code: str,
        accelerator: str = "L4",
        timeout: int = 300,
        ttl_seconds: int = 3600,
        max_exec_retries: int = 2,
    ):
        """Execute code on warm runtime. Recycles runtime on kernel/runtime errors."""
        last_error = None
        for attempt in range(1, max_exec_retries + 1):
            self.warm(accelerator=accelerator, ttl_seconds=ttl_seconds)
            with self._exec_lock:
                with self._lock:
                    runtime = self._active
                    if not runtime:
                        raise RuntimeError("No active runtime after warm()")
                    runtime.last_used_at = time.time()
                try:
                    stdout, stderr, exit_code = execute_code(
                        runtime.proxy_url,
                        runtime.proxy_token,
                        runtime.kernel_id,
                        code,
                        timeout=timeout,
                        access_token=self._token(),
                        endpoint=runtime.endpoint,
                    )
                    with self._lock:
                        if self._active:
                            self._active.runs += 1
                            self._active.last_used_at = time.time()
                    return stdout, stderr, exit_code
                except Exception as e:  # noqa: BLE001
                    last_error = e

            # Recycle before retry
            self.release()
            if attempt < max_exec_retries:
                time.sleep(min(3 * attempt, 8))

        raise RuntimeError(f"Persistent execute failed after retries: {last_error}")


RUNTIME_MANAGER = PersistentRuntimeManager()
