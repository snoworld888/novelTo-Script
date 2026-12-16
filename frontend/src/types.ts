// ====== 剧本 YAML Schema 类型 ======

export interface Relationship {
  target: string
  relation: string
}

export interface Character {
  id: string
  name: string
  role: '主角' | '配角' | '龙套'
  description: string
  traits: string[]
  relationships: Relationship[]
  appearance?: Record<string, string>
  image_prompt?: string
  visual_tags?: string
  voice_profile?: Record<string, string>
}

export interface Prop {
  id: string
  name: string
  prop_type: string
  owner: string
  description: string
  visual_prompt: string
  aliases: string[]
}

export interface Location {
  name: string
  time: string
  description: string
}

export type SceneElement =
  | { type: 'action'; content: string; visual_prompt?: string }
  | { type: 'dialogue'; speaker: string; lines: string[]; emotion: string; notes: string; visual_prompt?: string }
  | { type: 'transition'; content: string }

export interface Scene {
  scene_number: number
  location: Location
  characters_present: string[]
  elements: SceneElement[]
  camera?: string
  lighting?: string
  mood?: string
  image_prompt?: string
}

export interface Meta {
  title: string
  original_work: string
  original_author: string
  adapter: string
  version: string
  genre?: string
  style?: string
  visual_style_prompt?: string
  negative_prompt?: string
  aspect_ratio?: string
}

export interface Script {
  meta: Meta
  characters: Character[]
  scenes: Scene[]
  props?: Prop[]
}

// ====== API 类型 ======

export interface ConvertResponse {
  task_id: string | null
  status: 'pending' | 'processing' | 'completed' | 'error'
  progress: number
  chapters: string[]
  batch_total?: number | null
  batch_done?: number | null
  script: Script | null
  error: string | null
}

// ====== AI 协作修改 ======

export interface RevisionResponse {
  modified_script: Script
  message: string
  changes_summary: string[]
}

// ====== 大纲分析 ======

export interface OutlineScene {
  scene_number: number
  location_name: string
  time: string
  summary: string
  key_dialogue_preview?: string
  characters_involved: string[]
}

export interface ChapterOutline {
  chapter_title: string
  scenes: OutlineScene[]
}

export interface CharacterPreview {
  name: string
  role_guess: string
  brief_intro: string
  first_appearance_scene: number
}

export interface OutlineResponse {
  chapter_outlines: ChapterOutline[]
  character_preview: CharacterPreview[]
  total_scenes: number
  analysis_notes: string
  chapter_titles: string[]
}

// ====== 章节检测 ======

export interface ChapterInfo {
  index: number
  title: string
  length: number
}

export interface ChaptersResponse {
  chapters: ChapterInfo[]
  total_chapters: number
  total_chars: number
}
