"""出图任务队列：串行/可配并发消费 DramaClaw 生成，失败自动重试。
入口：单张 enqueue() / 整批 enqueue_batch() / 建集 prepare_episode()。
支持 kind:
  portrait            角色主肖像 (character portrait-async)
  identity_image      角色造型图 (identity generate-async, 需先建集才真正执行)
  identity_portrait   角色造型定妆 (identity portrait/generate-async)
  prepare             小说入库→建集 (ingest/upload+start→plan)，产出 episode_num
  sketch              场景草图 (episodes/{n}/sketches/generate, 需已有 episode)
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
CONCURRENCY = max(1, int(os.getenv("DRAMA_CONCURRENCY", "1")))
MAX_RETRY = max(0, int(os.getenv("DRAMA_MAX_RETRY", "1")))
PREPARE_TIMEOUT = float(os.getenv("DRAMA_PREPARE_TIMEOUT", "1800"))

_queue: "asyncio.Queue" = asyncio.Queue()
jobs: dict[str, dict] = {}
_episode: dict[str, int] = {}        # project -> episode_num (本进程内缓存)
_worker_tasks: list = []


# ---------- HTTP 基础 ----------
def _api(method, path, body=None, timeout=60):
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


def _upload(path, filename, content: bytes, field="file", extra=None, timeout=120):
    """multipart/form-data 上传。"""
    boundary = "----nvs" + uuid.uuid4().hex
    parts = []
    fields = dict(extra or {})
    for k, v in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(
        (f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'
         f'Content-Type: text/markdown\r\n\r\n').encode()
    )
    parts.append(content + b"\r\n")
    parts.append(f'--{boundary}--\r\n'.encode())
    payload = b"".join(parts)
    req = urllib.request.Request(
        DRAMA_API + path, data=payload, method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8", "replace")
        try:
            return json.loads(raw)
        except ValueError:
            return {"raw": raw[:200]}


def _get_char(pid, name):
    d = _api("GET", f"/projects/{pid}/characters?summary=false", timeout=30)
    for c in d.get("data") or []:
        if c.get("name") == name:
            return c
    return None


def _wait_field(pid, name, field, getter, pred_done, timeout):
    """轮询直到 getter 返回的目标字段满足 pred_done，返回该值或 None。"""
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            v = getter(pid, name)
        except Exception:
            v = None
        if v and field and v.get(field):
            val = v[field]
            if not pred_done or pred_done(val):
                return val
        elif pred_done is not None:
            r = getter(pid, name)
            if r is not None and pred_done(r):
                return r
        time.sleep(3)
    return None


# ---------- 各 kind 执行 ----------
def _job_portrait(job):
    pid, target = job["project"], job["target"]
    q = urllib.parse.quote(target)
    _api("POST", f"/projects/{pid}/characters/{q}/portrait-async", {}, timeout=30)
    t0 = time.time()
    while time.time() - t0 < JOB_TIMEOUT:
        c = _get_char(pid, target)
        u = (c or {}).get("portrait_url") or ""
        if u.strip():
            job["result_url"] = DRAMA_BASE + u
            job["status"] = "done"
            return
        time.sleep(3)
    job["status"] = "failed"; job["error"] = "肖像超时未完成"


def _identity_dict(pid, target, iid):
    d = _api("GET", f"/projects/{pid}/characters/{urllib.parse.quote(target)}/identities", timeout=30)
    for it in d.get("data") or []:
        if it.get("identity_id") == iid or it.get("identity_name") == iid:
            return it
    return (d.get("data") or [{}])[0] if d.get("data") else None


def _job_identity(job, which):
    pid, target = job["project"], job["target"]
    if pid not in _episode:
        job["status"] = "failed"
        job["error"] = "需先建集(prepare)：identity 生图在无 episode 上下文时不执行"
        return
    q = urllib.parse.quote(target)
    iid = urllib.parse.quote(job.get("identity_id") or f"{target}_默认造型")
    field = "image_url" if which == "image" else "portrait_image_url"
    ep = "generate-async" if which == "image" else "portrait/generate-async"
    _api("POST", f"/projects/{pid}/characters/{q}/identities/{iid}/{ep}", {}, timeout=30)
    t0 = time.time()
    while time.time() - t0 < JOB_TIMEOUT:
        it = _identity_dict(pid, target, job.get("identity_id") or f"{target}_默认造型")
        u = (it or {}).get(field) or ""
        if u.strip():
            job["result_url"] = DRAMA_BASE + u
            job["status"] = "done"
            return
        # attempts 仍为 0 说明被 DramaClaw 端拦截
        time.sleep(3)
    job["status"] = "failed"; job["error"] = "造型图超时/未执行(DramaClaw端)"


def _job_prepare(job):
    pid = job["project"]
    novel = (job.get("novel_text") or "").strip()
    if not novel:
        job["status"] = "failed"; job["error"] = "缺少小说正文(novel_text)"; return
    fname = job.get("filename") or "novel.md"
    _upload(f"/projects/{pid}/ingest/upload", fname, novel.encode("utf-8"),
            extra={"spine_template": "drama"})
    _api("POST", f"/projects/{pid}/ingest/start", {"filename": fname, "rebuild": True, "spine_template": "drama"}, timeout=60)
    # 等知识图谱抽取完成
    t0 = time.time()
    graph_ok = False
    while time.time() - t0 < PREPARE_TIMEOUT:
        g = _api("GET", f"/projects/{pid}/ingest/graph", timeout=30)
        if (g.get("data") or {}).get("total_nodes", 0) > 0:
            graph_ok = True; break
        time.sleep(6)
    if not graph_ok:
        job["status"] = "failed"; job["error"] = "入库抽取超时(图谱为空)"; return
    # 建集
    _api("POST", f"/projects/{pid}/episodes/plan",
         {"target_episodes": int(job.get("target_episodes") or 1), "planning_mode": "chapters"}, timeout=120)
    t1 = time.time()
    while time.time() - t1 < PREPARE_TIMEOUT:
        ep = _api("GET", f"/projects/{pid}/episodes", timeout=30)
        lst = ep.get("data") or []
        if lst:
            num = lst[0].get("episode_num") or lst[0].get("num") or 1
            _episode[pid] = int(num)
            job["result_url"] = None
            job["episode_num"] = int(num)
            job["status"] = "done"
            return
        time.sleep(6)
    job["status"] = "failed"; job["error"] = "建集后 episodes 列表仍为空"


def _job_sketch(job):
    pid = job["project"]
    n = job.get("episode_num") or _episode.get(pid)
    if not n:
        job["status"] = "failed"; job["error"] = "无 episode，请先建集"; return
    _api("POST", f"/projects/{pid}/episodes/{n}/sketches/generate",
         {"model": job.get("model") or "nanobanana", "grid_index": 0,
          "sketch_scene_grouping": True, "aspect_ratio": job.get("aspect_ratio") or "2:3"},
         timeout=60)
    # 轮询：beats 中出现 sketch 即认为成功
    t0 = time.time()
    while time.time() - t0 < PREPARE_TIMEOUT:
        try:
            b = _api("GET", f"/projects/{pid}/episodes/{n}/beats", timeout=30)
            for beat in (b.get("data") or []):
                for k in ("sketch_url", "sketch_image_url", "image_url"):
                    if (beat.get(k) or "").strip():
                        job["result_url"] = DRAMA_BASE + beat[k]
                        job["episode_num"] = n
                        job["status"] = "done"
                        return
        except Exception:
            pass
        time.sleep(6)
    job["status"] = "failed"; job["error"] = "草图生成超时/未见成品"


def _run_job_sync(job):
    kind = job["kind"]
    job["status"] = "running"
    try:
        if kind == "portrait":
            _job_portrait(job)
        elif kind == "identity_image":
            _job_identity(job, "image")
        elif kind == "identity_portrait":
            _job_identity(job, "portrait")
        elif kind == "prepare":
            _job_prepare(job)
        elif kind == "sketch":
            _job_sketch(job)
        else:
            job["status"] = "failed"; job["error"] = f"未知 kind: {kind}"
    except Exception as e:
        job["status"] = "failed"; job["error"] = f"{type(e).__name__}: {str(e)[:160]}"
    job["ts"] = time.time()


# ---------- worker ----------
async def _worker():
    loop = asyncio.get_event_loop()
    while True:
        job = await _queue.get()
        try:
            for attempt in range(MAX_RETRY + 1):
                job["attempt"] = attempt + 1
                await loop.run_in_executor(None, _run_job_sync, job)
                if job["status"] == "done":
                    break
                if attempt < MAX_RETRY and job["kind"] not in ("prepare",):
                    job["status"] = "retrying"
                    await asyncio.sleep(2)
        finally:
            if job["status"] == "retrying":
                job["status"] = "failed"
            _queue.task_done()


def start_worker():
    global _worker_tasks
    if not _worker_tasks or all(t.done() for t in _worker_tasks):
        _worker_tasks = [asyncio.ensure_future(_worker()) for _ in range(CONCURRENCY)]


# ---------- 入队 API ----------
def enqueue(project, kind, target, extra=None):
    jid = uuid.uuid4().hex[:8]
    job = {"id": jid, "project": project, "kind": kind, "target": target,
           "status": "queued", "result_url": None, "error": None,
           "attempt": 0, "pos": _queue.qsize()}
    if extra:
        job.update(extra)
    jobs[jid] = job
    _queue.put_nowait(job)
    return jid


def prepare_episode(project, novel_text, target_episodes=1):
    return enqueue(project, "prepare", project,
                   {"novel_text": novel_text, "target_episodes": target_episodes})


def enqueue_batch(project, chars, with_identity=False, kinds=("portrait",)):
    ids = []
    for c in chars:
        for kind in kinds:
            ids.append(enqueue(project, kind, c))
        if with_identity:
            ids.append(enqueue(project, "identity_image", c))
    return ids


def enqueue_sketches(project, count=1, episode_num=None):
    ids = []
    for i in range(count):
        ids.append(enqueue(project, "sketch", f"ep{episode_num or _episode.get(project) or i+1}",
                           {"episode_num": episode_num}))
    return ids


def status():
    out = []
    for j in jobs.values():
        d = dict(j)
        if d["kind"] == "prepare" or "novel_text" in d:
            d.pop("novel_text", None)
        out.append(d)
    return sorted(out, key=lambda j: j.get("ts", 0), reverse=True)
