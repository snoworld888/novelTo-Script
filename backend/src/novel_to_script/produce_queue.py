"""出图任务队列：串行消费 DramaClaw 生成，避免并发撞锁。
两种入口：单张入队 enqueue() / 整批入队 enqueue_batch()。
DramaClaw 图像后端(newapi/LingShan)由 DramaClaw 自己处理，本队列只负责"一次只发一个、轮询到完成再下一个"。
"""
import asyncio
import json
import os
import time
import urllib.parse
import urllib.request
import uuid

DRAMA_API = os.getenv("DRAMA_API", "http://127.0.0.1:8780/api/v1")
DRAMA_BASE = os.getenv("DRAMA_BASE", "http://127.0.0.1:8780")
JOB_TIMEOUT = float(os.getenv("DRAMA_JOB_TIMEOUT", "300"))

_queue: "asyncio.Queue" = asyncio.Queue()
jobs: dict[str, dict] = {}
_worker_task = None


def _api(method, path, body=None, timeout=30):
    url = DRAMA_API + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url, data=data, method=method,
        headers={"Content-Type": "application/json"} if data else {},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8", "replace")
        try:
            return json.loads(raw)
        except ValueError:
            return {"raw": raw[:200]}


def _wait_portrait(pid, name, timeout):
    q = urllib.parse.quote(name)
    t0 = time.time()
    while time.time() - t0 < timeout:
        d = _api("GET", f"/projects/{pid}/characters?summary=false", timeout=30)
        for c in d.get("data") or []:
            if c.get("name") == name:
                u = (c.get("portrait_url") or "").strip()
                if u:
                    return DRAMA_BASE + u
        time.sleep(3)
    return None


def _run_job_sync(job):
    pid, kind, target = job["project"], job["kind"], job["target"]
    job["status"] = "running"
    q = urllib.parse.quote(target)
    if kind == "portrait":
        _api("POST", f"/projects/{pid}/characters/{q}/portrait-async", {}, timeout=30)
        url = _wait_portrait(pid, target, JOB_TIMEOUT)
        if url:
            job["result_url"] = url
            job["status"] = "done"
        else:
            job["status"] = "failed"
            job["error"] = "肖像超时未完成"
    elif kind == "identity_portrait":
        iid = urllib.parse.quote(job.get("identity_id") or f"{target}_默认造型")
        qn = urllib.parse.quote(target)
        _api("POST", f"/projects/{pid}/characters/{qn}/identities/{iid}/portrait/generate-async", {}, timeout=30)
        # 轮询 identity 的 portrait_image_url
        t0 = time.time()
        url = None
        while time.time() - t0 < JOB_TIMEOUT:
            d = _api("GET", f"/projects/{pid}/characters/{qn}/identities", timeout=30)
            for it in d.get("data") or []:
                u = (it.get("portrait_image_url") or "").strip()
                if u:
                    url = DRAMA_BASE + u
                    break
            if url:
                break
            time.sleep(3)
        if url:
            job["result_url"] = url
            job["status"] = "done"
        else:
            job["status"] = "failed"
            job["error"] = "造型图超时"
    else:
        job["status"] = "failed"
        job["error"] = f"暂不支持的 kind: {kind}"
    job["ts"] = time.time()


async def _worker():
    loop = asyncio.get_event_loop()
    while True:
        job = await _queue.get()
        try:
            await loop.run_in_executor(None, _run_job_sync, job)
        except Exception as e:
            job["status"] = "failed"
            job["error"] = f"{type(e).__name__}: {str(e)[:160]}"
        finally:
            _queue.task_done()


def start_worker():
    global _worker_task
    if _worker_task is None or _worker_task.done():
        _worker_task = asyncio.ensure_future(_worker())


def enqueue(project, kind, target, extra=None):
    jid = uuid.uuid4().hex[:8]
    job = {"id": jid, "project": project, "kind": kind, "target": target,
           "status": "queued", "result_url": None, "error": None, "pos": _queue.qsize()}
    if extra:
        job.update(extra)
    jobs[jid] = job
    _queue.put_nowait(job)
    return jid


def enqueue_batch(project, chars, with_identity=False):
    ids = []
    for c in chars:
        ids.append(enqueue(project, "portrait", c))
        if with_identity:
            ids.append(enqueue(project, "identity_portrait", c))
    return ids


def status():
    return sorted(jobs.values(), key=lambda j: j.get("ts", 0), reverse=True)
