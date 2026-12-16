"""LLM Provider abstract interface + Mock + DeepSeek implementation"""

import json
import re
import sys
import time
from typing import Protocol, runtime_checkable
from openai import AsyncOpenAI, AuthenticationError
from novel_to_script.models import (
    Script, Meta, Character, Scene, Location,
    ActionElement, DialogueElement, TransitionElement,
)
from novel_to_script.config import DEEPSEEK_API_KEY, DEEPSEEK_BASE_URL, DEEPSEEK_MODEL, LLM_TIMEOUT, LLM_BATCH_SIZE, LLM_BATCH_MAX_CHARS, LLM_CHUNK_CHARS
from novel_to_script.assembler import merge_chapter_result

FULL_NOVEL_PROMPT = """你是一个专业的剧本转写专家。你的任务是将小说的**每一个情节**都转换为剧本格式，决不遗漏。

## 输出格式

返回 JSON（不要 markdown 包裹）：
{
  "characters": [{"id": "char_001", "name": "角色名", "role": "主角/配角/龙套", "description": "角色背景", "traits": ["性格标签"], "relationships": [{"target": "char_002", "relation": "朋友"}]}],
  "scenes": [{
    "scene_number": 1,
    "location": {"name": "地点", "time": "清晨/上午/下午/傍晚/夜晚", "description": "环境细节"},
    "characters_present": ["char_001"],
    "elements": [元素列表]
  }]
}

元素类型：
- {"type": "action", "content": "动作描述"}
- {"type": "dialogue", "speaker": "char_001", "lines": ["台词1", "台词2"], "emotion": "语气", "notes": "提示"}
- {"type": "transition", "content": "转场"}

## 最重要的规则：不要遗漏任何情节

**每一段对话 = 一个场景**。**每一次人物行动 = 一个场景**。**每一次地点转移 = 一个场景**。

判断是否该有单独场景的标准：
- 两个人说了话 → 必须有 dialogue element
- 主角做了某个动作（买东西、走路遇见人、干活）→ 必须有 action element
- 环境或时间变了 → 新场景
- 出现了原文中没有的新人物 → 必须加入 characters 列表

**对于重要情节**（推动故事、展示人物关系）：4-6 个 elements，包含完整对话和情感标注。
**对于过渡性情节**（走路、干活、日常）：1-2 个 action element 概括即可，但不能省略。

## 示例：一章应该拆成多少场景

一章 3000 字的小说，通常包含 4-7 个场景。例如：
- 主角起床、回忆往事 → 场景1
- 邻居来访、告知消息 → 场景2
- 主角去镇上、路遇某人 → 场景3
- 买卖交易、被他人抢先 → 场景4（绝不能漏！）
- 回家路上、遇到算命先生 → 场景5
- 回到家、与邻居对话 → 场景6

**检查方法**：生成后数一下，一章 3000 字至少产出 4 个场景。如果只有 2 个场景，肯定漏了。

## 角色关系

每个角色必须填写 relationships 数组，分析原文中人物之间的关系：
- 朋友、邻居、主仆、师徒、父子、敌人、同门、恋人 等
- target 填写目标角色的 id（如 char_002）
- 至少为主要角色之间的重要关系标注

## 回忆/闪回的处理（非常重要）

**小说中的回忆、闪回、内心独白，绝不能压缩成一句话**。要作为独立场景完整展开。

错误示例：
  原文："陈平安想起白天买鲤鱼被抢的经过"
  错误转写：{"type": "action", "content": "陈平安想起白天买鱼被抢。"}  ← 太简略！

正确做法：把回忆内容写成独立场景，就像它正在发生一样。
  场景A（当前时间线）：锦衣少年道谢、丢绣袋
  场景B（闪回）：陈平安在街上看到中年人提鱼篓 → 出价十文被拒 → 软磨硬泡谈到二十文 → 锦衣少年出现用五十文直接买走 → 陈平安无奈看他们离开

**回忆场景中的人物也要加入 characters 列表**（如卖鱼中年人），即使只在这一场出现。

## 对话处理

- 原文中有对话的地方，必须转为 dialogue element。不要把对话改写成 action 描述。
- 对话的 lines 数组每项是一句台词，不要合并多句。
- emotion 和 notes 尽量填写，帮助演员理解表演方式。

## 其他规则

1. 角色 ID char_001, char_002... 按首次出场顺序
2. role 必须是：主角/配角/龙套
3. speaker 必须使用 characters 中已定义的 id（如 char_001），绝对不允许使用角色名、昵称或描述文字作为 speaker
4. 真实角色名、真实对话，不编造
5. 先通读全文再开始写
6. 只返回 JSON，不返回其他文字"""


STYLE_BIBLE_PROMPT = """你是资深漫剧美术指导。读小说片段，产出【全篇统一】的视觉设定，供文生图模型(SD)使用。

只返回 JSON（不要 markdown），格式：
{
  "genre": "题材，如 仙侠/玄幻/都市/科幻/古风",
  "style": "画风中文名，如 国风厚涂/赛璐璐动漫/写实CG",
  "visual_style_prompt": "英文SD画风标签，逗号分隔，例如: chinese xianxia, detailed matte painting, cinematic lighting, warm palette, 2D anime cel shading",
  "negative_prompt": "英文负面词，例如: text, watermark, logo, extra fingers, deformed hands, lowres",
  "aspect_ratio": "16:9",
  "characters": [
    {
      "name": "角色名",
      "appearance": {"face":"脸型/五官", "hair":"发型发色", "eyes":"瞳色", "build":"身材/年龄", "costume":"服饰", "palette":"主配色"},
      "visual_tags": "英文简短外观关键词(全剧复用，务必固定，如: pale thin teen boy, messy black hair, plain grey robe)",
      "image_prompt": "角色定妆英文SD提示词(one character portrait, ... , white background)",
      "voice": {"gender":"male/female", "age_group":"youth/adult/elder", "timbre":"音色, 如 低沉沙哑", "pace":"语速, 如 缓慢", "tone":"语气, 如 冷静阴郁", "language":"zh"}
    }
  ],
  "props": [
    {"name":"道具名","prop_type":"武器/丹药/法器/日常/文书","owner":"归属角色名","description":"外观与用途","visual_prompt":"道具定妆英文SD提示词(item, ... , plain background)"}
  ]
}

规则:
1. 画风要贴合题材与氛围，且【整部只用一套】(visual_style_prompt / negative_prompt 全剧复用)。
2. 主要角色各给一张固定外观卡；若原文对长相着墨少，就合理外推一个自洽且便于反复出图一致的设计。
3. 每个会说话的角色给一条 voice(声线)描述: 依据其性别/年龄/性格/身份推断音色语速语气。
4. props 列出全篇反复出现或关键道具(最多12个)，owner 填角色名; visual_prompt 为可出图的英文标签。
5. characters 只列主要+重要配角(最多8个)。appearance/visual_tags/voice 用中文为主、visual_prompt 用英文，便于直接喂模型。
6. 只返回 JSON。"""


IMAGE_DIRECTIVE = """

## 出图(漫剧)附加要求（精简版，控制输出量；在原 JSON 基础上补充以下字段）
- 每个 character 额外输出:
  "visual_tags": 一句简短固定的英文外观关键词(整剧复用, 不可每次改动, 如 "pale thin teen boy, messy black hair, plain grey robe");
  "image_prompt": 角色定妆英文SD提示词(one character portrait, 含其 visual_tags, plain background).
  appearance 可省略或给极短 {hair,eyes,costume}. 若下方给出【统一角色外观卡】，必须原样复用其 visual_tags.
- 每个 scene 额外输出:
  "camera"(景别, 如 medium shot/close-up), "lighting"(如 warm lantern light), "mood",
  "image_prompt": 本镜主画面英文SD提示词——逗号标签，必须包含本场景各出场角色的 visual_tags(保证人物一致)+场景/构图/光线, 末尾接全局画风.
- elements 不需要单独提示词(省略 visual_prompt), 保持原样。
- 全篇只用一套画风标签，人物外观前后一致。仍只返回 JSON。"""


PROPS_PROMPT = """从给定小说文本抽取【关键道具】，最多10个（反复出现或推动剧情的物品，如 武器/丹药/法器/文书/信物）。
只返回 JSON：{"props":[{"name":"道具名","prop_type":"武器/丹药/法器/日常/文书","owner":"归属角色名(不确定可空)","description":"外观与用途(中文)","visual_prompt":"英文SD道具定妆标签(item, ... , plain background)"}]}
只返回 JSON。"""


VOICE_PROMPT = """为下列每个角色设计一条【声线】，用于TTS音色设计。依据其性别、年龄、身份、性格推断。
只返回 JSON：{"characters":[{"name":"角色名","voice":{"gender":"male/female","age_group":"youth/adult/elder","timbre":"音色, 如 低沉沙哑","pace":"语速, 如 缓慢/急促","tone":"语气, 如 冷静阴郁","language":"zh"}}]}
gender/age_group/language 用英文枚举，其余用中文。只返回 JSON。"""


@runtime_checkable
class LLMProvider(Protocol):
    """LLM Provider protocol interface"""

    async def convert_chapter(
        self, chapter_title: str, chapter_text: str
    ) -> tuple[list[Character], list[Scene]]:
        """Convert a single chapter to character and scene lists."""
        ...

    async def convert_novel(
        self, chapters: list[tuple[str, str]], outline: dict | None = None,
        progress_cb=None, bible=None,
    ) -> tuple[list[Character], list[Scene]]:
        """Convert ALL chapters at once to complete character and scene lists.

        Args:
            chapters: List of (chapter_title, chapter_text) tuples
            outline: Optional user-edited outline for guidance

        Returns:
            (complete character list, complete scene list)
        """
        ...


class MockProvider:
    """Mock LLM Provider for testing without real API"""

    async def convert_chapter(
        self, chapter_title: str, chapter_text: str
    ) -> tuple[list[Character], list[Scene]]:
        """Generate mock script data for one chapter"""
        char_count = max(1, len(chapter_text) // 500)
        characters: list[Character] = []
        for i in range(char_count):
            characters.append(Character(
                id=f"char_{i+1:03d}",
                name=f"Character {i+1}",
                role="主角" if i == 0 else "配角",
                description=f"Character from {chapter_title}",
                traits=["clever"] if i == 0 else [],
            ))
        scene = Scene(
            scene_number=1,
            location=Location(name="Example", time="day", description="Generic location"),
            characters_present=[c.id for c in characters],
            elements=[
                ActionElement(type="action", content="(Mock data. Real API will generate actual script content.)"),
            ],
        )
        return characters, [scene]

    async def convert_novel(
        self, chapters: list[tuple[str, str]], outline: dict | None = None,
        progress_cb=None, bible=None,
    ) -> tuple[list[Character], list[Scene]]:
        """Generate mock script data for all chapters at once"""
        chars: list[Character] = []
        scenes: list[Scene] = []
        total = max(1, len(chapters))
        for i, (title, content) in enumerate(chapters, start=1):
            c, s = await self.convert_chapter(title, content)
            for sc in s:
                sc.scene_number = len(scenes) + 1
            chars.extend(c)
            scenes.extend(s)
            if progress_cb:
                progress_cb(i, total)
        return chars, scenes


class DeepSeekProvider:
    """DeepSeek LLM Provider for novel-to-script conversion"""

    def __init__(self, api_key: str = ""):
        key = api_key or DEEPSEEK_API_KEY
        self._client = AsyncOpenAI(
            api_key=key,
            base_url=DEEPSEEK_BASE_URL,
            timeout=LLM_TIMEOUT,
            max_retries=1,
        )
        self._model = DEEPSEEK_MODEL

    async def generate_style_bible(self, sample_text: str) -> dict:
        """读小说片段，产出全篇统一视觉设定(画风+角色外观卡)。失败则返回空 dict。"""
        if not sample_text or not sample_text.strip():
            return {}
        text = sample_text.strip()[:6000]
        try:
            resp = await self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": STYLE_BIBLE_PROMPT},
                    {"role": "user", "content": text},
                ],
                temperature=0.3,
                max_tokens=4096,
            )
        except Exception as e:
            print(f"[bible] 生成失败: {type(e).__name__}: {str(e)[:120]}", file=sys.stderr, flush=True)
            return {}
        msg = resp.choices[0].message
        content = (getattr(msg, "content", None) or "").strip()
        reasoning = (getattr(msg, "reasoning_content", None) or getattr(msg, "reasoning", None) or "").strip()
        for cand in (content, reasoning):
            if not cand:
                continue
            try:
                data = _extract_json(cand)
                if isinstance(data, dict):
                    print(f"[bible] genre={data.get('genre')} style={data.get('style')} chars={len(data.get('characters', []))}",
                          file=sys.stderr, flush=True)
                    return data
            except ValueError:
                continue
        print("[bible] 解析失败，留空(仍可继续转换)", file=sys.stderr, flush=True)
        return {}

    @staticmethod
    def _resp_json_soft(resp) -> dict:
        try:
            msg = resp.choices[0].message
            content = (getattr(msg, "content", None) or "").strip()
            reasoning = (getattr(msg, "reasoning_content", None) or getattr(msg, "reasoning", None) or "").strip()
            for cand in (content, reasoning):
                if not cand:
                    continue
                try:
                    d = _extract_json(cand)
                    if isinstance(d, dict):
                        return d
                except ValueError:
                    continue
        except Exception:
            pass
        return {}

    async def generate_props(self, sample_text: str) -> list[dict]:
        """专门小调用：抽取关键道具。失败返回 []。"""
        if not (sample_text or "").strip():
            return []
        try:
            resp = await self._client.chat.completions.create(
                model=self._model,
                messages=[{"role": "system", "content": PROPS_PROMPT},
                          {"role": "user", "content": sample_text[:5000]}],
                temperature=0.2, max_tokens=1500,
            )
        except Exception as e:
            print(f"[props] 生成失败 {type(e).__name__}: {str(e)[:100]}", file=sys.stderr, flush=True)
            return []
        data = self._resp_json_soft(resp)
        props = data.get("props") if isinstance(data, dict) else None
        return [p for p in (props or []) if isinstance(p, dict) and str(p.get("name") or "").strip()]

    async def generate_voice_profiles(self, names: list[str], sample_text: str) -> dict:
        """专门小调用：逐角色声线。返回 {name: voice_dict}，失败 {}。"""
        names = [n for n in names if n]
        if not names:
            return {}
        try:
            resp = await self._client.chat.completions.create(
                model=self._model,
                messages=[{"role": "system", "content": VOICE_PROMPT},
                          {"role": "user", "content": "角色: " + "、".join(names) + "\n\n小说片段:\n" + (sample_text or "")[:3500]}],
                temperature=0.2, max_tokens=1500,
            )
        except Exception as e:
            print(f"[voice] 生成失败 {type(e).__name__}: {str(e)[:100]}", file=sys.stderr, flush=True)
            return {}
        data = self._resp_json_soft(resp)
        out = {}
        for c in (data.get("characters") if isinstance(data, dict) else None) or []:
            if isinstance(c, dict) and c.get("name") and isinstance(c.get("voice"), dict):
                out[str(c["name"]).strip()] = c["voice"]
        return out

    async def convert_chapter(
        self, chapter_title: str, chapter_text: str
    ) -> tuple[list[Character], list[Scene]]:
        """Convert a single chapter (legacy method, prefer convert_novel)"""
        user_message = f"## Chapter Title\n{chapter_title}\n\n## Chapter Content\n{chapter_text}"
        response = await self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": FULL_NOVEL_PROMPT},
                {"role": "user", "content": user_message},
            ],
            temperature=0.7,
            max_tokens=16384,
        )
        data = _parse_completion(response)
        characters = [_build_character(c) for c in data.get("characters", [])]
        scenes = [_parse_scene(s, i + 1) for i, s in enumerate(data.get("scenes", []))]
        return characters, scenes

    async def convert_novel(
        self, chapters: list[tuple[str, str]], outline: dict | None = None,
        progress_cb=None, bible: dict | None = None,
    ) -> tuple[list[Character], list[Scene]]:
        """Convert entire novel — batch chapters if needed.

        progress_cb(done_batches, total_batches): 每完成一批回调，供上层刷新真实进度。
        bible: generate_style_bible 产出的统一视觉设定(画风+角色外观卡)，用于全篇人物/画风一致。
        """
        BATCH_SIZE = max(1, LLM_BATCH_SIZE)
        MAX_CHARS = max(1, LLM_BATCH_MAX_CHARS)

        # 先对超长单章切子块，降低单批输出体量（提速 + 避免截断）
        work = _expand_long_chapters(chapters, LLM_CHUNK_CHARS)
        if len(work) != len(chapters):
            print(f"[convert] 超长章自动切块: 章节 {len(chapters)} -> 子块 {len(work)} (chunk_chars={LLM_CHUNK_CHARS})",
                  file=sys.stderr, flush=True)

        # 按“章数上限 + 字符预算”打包批次：单章特别长时会自动退化为每批 1 章，避免一次 prompt 过大导致极慢/超时。
        batches: list[list[tuple[str, str]]] = []
        cur: list[tuple[str, str]] = []
        cur_chars = 0
        for title, content in work:
            clen = len(content)
            if cur and (len(cur) >= BATCH_SIZE or cur_chars + clen > MAX_CHARS):
                batches.append(cur)
                cur = []
                cur_chars = 0
            cur.append((title, content))
            cur_chars += clen
        if cur:
            batches.append(cur)
        if not batches:
            batches = [list(chapters)] if chapters else []

        total = len(batches)
        all_chars: list[Character] = []
        all_scenes: list[Scene] = []
        existing_characters: list[dict] = []
        print(f"[convert] batching chapters={len(chapters)} -> batches={total} (size<={BATCH_SIZE}, chars<={MAX_CHARS})",
              file=sys.stderr, flush=True)
        if progress_cb:
            try:
                progress_cb(0, total)
            except Exception:
                pass

        for bi, batch in enumerate(batches, start=1):
            _bt = time.time()
            chars, scenes = await self._convert_batch(
                batch, outline, existing_characters if existing_characters else None, bible
            )
            print(f"[llm] batch {bi}/{total} chapters={len(batch)} in {time.time()-_bt:.1f}s -> chars={len(chars)} scenes={len(scenes)}",
                  file=sys.stderr, flush=True)
            # Merge characters by name
            merged_chars, scenes = merge_chapter_result(
                all_chars, chars, scenes
            )
            all_chars = merged_chars
            all_scenes.extend(scenes)
            if progress_cb:
                progress_cb(bi, total)

        return all_chars, all_scenes

    async def _convert_batch(
        self,
        chapters: list[tuple[str, str]],
        outline: dict | None,
        existing_characters: list[dict] | None,
        bible: dict | None = None,
    ) -> tuple[list[Character], list[Scene]]:
        """Convert a batch of chapters."""
        parts = []
        # 注入统一视觉圣经(画风 + 角色外观卡)，保证全篇人物/风格一致
        if bible:
            sheet = {
                "genre": bible.get("genre", ""),
                "style": bible.get("style", ""),
                "visual_style_prompt": bible.get("visual_style_prompt", ""),
                "negative_prompt": bible.get("negative_prompt", ""),
                "character_sheets": [
                    {"name": c.get("name"), "visual_tags": c.get("visual_tags", ""),
                     "appearance": c.get("appearance", {})}
                    for c in bible.get("characters", [])
                ],
            }
            parts.append("## Unified Visual Bible (MUST reuse; do NOT redesign these looks)\n")
            parts.append(json.dumps(sheet, ensure_ascii=False, indent=2))
            parts.append("\n---\n")

        if existing_characters:
            parts.append("## Previously Identified Characters (keep their IDs)\n")
            parts.append(json.dumps(existing_characters, ensure_ascii=False, indent=2))
            parts.append("\n---\n")

        for title, content in chapters:
            parts.append(f"## {title}\n\n{content}")
        full_text = "\n\n---\n\n".join(parts)

        outline_guide = ""
        if outline:
            outline_guide = "\n\n## Scene Outline (FOLLOW THIS STRUCTURE)\n\n"
            outline_guide += json.dumps(outline, ensure_ascii=False, indent=2)
            outline_guide += "\n\nFollow this scene breakdown."

        user_msg = full_text + outline_guide

        try:
            response = await self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": FULL_NOVEL_PROMPT + IMAGE_DIRECTIVE},
                    {"role": "user", "content": user_msg},
                ],
                temperature=0.2,
                max_tokens=32768,
            )
        except AuthenticationError:
            raise ValueError("API Key 无效，请检查后重新设置")
        except Exception as e:
            _en = type(e).__name__
            if "Timeout" in _en or "timed out" in str(e).lower():
                raise ValueError(f"LLM 请求超时({_en})，可加大 LLM_TIMEOUT 或减小 LLM_BATCH_SIZE")
            raise ValueError(f"LLM 调用失败({_en}): {str(e)[:140]}")

        data = _parse_completion(response)
        characters = [_build_character(c) for c in data.get("characters", [])]
        scenes = [_parse_scene(s, i + 1) for i, s in enumerate(data.get("scenes", []))]
        return characters, scenes


def _expand_long_chapters(chapters, chunk_chars):
    """把超长单章按段落切成子块 (title -> 'title (片段i/n)')，避免单批输出过大/被截断。"""
    if not chunk_chars or chunk_chars <= 0:
        return chapters
    out = []
    for title, content in chapters:
        if len(content) <= chunk_chars:
            out.append((title, content))
            continue
        paras = content.split("\n")
        parts, cur, curlen = [], [], 0
        for para in paras:
            plen = len(para) + 1
            if cur and curlen + plen > chunk_chars:
                parts.append("\n".join(cur).strip())
                cur, curlen = [], 0
            cur.append(para)
            curlen += plen
        if cur:
            parts.append("\n".join(cur).strip())
        parts = [p for p in parts if p.strip()]
        n = len(parts)
        for i, part in enumerate(parts, start=1):
            out.append((f"{title} (片段{i}/{n})", part))
    return out


def _parse_completion(response) -> dict:
    """从模型响应解析 JSON：优先 content，失败回退 reasoning_content；
    再失败则把模型原始输出片段打到 stderr 并抛带上下文的错误，便于诊断。"""
    choice = response.choices[0]
    msg = choice.message
    finish = getattr(choice, "finish_reason", "")
    content = (getattr(msg, "content", None) or "").strip()
    reasoning = (getattr(msg, "reasoning_content", None) or getattr(msg, "reasoning", None) or "").strip()
    for candidate in (content, reasoning):
        if not candidate:
            continue
        try:
            return _extract_json(candidate)
        except ValueError:
            continue
    print(f"[llm] JSON解析失败 finish={finish} content_len={len(content)} reasoning_len={len(reasoning)}",
          file=sys.stderr, flush=True)
    print(f"[llm] content_head={content[:200]!r} reasoning_tail={reasoning[-200:]!r}",
          file=sys.stderr, flush=True)
    snippet = (content or reasoning)[:160]
    if not snippet:
        raise ValueError(f"模型返回为空(finish={finish})，可能刚经历服务重启/请求超时，请稍后重试")
    raise ValueError(
        f"无法解析模型输出的 JSON(finish={finish})；返回开头: {snippet!r}。"
        f"常见原因: 单次章节太长导致输出被截断——请把该章拆短或减小 LLM_BATCH_MAX_CHARS 后重试。"
    )


def _build_character(data: dict) -> Character:
    """Build Character from LLM dict with role mapping, null-safe."""
    ap = data.get("appearance")
    if not isinstance(ap, dict):
        ap = {}
    return Character(
        id=data.get("id") or "",
        name=data.get("name") or "",
        role=_map_role(data.get("role") or ""),
        description=data.get("description") or "",
        traits=(data.get("traits") or []),
        relationships=(data.get("relationships") or []),
        appearance=ap,
        image_prompt=data.get("image_prompt") or "",
        visual_tags=data.get("visual_tags") or "",
    )


def _extract_json(text: str) -> dict:
    """Extract JSON object from LLM response, handling markdown code blocks."""
    t = text.strip()

    # 1: direct parse
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass

    # 2: ```json ... ``` or ``` ... ```
    m = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", t)
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass

    # 3: strip opening ```json or ```, try remainder
    stripped = re.sub(r"^```(?:json)?\s*", "", t)
    stripped = re.sub(r"\s*```\s*$", "", stripped)
    if stripped != t:
        try:
            return json.loads(stripped)
        except json.JSONDecodeError:
            pass

    # 4: extract from first { to last }
    start = t.find("{")
    end = t.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            return json.loads(t[start:end + 1])
        except json.JSONDecodeError:
            pass

    # 5: try stripping leading backticks from trimmed text too
    if start == -1 and stripped != t:
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start != -1 and end != -1 and end > start:
            try:
                return json.loads(stripped[start:end + 1])
            except json.JSONDecodeError:
                pass

    # 6: auto-repair truncated JSON (output cut off by max_tokens)
    if start != -1:
        chunk = t[start:]

        # Count unmatched brackets
        stack: list[str] = []
        for ch in chunk:
            if ch == '{': stack.append('}')
            elif ch == '[': stack.append(']')
            elif ch == '}':
                if stack and stack[-1] == '}': stack.pop()
            elif ch == ']':
                if stack and stack[-1] == ']': stack.pop()

        if stack:
            # Truncate — strip last comma fragment, close brackets
            last_comma = chunk.rfind(',')
            if last_comma > 0:
                trial = chunk[:last_comma] + ''.join(reversed(stack))
                try:
                    return json.loads(trial)
                except json.JSONDecodeError:
                    pass

            # Fallback: just close brackets
            trial = chunk + ''.join(reversed(stack))
            try:
                return json.loads(trial)
            except json.JSONDecodeError:
                pass

    raise ValueError("Cannot parse JSON from LLM response")


def _map_role(role: str) -> str:
    """Map English/Chinese role values to Schema values."""
    m = {
        "protagonist": "主角", "supporting": "配角", "extra": "龙套",
        "主角": "主角", "配角": "配角", "龙套": "龙套",
    }
    return m.get(role.lower() if role else "", "配角")


def _parse_scene(data: dict, scene_number: int) -> Scene:
    """Convert LLM dict to Scene, with null-safe defaults."""
    elements = []
    for el in (data.get("elements") or []):
        t = (el.get("type") or "action")
        if t == "action":
            elements.append(ActionElement(type="action", content=el.get("content") or "",
                                          visual_prompt=el.get("visual_prompt") or ""))
        elif t == "dialogue":
            speaker = el.get("speaker") or ""
            lines = el.get("lines") or []
            elements.append(DialogueElement(
                type="dialogue", speaker=speaker,
                lines=lines if isinstance(lines, list) else [str(lines)],
                emotion=el.get("emotion") or "",
                notes=el.get("notes") or "",
                visual_prompt=el.get("visual_prompt") or "",
            ))
        elif t == "transition":
            elements.append(TransitionElement(type="transition", content=el.get("content") or ""))
    return Scene(
        scene_number=data.get("scene_number", scene_number),
        location=Location(
            name=(data.get("location") or {}).get("name") or "",
            time=(data.get("location") or {}).get("time") or "",
            description=(data.get("location") or {}).get("description") or "",
        ),
        characters_present=data.get("characters_present") or [],
        elements=elements,
        camera=data.get("camera") or "",
        lighting=data.get("lighting") or "",
        mood=data.get("mood") or "",
        image_prompt=data.get("image_prompt") or "",
    )
