"""剧本组装与校验 — 合并多章结果为完整剧本，输出 YAML"""

import re
import yaml
from novel_to_script.models import Script, Meta, Character, Scene, Prop


def fill_visual_prompts(script: Script, bible: dict | None = None) -> Script:
    """用统一视觉圣经 + 角色 visual_tags，程序化补齐 meta 与每个 scene 的出图提示词，
    保证全篇画风/人物一致，且不依赖模型逐场输出（9B 常漏 scene 级字段）。"""
    bible = bible or {}
    m = script.meta
    if not m.visual_style_prompt:
        m.visual_style_prompt = bible.get("visual_style_prompt", "") or ""
    if not m.negative_prompt:
        m.negative_prompt = bible.get("negative_prompt", "") or ""
    if not m.genre:
        m.genre = bible.get("genre", "") or ""
    if not m.style:
        m.style = bible.get("style", "") or ""
    if not m.aspect_ratio:
        m.aspect_ratio = bible.get("aspect_ratio") or "16:9"
    style = m.visual_style_prompt

    # 角色卡兜底：模型没给 visual_tags 就从圣经按名字补
    sheet = {c.get("name"): c for c in bible.get("characters", []) if c.get("name")}
    for ch in script.characters:
        b = sheet.get(ch.name)
        if not ch.visual_tags and b:
            ch.visual_tags = b.get("visual_tags", "")
        if not ch.appearance and b:
            ch.appearance = b.get("appearance", {}) or {}
        if ch.visual_tags and not ch.image_prompt:
            ch.image_prompt = f"character portrait, {ch.visual_tags}, plain background, {style}".strip(", ")

    byid = {c.id: c for c in script.characters}
    for sc in script.scenes:
        if not sc.camera:
            sc.camera = "medium shot"
        tags = [byid[cid].visual_tags for cid in sc.characters_present
                if cid in byid and byid[cid].visual_tags]
        loc_bits = [x for x in (sc.location.name, sc.location.time, sc.location.description) if x]
        if not sc.image_prompt:
            head = ", ".join(tags + loc_bits + ([sc.lighting] if sc.lighting else []) + ([sc.mood] if sc.mood else []))
            sc.image_prompt = f"{head}, {style}" if head else style

        # 每镜关键帧提示词：复用角色tags+场景, 叠加该镜动作/情绪/台词, 接全局画风
        scene_head = ", ".join([t for t in tags if t] + [b for b in loc_bits if b])
        for el in sc.elements:
            if getattr(el, "visual_prompt", ""):
                continue
            extra = []
            if getattr(el, "emotion", ""):
                extra.append(str(el.emotion))
            if getattr(el, "notes", ""):
                extra.append(str(el.notes))
            content = getattr(el, "content", "") or " ".join(getattr(el, "lines", []) or [])
            if content:
                extra.append(str(content)[:50])
            frame = ", ".join([x for x in ([scene_head] + extra) if x])
            el.visual_prompt = f"{frame}, {style}" if frame else sc.image_prompt

    # ===== 道具 props：来自视觉圣经（整篇扫描），映射 DramaClaw PropCreate =====
    if not script.props and bible.get("props"):
        props = []
        for i, p in enumerate(bible.get("props", [])[:16], start=1):
            nm = str(p.get("name") or "").strip()
            if not nm:
                continue
            props.append(Prop(
                id=f"prop_{i:03d}",
                name=nm,
                prop_type=str(p.get("prop_type") or "").strip(),
                owner=str(p.get("owner") or "").strip(),
                description=str(p.get("description") or "").strip(),
                visual_prompt=str(p.get("visual_prompt") or "").strip(),
                aliases=[str(a) for a in (p.get("aliases") or []) if str(a).strip()],
            ))
        script.props = props

    # ===== 声线 voice_profile：按名从圣经角色卡补 =====
    for ch in script.characters:
        if not ch.voice_profile:
            b = sheet.get(ch.name) or {}
            vp = b.get("voice")
            if isinstance(vp, dict):
                ch.voice_profile = {k: str(v) for k, v in vp.items() if str(v).strip()}
    return script



def merge_chapter_result(
    existing_characters: list[Character],
    new_characters: list[Character],
    new_scenes: list[Scene],
) -> tuple[list[Character], list[Scene]]:
    """将新章节的角色和场景合并到已有角色表中。

    按角色名称（去除首尾空白后）匹配已有角色：
    - 名称匹配 → 复用已有角色的 ID，避免跨章 ID 冲突
    - 新角色 → 分配全局唯一 ID（char_NNN 递增）
    - 自动更新场景中 characters_present 和 dialogue.speaker 的 ID 引用

    Args:
        existing_characters: 前面章节已累积的角色列表
        new_characters: 当前章节 LLM 返回的新角色列表（ID 可能和已有角色冲突）
        new_scenes: 当前章节的场景列表

    Returns:
        (合并后的全部角色列表, 更新了 ID 引用的场景列表)
    """
    # 1. 建立已有角色 name → id 映射
    name_to_id: dict[str, str] = {}
    for c in existing_characters:
        key = c.name.strip()
        name_to_id[key] = c.id

    # 2. 计算下一个可用 ID 编号
    max_num = 0
    for c in existing_characters:
        m = re.match(r"char_(\d+)", c.id)
        if m:
            max_num = max(max_num, int(m.group(1)))
    next_num = max_num + 1

    # 3. 为当前章节的角色建立 ID 映射（旧 ID → 新 ID）
    id_map: dict[str, str] = {}
    merged_chars = list(existing_characters)

    for c in new_characters:
        name_key = c.name.strip()
        if name_key in name_to_id:
            id_map[c.id] = name_to_id[name_key]
        else:
            new_id = f"char_{next_num:03d}"
            id_map[c.id] = new_id
            name_to_id[name_key] = new_id
            next_num += 1
            c.id = new_id
            merged_chars.append(c)

    # 4. 更新新场景中的角色 ID 引用 + name→id fallback
    for scene in new_scenes:
        scene.characters_present = [
            name_to_id.get(cid, id_map.get(cid, cid)) for cid in scene.characters_present
        ]
        for elem in scene.elements:
            if elem.type == "dialogue":
                # 先按 ID 映射，失败则按角色名映射，最后保留原值
                mapped = id_map.get(elem.speaker) or name_to_id.get(elem.speaker.strip(), elem.speaker)
                elem.speaker = mapped

    # 5. 更新新增角色中 relationships 的 target 引用
    for c in merged_chars:
        for rel in c.relationships:
            rel.target = id_map.get(rel.target, rel.target)

    return merged_chars, new_scenes


def assemble_script(
    meta: Meta,
    all_characters: list[Character],
    all_scenes: list[Scene],
) -> Script:
    """将多个章节的角色和场景组装成完整剧本。

    - 角色按 id 去重
    - 场景按顺序重新编号
    - 校验 characters_present 和 dialogue speaker 引用的角色 ID 有效

    Args:
        meta: 剧本元信息
        all_characters: 所有章节的角色列表（可能重复）
        all_scenes: 所有章节的场景列表

    Returns:
        组装完成的完整 Script 对象

    Raises:
        ValueError: 场景引用了不存在的角色 ID
    """
    # 角色去重（按 id，保留首次出现）+ 构建 name→id 映射
    seen_ids: set[str] = set()
    unique_chars: list[Character] = []
    name_to_id: dict[str, str] = {}
    for char in all_characters:
        name_to_id[char.name.strip()] = char.id
        if char.id not in seen_ids:
            seen_ids.add(char.id)
            unique_chars.append(char)

    # 修复+校验角色引用：speaker 可能是人名而非 ID，用 name_to_id 自动修正
    for scene in all_scenes:
        # Fix characters_present
        fixed_present = []
        for cid in scene.characters_present:
            if cid in seen_ids:
                fixed_present.append(cid)
            elif cid.strip() in name_to_id:
                fixed_present.append(name_to_id[cid.strip()])
            else:
                fixed_present.append(cid)  # keep as-is, will raise below if invalid
        scene.characters_present = fixed_present

        for element in scene.elements:
            if element.type == "dialogue":
                speaker = element.speaker
                if speaker in seen_ids:
                    continue  # valid
                # Try name match
                name_key = speaker.strip()
                if name_key in name_to_id:
                    element.speaker = name_to_id[name_key]
                    continue
                raise ValueError(
                    f"场景 {scene.scene_number} 的对话引用了不存在的角色: {speaker}"
                )

    # 校验 characters_present 引用
    for scene in all_scenes:
        for char_id in scene.characters_present:
            if char_id not in seen_ids:
                raise ValueError(
                    f"场景 {scene.scene_number} 引用了不存在的角色: {char_id}"
                )

    # 重新编号场景
    for i, scene in enumerate(all_scenes, start=1):
        scene.scene_number = i

    return Script(
        meta=meta,
        characters=unique_chars,
        scenes=all_scenes,
    )


def to_yaml(script: Script) -> str:
    """将 Script 对象序列化为 YAML 字符串。

    Args:
        script: Script 对象

    Returns:
        格式化的 YAML 字符串
    """
    return yaml.dump(
        script.model_dump(exclude_none=True),
        allow_unicode=True,
        default_flow_style=False,
        sort_keys=False,
        indent=2,
    )
