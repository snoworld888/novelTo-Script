"""FastAPI routes — user-isolated LLM, projects, auth"""

import asyncio
import json
import sys
import time
import traceback
import uuid
from fastapi import APIRouter, HTTPException, Request
from novel_to_script.models import ConvertRequest, ConvertResponse, Meta, Script, Prop
from novel_to_script.chapter_splitter import split_chapters
from novel_to_script.llm_provider import DeepSeekProvider, MockProvider
from novel_to_script.assembler import assemble_script, fill_visual_prompts
from novel_to_script import config as api_config
from novel_to_script.auth import register_user, login_user, verify_token, get_user_profile, update_profile, change_password
from novel_to_script.projects import (create_project, list_projects, get_project, save_project, delete_project, add_revision, list_revisions, get_revision)
from novel_to_script import produce_queue
from novel_to_script import engine

api_router = APIRouter(prefix="/api")
tasks: dict[str, dict] = {}
_user_providers: dict[int, DeepSeekProvider] = {}


async def _get_provider(user_id: int):
    """Get or create user's LLM provider."""
    if user_id not in _user_providers:
        key = await api_config.get_api_key(user_id)
        if key:
            _user_providers[user_id] = DeepSeekProvider(key)
    if user_id not in _user_providers:
        return MockProvider()
    return _user_providers[user_id]


def _get_user_id(req: Request) -> int:
    auth = req.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="需要登录")
    payload = verify_token(auth[7:])
    if not payload:
        raise HTTPException(status_code=401, detail="登录已过期")
    return payload["user_id"]


# ====== Config ======

@api_router.get("/config")
async def api_get_config(req: Request):
    try:
        uid = _get_user_id(req)
        ok = await api_config.has_api_key(uid)
        return {"api_key_set": ok}
    except HTTPException:
        return {"api_key_set": False}


@api_router.post("/config/key")
async def api_set_key(request: dict, req: Request):
    uid = _get_user_id(req)
    key = request.get("api_key", "").strip()
    if not key:
        raise HTTPException(status_code=400, detail="API Key 不能为空")
    await api_config.set_api_key(uid, key)
    _user_providers[uid] = DeepSeekProvider(key)
    return {"ok": True, "message": "API Key 已设置"}


# ====== Convert ======

async def _process_conversion(task_id: str, user_id: int, text: str,
                               outline: dict | None = None, chapter_indices: list[int] | None = None):
    _t0 = time.time()
    try:
        all_chapters = split_chapters(text)
        if chapter_indices is not None and len(chapter_indices) > 0:
            valid = sorted(i for i in chapter_indices if 0 <= i < len(all_chapters))
            chapters = [all_chapters[i] for i in valid]
        else:
            chapters = all_chapters
        # 诊断日志：真正参与转换的章节数与字数（用于发现“一章被误切成多段”）
        print(f"[convert] task={task_id} raw_chapters={len(all_chapters)} used_chapters={len(chapters)} "
              f"total_chars={sum(len(c) for _, c in chapters)}", file=sys.stderr, flush=True)
        tasks[task_id]["chapters"] = [t for t, _ in chapters]
        tasks[task_id]["status"] = "processing"
        tasks[task_id]["progress"] = 5

        provider = await _get_provider(user_id)
        # 自动路由：真用 LLM 时先确保常驻 llm（出图任务会自动切回 image）
        if not isinstance(provider, MockProvider):
            try:
                ok, note = await asyncio.to_thread(engine.ensure, "llm")
                tasks[task_id]["engine"] = note
                print(f"[convert] engine ensure llm -> ok={ok} {note}", file=sys.stderr, flush=True)
            except Exception as e:
                print(f"[convert] engine ensure error: {e}", file=sys.stderr, flush=True)
        _tc = time.time()

        def _on_batch(done: int, total: int) -> None:
            # 批次进度映射到 10~95，完成后再置 100；同时记录 X/Y 批供前端展示
            pct = int(10 + 85 * (done / max(1, total)))
            tasks[task_id]["progress"] = min(95, pct) if done else tasks[task_id].get("progress", 10)
            tasks[task_id]["batch_done"] = done
            tasks[task_id]["batch_total"] = total
            print(f"[convert] task={task_id} progress batch {done}/{total} -> {tasks[task_id]['progress']}%",
                  file=sys.stderr, flush=True)

        # 先跑“视觉圣经”：据内容自动定全篇统一画风 + 角色外观卡（Mock 无此方法则跳过）
        bible = {}
        if hasattr(provider, "generate_style_bible"):
            sample = "\n\n".join(f"{t}\n{c}" for t, c in chapters[:2])[:6000]
            if outline:
                sample += "\n\n[设定]\n" + json.dumps(outline, ensure_ascii=False)[:2000]
            try:
                tasks[task_id]["progress"] = 8
                bible = await provider.generate_style_bible(sample)
            except Exception as be:
                print(f"[convert] task={task_id} bible failed: {type(be).__name__}: {str(be)[:100]}", file=sys.stderr, flush=True)
                bible = {}

        all_chars, all_scenes = await provider.convert_novel(chapters, outline, progress_cb=_on_batch, bible=bible or None)
        print(f"[convert] task={task_id} llm_done in {time.time()-_tc:.1f}s chars={len(all_chars)} scenes={len(all_scenes)}",
              file=sys.stderr, flush=True)

        meta = Meta(title=f"{chapters[0][0] if chapters else 'Untitled'} Script",
                    original_work="Original Novel", original_author="Unknown",
                    genre=bible.get("genre", ""), style=bible.get("style", ""),
                    visual_style_prompt=bible.get("visual_style_prompt", ""),
                    negative_prompt=bible.get("negative_prompt", ""),
                    aspect_ratio=bible.get("aspect_ratio") or "16:9")
        script = assemble_script(meta, all_chars, all_scenes)
        script = fill_visual_prompts(script, bible)
        tasks[task_id]["script"] = script
        tasks[task_id]["status"] = "completed"
        tasks[task_id]["progress"] = 100
    except Exception as e:
        # 不再静默吞异常：把完整堆栈打到日志，错误摘要回传前端
        print(f"[convert] task={task_id} FAILED in {time.time()-_t0:.1f}s: {type(e).__name__}: {e}",
              file=sys.stderr, flush=True)
        traceback.print_exc(file=sys.stderr)
        tasks[task_id]["status"] = "error"; tasks[task_id]["error"] = str(e)[:200]


@api_router.post("/convert", response_model=ConvertResponse)
async def start_conversion(request: ConvertRequest, req: Request):
    uid = _get_user_id(req)
    if not await api_config.has_api_key(uid):
        raise HTTPException(status_code=400, detail="请先设置 API Key")
    chapters = split_chapters(request.text)
    if not chapters:
        raise HTTPException(status_code=400, detail="No chapters detected")
    task_id = str(uuid.uuid4())[:8]
    tasks[task_id] = {"status": "processing", "progress": 5, "chapters": [t for t, _ in chapters], "script": None, "error": None, "batch_done": None, "batch_total": None}
    asyncio.create_task(_process_conversion(task_id, uid, request.text, request.outline, request.chapter_indices))
    return ConvertResponse(task_id=task_id, status="processing", progress=5, chapters=[t for t, _ in chapters], script=None)


@api_router.get("/convert/{task_id}", response_model=ConvertResponse)
async def get_status(task_id: str):
    task = tasks.get(task_id)
    if not task: raise HTTPException(status_code=404, detail="Task not found")
    return ConvertResponse(task_id=task_id, status=task["status"], progress=task["progress"], chapters=task.get("chapters", []), batch_done=task.get("batch_done"), batch_total=task.get("batch_total"), script=task.get("script"), error=task.get("error"))


# ====== Chapters / Outline ======

@api_router.post("/complete")
async def api_complete(request: dict, req: Request):
    """按需补全剧本缺失信息(道具 props / 角色声线 voice / 场景提示词)。用专用小调用生成，失败有兜底。"""
    uid = _get_user_id(req)
    if not await api_config.has_api_key(uid):
        raise HTTPException(status_code=400, detail="请先设置 API Key")
    try:
        await asyncio.to_thread(engine.ensure, "llm")
    except Exception as e:
        print(f"[complete] engine ensure error: {e}", file=sys.stderr, flush=True)
    script_dict = request.get("script") or {}
    text = request.get("text") or ""
    fields = request.get("fields") or []   # 可显式指定 ["props","voice"]；空=自动补所有缺项
    # 无原文时从剧本场景兜底重建文本，保证 props/声线仍可生成
    if not text:
        chunks: list[str] = []
        for s in script_dict.get("scenes", []) or []:
            loc = s.get("location") or {}
            chunks.append(f"{loc.get('name','')} {loc.get('time','')} {loc.get('description','')}")
            for e in s.get("elements", []) or []:
                if e.get("content"):
                    chunks.append(str(e["content"]))
                for ln in (e.get("lines") or []):
                    chunks.append(str(ln))
                if e.get("notes"):
                    chunks.append(str(e["notes"]))
        text = "。".join(chunks)
    print(f"[complete] uid={uid} text_len={len(text)} fields={fields} props_in={len(script_dict.get('props',[]) or [])}", file=sys.stderr, flush=True)
    try:
        script = Script(**script_dict)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"script 结构无效: {str(e)[:120]}")
    provider = await _get_provider(user_id=uid)
    filled: list[str] = []

    # 道具 props
    if (not fields or "props" in fields) and not script.props and hasattr(provider, "generate_props") and text:
        for p in await provider.generate_props(text):
            nm = str(p.get("name") or "").strip()
            if not nm:
                continue
            script.props.append(Prop(
                id=f"prop_{len(script.props)+1:03d}", name=nm,
                prop_type=str(p.get("prop_type") or "").strip(), owner=str(p.get("owner") or "").strip(),
                description=str(p.get("description") or "").strip(),
                visual_prompt=str(p.get("visual_prompt") or "").strip(),
                aliases=[str(a) for a in (p.get("aliases") or []) if str(a).strip()],
            ))
        if script.props:
            filled.append("props")

    # 角色声线 voice_profile
    if (not fields or "voice" in fields) and hasattr(provider, "generate_voice_profiles"):
        missing = [c for c in script.characters if not (c.voice_profile or {})]
        if missing and text:
            vmap = await provider.generate_voice_profiles([c.name for c in missing], text)
            for c in script.characters:
                if not c.voice_profile and vmap.get(c.name):
                    c.voice_profile = {k: str(v) for k, v in vmap[c.name].items() if str(v).strip()}
            if any(c.voice_profile for c in script.characters):
                filled.append("voice")

    # 场景/角色出图提示词与全局风格的兜底(确定性，不再调用模型)
    pseudo_bible = {
        "visual_style_prompt": script.meta.visual_style_prompt,
        "negative_prompt": script.meta.negative_prompt,
        "aspect_ratio": script.meta.aspect_ratio,
        "characters": [{"name": c.name, "visual_tags": c.visual_tags, "appearance": c.appearance, "voice": c.voice_profile} for c in script.characters],
        "props": [{"name": p.name, "prop_type": p.prop_type, "owner": p.owner, "description": p.description, "visual_prompt": p.visual_prompt} for p in script.props],
    }
    script = fill_visual_prompts(script, pseudo_bible)

    print(f"[complete] result filled={filled} props={len(script.props)} voices={sum(1 for c in script.characters if c.voice_profile)}", file=sys.stderr, flush=True)
    return {"ok": True, "script": script.model_dump(), "filled": filled,
            "message": ("已补全: " + "、".join(filled)) if filled else "未补全到内容(道具/声线可能需重试，或原文信息不足)"}


# ====== 出图任务队列 ======

@api_router.post("/produce/enqueue")
async def api_produce_enqueue(request: dict, req: Request):
    """单张入队：用户逐张提交，进串行队列，不并发撞锁。"""
    _get_user_id(req)
    project = (request.get("project") or "").strip()
    kind = (request.get("kind") or "portrait").strip()
    target = (request.get("target") or "").strip()
    if not project or not target:
        raise HTTPException(status_code=400, detail="需要 project 与 target")
    jid = produce_queue.enqueue(project, kind, target, request.get("extra"))
    return {"ok": True, "job_id": jid, "queued": produce_queue._queue.qsize()}


@api_router.post("/produce/batch")
async def api_produce_batch(request: dict, req: Request):
    """统一一键出图：整批(默认角色肖像)入队，按并发配置串行/并行生产。"""
    _get_user_id(req)
    project = (request.get("project") or "").strip()
    chars = request.get("chars") or []
    with_identity = bool(request.get("with_identity"))
    kinds = request.get("kinds") or ["portrait"]
    if not project or not chars:
        raise HTTPException(status_code=400, detail="需要 project 与角色列表")
    ids = produce_queue.enqueue_batch(project, [str(c) for c in chars], with_identity, tuple(kinds))
    return {"ok": True, "job_ids": ids, "count": len(ids), "queued": produce_queue._queue.qsize()}


@api_router.post("/produce/prepare")
async def api_produce_prepare(request: dict, req: Request):
    """建集：小说入库→episode plan（造型图/草图的前置）。较慢，走 DramaClaw 模型链路。"""
    _get_user_id(req)
    project = (request.get("project") or "").strip()
    novel_text = request.get("novel_text") or ""
    if not project or not novel_text.strip():
        raise HTTPException(status_code=400, detail="需要 project 与小说正文")
    jid = produce_queue.prepare_episode(project, novel_text, int(request.get("target_episodes") or 1),
                                        request.get("spine_template") or "narrated")
    return {"ok": True, "job_id": jid}


@api_router.post("/produce/sketches")
async def api_produce_sketches(request: dict, req: Request):
    """场景草图：对已建集的项目按集提交草图生成（需先 prepare）。"""
    _get_user_id(req)
    project = (request.get("project") or "").strip()
    if not project:
        raise HTTPException(status_code=400, detail="需要 project")
    ids = produce_queue.enqueue_sketches(project, int(request.get("count") or 1), request.get("episode_num"))
    return {"ok": True, "job_ids": ids, "count": len(ids)}


@api_router.get("/produce/status")
async def api_produce_status(req: Request):
    _get_user_id(req)
    jobs = produce_queue.status()
    return {"jobs": jobs, "pending": produce_queue._queue.qsize(),
            "concurrency": produce_queue.CONCURRENCY, "max_retry": produce_queue.MAX_RETRY,
            "episodes": produce_queue._episode,
            "engine": engine.current_resident(), "auto_route": engine.AUTO_ROUTE,
            "engine_snapshot": await asyncio.to_thread(engine.snapshot),
            "engine_events": engine.events()[:30]}


@api_router.get("/engine/status")
async def api_engine_status(req: Request):
    _get_user_id(req)
    return {"snapshot": await asyncio.to_thread(engine.snapshot), "events": engine.events()[:50]}


@api_router.post("/chapters")
async def detect_chapters(request: dict):
    text = request.get("text", "")
    if not text.strip(): raise HTTPException(status_code=400, detail="Text is required")
    chapters = split_chapters(text)
    return {"chapters": [{"index": i, "title": t, "length": len(c)} for i, (t, c) in enumerate(chapters)], "total_chapters": len(chapters), "total_chars": sum(len(c) for _, c in chapters)}


OUTLINE_PROMPT = """You are a professional script analyst. Read the entire novel and produce a scene breakdown outline.

## Output Format

Return a JSON object (no markdown code blocks):

{
  "chapter_outlines": [
    {
      "chapter_title": "Chapter title",
      "scenes": [
        {
          "scene_number": 1,
          "location_name": "Location name",
          "time": "morning/day/night/evening",
          "summary": "What happens in this scene (2-3 sentences)",
          "key_dialogue_preview": "Short preview of key dialogue if any",
          "characters_involved": ["Character Name"]
        }
      ]
    }
  ],
  "character_preview": [
    {
      "name": "Character name",
      "role_guess": "protagonist/supporting/extra",
      "brief_intro": "One-line description",
      "first_appearance_scene": 1
    }
  ],
  "total_scenes": 9,
  "analysis_notes": "Brief notes about the novel structure and adaptation suggestions"
}

## Rules

1. Read ALL chapters before producing the outline
2. Each scene should be a self-contained unit with clear beginning/end
3. Character names must be from the actual novel text
4. scene_number sequential across all chapters
5. Return ONLY valid JSON, no extra text. Start your response with { and end with }."""


@api_router.post("/outline")
async def analyze_outline(request: dict, req: Request):
    uid = _get_user_id(req)
    if not await api_config.has_api_key(uid):
        raise HTTPException(status_code=400, detail="请先设置 API Key")
    text = request.get("text", ""); chapters = split_chapters(text)
    if not text.strip(): raise HTTPException(status_code=400, detail="Text is required")
    if not chapters: raise HTTPException(status_code=400, detail="No chapters detected")
    try:
        provider = await _get_provider(uid)
        MAX_OUTLINE = 20
        outline_chapters = chapters[:MAX_OUTLINE - 3] + chapters[-3:] if len(chapters) > MAX_OUTLINE else chapters
        parts = [f"## {t}\n\n{c[:1500]}{'...' if len(c) > 1500 else ''}" for t, c in outline_chapters]
        resp = await provider._client.chat.completions.create(
            model=provider._model,
            messages=[{"role": "system", "content": OUTLINE_PROMPT}, {"role": "user", "content": f"Analyze:\n\n{"\n".join(parts)}"}],
            temperature=0.5, max_tokens=8192,
        )
        from novel_to_script.llm_provider import _parse_completion; data = _parse_completion(resp)
        return {"chapter_outlines": data.get("chapter_outlines", []), "character_preview": data.get("character_preview", []), "total_scenes": data.get("total_scenes", 0), "analysis_notes": data.get("analysis_notes", ""), "chapter_titles": [t for t, _ in chapters]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Outline failed: {str(e)}")


# ====== Revision ======

REVISION_PROMPT = """You are a professional script editor. Given a complete script in JSON format and a user's revision instruction, modify the script accordingly.

## Rules

1. ONLY modify parts related to the user's instruction. Keep everything else identical.
2. Return the ENTIRE modified script as valid JSON — not just the changed parts.
3. You may add/remove/modify scenes, characters, dialogue, actions, or any element.
4. If adding new characters, assign them new IDs (char_NNN format, next available number).
5. Provide a brief summary of what you changed in Chinese.

## Output Format

Return a JSON object (no markdown code blocks):

{
  "modified_script": { ... full script JSON ... },
  "message": "Summary of changes in Chinese",
  "changes_summary": ["Change 1", "Change 2"]
}"""


@api_router.post("/revision")
async def revise_script(request: dict, req: Request):
    uid = _get_user_id(req)
    if not await api_config.has_api_key(uid):
        raise HTTPException(status_code=400, detail="请先设置 API Key")
    script_json = request.get("script"); instruction = request.get("instruction", "")
    if not script_json or not instruction.strip():
        raise HTTPException(status_code=400, detail="script and instruction are required")
    try:
        provider = await _get_provider(uid)
        payload = json.dumps(script_json, ensure_ascii=False, indent=2)
        resp = await provider._client.chat.completions.create(
            model=provider._model,
            messages=[{"role": "system", "content": REVISION_PROMPT}, {"role": "user", "content": f"## Original\n```json\n{payload}\n```\n\n## Instruction\n\n{instruction}"}],
            temperature=0.5, max_tokens=16384,
        )
        from novel_to_script.llm_provider import _parse_completion; data = _parse_completion(resp)
        return {"modified_script": data.get("modified_script", script_json), "message": data.get("message", ""), "changes_summary": data.get("changes_summary", [])}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Revision failed: {str(e)}")


# ====== Auth ======

@api_router.post("/auth/register")
async def api_register(request: dict):
    result = await register_user(request.get("username", ""), request.get("password", ""))
    if not result["ok"]: raise HTTPException(status_code=400, detail=result["message"])
    return result

@api_router.post("/auth/login")
async def api_login(request: dict):
    result = await login_user(request.get("username", ""), request.get("password", ""))
    if not result["ok"]: raise HTTPException(status_code=400, detail=result["message"])
    return result

@api_router.get("/auth/me")
async def api_me(req: Request): return await get_user_profile(_get_user_id(req))

@api_router.post("/auth/profile")
async def api_update_profile(request: dict, req: Request): return await update_profile(_get_user_id(req), request.get("display_name", ""))

@api_router.post("/auth/password")
async def api_change_password(request: dict, req: Request):
    result = await change_password(_get_user_id(req), request.get("old_password", ""), request.get("new_password", ""))
    if not result["ok"]: raise HTTPException(status_code=400, detail=result.get("message", "修改失败"))
    return result


# ====== Projects ======

@api_router.post("/projects")
async def api_create_project(request: dict, req: Request): return await create_project(_get_user_id(req), request.get("name", "未命名"), request.get("text", ""))

@api_router.get("/projects")
async def api_list_projects(req: Request): return await list_projects(_get_user_id(req))

@api_router.get("/projects/{project_id}")
async def api_get_project(project_id: int, req: Request):
    proj = await get_project(_get_user_id(req), project_id)
    if not proj: raise HTTPException(status_code=404, detail="项目不存在")
    return proj

@api_router.put("/projects/{project_id}")
async def api_save_project(project_id: int, request: dict, req: Request): return {"ok": await save_project(_get_user_id(req), project_id, request.get("text", ""), request.get("script_json", ""))}

@api_router.delete("/projects/{project_id}")
async def api_delete_project(project_id: int, req: Request):
    if not await delete_project(_get_user_id(req), project_id): raise HTTPException(status_code=404, detail="项目不存在")
    return {"ok": True}


# ====== Revisions ======

@api_router.post("/projects/{project_id}/revisions")
async def api_add_revision(project_id: int, request: dict, req: Request): return await add_revision(project_id, request.get("action", "生成"), request.get("script_json", ""), request.get("chapter_count", 0), request.get("scene_count", 0), request.get("chapter_names", ""), request.get("revision_id", 0))

@api_router.get("/projects/{project_id}/revisions")
async def api_list_revisions(project_id: int, req: Request): return await list_revisions(project_id)

@api_router.get("/projects/{project_id}/revisions/{revision_id}")
async def api_get_revision(project_id: int, revision_id: int, req: Request):
    r = await get_revision(revision_id)
    if not r: raise HTTPException(status_code=404, detail="版本不存在")
    return r
