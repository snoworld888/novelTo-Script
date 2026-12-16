"""Pydantic 数据模型 — 剧本 YAML Schema 与 API 请求/响应"""

from pydantic import BaseModel, Field
from typing import Literal


# ====== 剧本 YAML Schema ======

class Relationship(BaseModel):
    target: str = Field(..., description="关联角色的 ID")
    relation: str = Field(..., description="关系描述，如'朋友'、'父子'")


class Prop(BaseModel):
    """漫剧道具（对接 DramaClaw PropCreate）"""
    id: str = Field(default="", description="道具ID，如 prop_001")
    name: str = Field(..., description="道具名称")
    prop_type: str = Field(default="", description="类型，如 武器/丹药/法器/日常")
    owner: str = Field(default="", description="归属角色名或ID")
    description: str = Field(default="", description="外观与用途描述")
    visual_prompt: str = Field(default="", description="道具定妆出图提示词(英文SD标签)")
    aliases: list[str] = Field(default_factory=list, description="别名")


class Character(BaseModel):
    id: str = Field(..., description="角色唯一标识，如 char_001")
    name: str = Field(..., description="角色姓名")
    role: Literal["主角", "配角", "龙套"] = Field(..., description="角色定位")
    description: str = Field(..., description="身份背景描述")
    traits: list[str] = Field(default_factory=list, description="性格标签")
    relationships: list[Relationship] = Field(
        default_factory=list, description="与其他角色的关系"
    )
    # ===== 出图（漫剧）用：统一的人物外观 =====
    appearance: dict = Field(default_factory=dict, description="固定外观卡: face/hair/eyes/build/costume/palette 等")
    image_prompt: str = Field(default="", description="角色定妆提示词(英文SD标签)")
    visual_tags: str = Field(default="", description="简短外观关键词, 每个分镜复用以保证一致")
    # ===== 声线（对接 DramaClaw voice-design）=====
    voice_profile: dict = Field(default_factory=dict, description="声线描述: gender/age_group/timbre/pace/tone/language")


class Meta(BaseModel):
    title: str = Field(..., description="剧本标题")
    original_work: str = Field(..., description="原著小说名")
    original_author: str = Field(..., description="原著作者")
    adapter: str = Field(default="", description="改编者")
    version: str = Field(default="1.0", description="版本号")
    # ===== 出图（漫剧）用：全篇统一的视觉基调 =====
    genre: str = Field(default="", description="判定题材, 如 仙侠/玄幻/都市/科幻")
    style: str = Field(default="", description="画风, 如 国风厚涂/赛璐璐动漫")
    visual_style_prompt: str = Field(default="", description="全局英文SD画风标签(所有分镜复用)")
    negative_prompt: str = Field(default="", description="全局负面词(禁文字/水印/多余手指等)")
    aspect_ratio: str = Field(default="16:9", description="画面宽高比")


class Location(BaseModel):
    name: str = Field(..., description="场景地点名称")
    time: str = Field(..., description="时间，如'白天'、'夜晚'、'清晨'")
    description: str = Field(default="", description="环境描述")


class ActionElement(BaseModel):
    type: Literal["action"] = "action"
    content: str = Field(..., description="动作/舞台指示内容")
    visual_prompt: str = Field(default="", description="该动作定格的出图提示词(英文SD标签)")


class DialogueElement(BaseModel):
    type: Literal["dialogue"] = "dialogue"
    speaker: str = Field(..., description="说话角色的 ID")
    lines: list[str] = Field(..., description="台词列表")
    emotion: str = Field(default="", description="情绪/语气")
    notes: str = Field(default="", description="表演备注")
    visual_prompt: str = Field(default="", description="该对白画面的出图提示词(说话人特写等)")


class TransitionElement(BaseModel):
    type: Literal["transition"] = "transition"
    content: str = Field(..., description="转场描述，如'淡出至黑场'")


SceneElement = ActionElement | DialogueElement | TransitionElement


class Scene(BaseModel):
    scene_number: int = Field(..., description="场景编号")
    location: Location = Field(..., description="场景地点信息")
    characters_present: list[str] = Field(
        default_factory=list, description="本场景中出现的角色 ID 列表"
    )
    elements: list[SceneElement] = Field(
        default_factory=list, description="按时间顺序排列的场景元素"
    )
    # ===== 出图（漫剧）用：分镜视觉参数 =====
    camera: str = Field(default="", description="景别/机位, 如 中景/特写/俯视")
    lighting: str = Field(default="", description="光线, 如 逆光/暖黄灯笼光")
    mood: str = Field(default="", description="氛围/情绪基调")
    image_prompt: str = Field(default="", description="本场景主画面的出图提示词(英文SD标签, 含角色visual_tags)")

    elements: list[SceneElement] = Field(
        default_factory=list, description="按时间顺序排列的场景元素"
    )


class Script(BaseModel):
    """完整剧本"""
    meta: Meta = Field(..., description="剧本元信息")
    characters: list[Character] = Field(..., description="角色表")
    scenes: list[Scene] = Field(default_factory=list, description="场景列表")
    props: list[Prop] = Field(default_factory=list, description="道具表（对接 DramaClaw props）")


# ====== API 请求/响应 ======

class ConvertRequest(BaseModel):
    text: str = Field(..., min_length=1, description="小说全文文本")
    outline: dict | None = Field(default=None, description="用户编辑后的大纲，用于指导生成")
    chapter_indices: list[int] | None = Field(default=None, description="要转换的章节索引，null 表示全部")


class ConvertResponse(BaseModel):
    task_id: str | None = Field(default=None, description="任务 ID，用于轮询进度")
    status: Literal["pending", "processing", "completed", "error"] = Field(
        ..., description="转换状态"
    )
    progress: int = Field(default=0, ge=0, le=100, description="进度百分比")
    chapters: list[str] = Field(
        default_factory=list, description="已识别的章节标题列表"
    )
    batch_total: int | None = Field(default=None, description="总批次数量，用于显示 X/Y 批")
    batch_done: int | None = Field(default=None, description="已完成的批次数量")
    script: Script | None = Field(default=None, description="转换完成的剧本")
    error: str | None = Field(default=None, description="错误信息")


# ====== AI 协作修改 ======

class RevisionRequest(BaseModel):
    script: dict = Field(..., description="当前完整剧本 JSON")
    instruction: str = Field(..., min_length=1, description="用户修改指令")


class RevisionResponse(BaseModel):
    modified_script: dict = Field(..., description="修改后的完整剧本 JSON")
    message: str = Field(..., description="AI 对修改的说明")
    changes_summary: list[str] = Field(default_factory=list, description="变更摘要列表")
