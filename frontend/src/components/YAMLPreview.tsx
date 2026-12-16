import { useMemo } from 'react'
import yaml from 'js-yaml'
import type { Script } from '../types'

interface Props {
  script: Script
}

/** 生成用于预览/导出的 YAML 对象：包含全部漫剧出图字段(画风/角色外观/声线/场景与每镜提示词/道具)。 */
export function cleanForYaml(script: Script): Record<string, unknown> {
  const m = script.meta
  return {
    meta: {
      title: m.title,
      original_work: m.original_work,
      original_author: m.original_author,
      ...(m.adapter ? { adapter: m.adapter } : {}),
      ...(m.version && m.version !== '1.0' ? { version: m.version } : {}),
      ...(m.genre ? { genre: m.genre } : {}),
      ...(m.style ? { style: m.style } : {}),
      ...(m.aspect_ratio && m.aspect_ratio !== '16:9' ? { aspect_ratio: m.aspect_ratio } : {}),
      ...(m.visual_style_prompt ? { visual_style_prompt: m.visual_style_prompt } : {}),
      ...(m.negative_prompt ? { negative_prompt: m.negative_prompt } : {}),
    },
    characters: script.characters.map((c) => ({
      id: c.id,
      name: c.name,
      role: c.role,
      description: c.description,
      ...(c.traits && c.traits.length ? { traits: c.traits } : {}),
      ...(c.relationships && c.relationships.length
        ? { relationships: c.relationships.map((r) => ({ target: r.target, relation: r.relation })) }
        : {}),
      ...(c.appearance && Object.keys(c.appearance).length ? { appearance: c.appearance } : {}),
      ...(c.visual_tags ? { visual_tags: c.visual_tags } : {}),
      ...(c.image_prompt ? { image_prompt: c.image_prompt } : {}),
      ...(c.voice_profile && Object.keys(c.voice_profile).length ? { voice_profile: c.voice_profile } : {}),
    })),
    scenes: script.scenes.map((s) => ({
      scene_number: s.scene_number,
      location: {
        name: s.location.name,
        time: s.location.time,
        ...(s.location.description ? { description: s.location.description } : {}),
      },
      ...(s.characters_present && s.characters_present.length ? { characters_present: s.characters_present } : {}),
      elements: s.elements.map((el) => {
        if (el.type === 'action') return { type: 'action', content: el.content, ...(el.visual_prompt ? { visual_prompt: el.visual_prompt } : {}) }
        if (el.type === 'transition') return { type: 'transition', content: el.content }
        return {
          type: 'dialogue',
          speaker: el.speaker,
          lines: el.lines,
          ...(el.emotion ? { emotion: el.emotion } : {}),
          ...(el.notes ? { notes: el.notes } : {}),
          ...(el.visual_prompt ? { visual_prompt: el.visual_prompt } : {}),
        }
      }),
      ...(s.camera ? { camera: s.camera } : {}),
      ...(s.lighting ? { lighting: s.lighting } : {}),
      ...(s.mood ? { mood: s.mood } : {}),
      ...(s.image_prompt ? { image_prompt: s.image_prompt } : {}),
    })),
    ...(script.props && script.props.length
      ? { props: script.props.map((p) => ({
          id: p.id, name: p.name, prop_type: p.prop_type, owner: p.owner,
          description: p.description, ...(p.visual_prompt ? { visual_prompt: p.visual_prompt } : {}),
          ...(p.aliases && p.aliases.length ? { aliases: p.aliases } : {}),
        })) }
      : {}),
  }
}

export default function YAMLPreview({ script }: Props) {
  const yamlString = useMemo(() => {
    const cleaned = cleanForYaml(script)
    return yaml.dump(cleaned, {
      indent: 2,
      lineWidth: -1,
      noRefs: true,
      sortKeys: false,
    })
  }, [script])

  return (
    <div className="relative">
      <div className="flex items-center justify-between mb-2">
        <h4 className="text-sm font-medium text-gray-600">剧本 YAML 内容</h4>
        <button
          onClick={() => navigator.clipboard.writeText(yamlString)}
          className="text-xs text-indigo-600 hover:text-indigo-800 transition-colors"
        >
          📋 复制到剪贴板
        </button>
      </div>
      <pre
        className="bg-gray-900 text-green-400 p-4 rounded-lg text-xs overflow-auto max-h-[500px]
                      font-mono leading-relaxed"
      >
        {yamlString}
      </pre>
    </div>
  )
}
