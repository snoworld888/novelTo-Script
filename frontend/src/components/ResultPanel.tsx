import { useState, useEffect } from 'react'
import yaml from 'js-yaml'
import type { Script } from '../types'
import YAMLPreview, { cleanForYaml } from './YAMLPreview'
import ScriptPreview from './ScriptPreview'
import SceneCards from './SceneCards'
import { toFountain } from '../utils/fountain'

interface Props { script: Script; onSave?: (script: Script) => void }

type Tab = 'yaml' | 'characters' | 'stats' | 'script' | 'cards' | 'assets'

export default function ResultPanel({ script: initialScript, onSave }: Props) {
  const [tab, setTab] = useState<Tab>('script')
  const [script, setScript] = useState<Script>(initialScript)

  useEffect(() => { setScript(initialScript) }, [initialScript])

  const tabs: { key: Tab; label: string }[] = [
    { key: 'script', label: '剧本预览' },
    { key: 'cards', label: '场景卡片' },
    { key: 'characters', label: '角色表' },
    { key: 'assets', label: '出图素材' },
    { key: 'stats', label: '统计' },
    { key: 'yaml', label: 'YAML' },
  ]

  const handleScriptUpdate = (updated: Script) => { setScript(updated); onSave?.(updated) }
  const handleReorder = (scenes: Script['scenes']) => { const u = { ...script, scenes }; setScript(u); onSave?.(u) }

  const handleFountainDownload = () => {
    const text = toFountain(script)
    const blob = new Blob([text], { type: 'text/plain;charset=utf-8' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob); a.download = `${script.meta.title || 'script'}.fountain`
    a.click()
  }

  const handleYamlDownload = () => {
    const yamlString = yaml.dump(cleanForYaml(script), { indent: 2, lineWidth: -1, noRefs: true, sortKeys: false })
    const blob = new Blob([yamlString], { type: 'text/yaml;charset=utf-8' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob); a.download = `${script.meta.title || 'script'}.yaml`
    a.click()
  }

  const dialogueCount = script.scenes.flatMap((s) => s.elements).filter((e) => e.type === 'dialogue').length

  return (
    <div className="card-warm p-6 mt-6">
      <div className="flex items-center justify-between mb-4">
        <h2 className="font-serif text-lg font-bold text-ink">转换结果</h2>
        <div className="flex items-center gap-2">
          <button onClick={handleFountainDownload} className="text-xs px-2.5 py-1.5 border border-border rounded-lg text-warm-gray hover:text-ink hover:border-warm-gray-light transition-colors">Fountain</button>
          <button onClick={handleYamlDownload} className="text-xs px-2.5 py-1.5 border border-border rounded-lg text-warm-gray hover:text-ink hover:border-warm-gray-light transition-colors">下载 YAML</button>
        </div>
      </div>

      <div className="flex gap-1 border-b border-border mb-4 overflow-x-auto">
        {tabs.map(({ key, label }) => (
          <button key={key} onClick={() => setTab(key)}
            className={`px-3 py-2 text-xs whitespace-nowrap transition-colors border-b-2 -mb-px ${tab === key ? 'border-ink text-ink font-medium' : 'border-transparent text-warm-gray-light hover:text-ink'}`}>{label}</button>
        ))}
      </div>

      {tab === 'yaml' && <YAMLPreview script={script} />}

      {tab === 'characters' && (
        <div className="grid gap-3 sm:grid-cols-2">
          {script.characters.map((c) => (
            <div key={c.id} className="p-3 bg-soft-amber/30 rounded-lg">
              <div className="flex items-center gap-2">
                <span className="font-medium text-ink text-sm">{c.name}</span>
                <span className={`text-[10px] px-1.5 py-0.5 rounded-full ${c.role === '主角' ? 'bg-ink text-white' : c.role === '配角' ? 'bg-soft-amber text-warm-gray' : 'bg-border text-warm-gray-light'}`}>{c.role}</span>
              </div>
              <p className="text-xs text-warm-gray mt-1">{c.description}</p>
              {c.traits.length > 0 && <div className="flex gap-1 mt-2 flex-wrap">{c.traits.map((t) => <span key={t} className="text-[10px] bg-border/50 text-warm-gray px-1.5 py-0.5 rounded">{t}</span>)}</div>}
            </div>
          ))}
        </div>
      )}

      {tab === 'stats' && (
        <div className="grid grid-cols-3 gap-4">
          <StatCard label="场景数" value={script.scenes.length.toString()} />
          <StatCard label="角色数" value={script.characters.length.toString()} />
          <StatCard label="对话数" value={dialogueCount.toString()} />
        </div>
      )}

      {tab === 'cards' && <SceneCards script={script} onReorder={handleReorder} />}
      {tab === 'script' && <ScriptPreview script={script} onScriptUpdate={handleScriptUpdate} />}

      {tab === 'assets' && <VisualAssets script={script} />}
    </div>
  )
}

function CopyBtn({ text }: { text: string }) {
  const [done, setDone] = useState(false)
  if (!text) return null
  return (
    <button
      onClick={() => { navigator.clipboard?.writeText(text); setDone(true); setTimeout(() => setDone(false), 1200) }}
      className="text-[10px] px-1.5 py-0.5 border border-border rounded text-warm-gray hover:text-ink shrink-0">
      {done ? '已复制' : '复制'}
    </button>
  )
}

function PromptRow({ label, text }: { label: string; text: string }) {
  if (!text) return null
  return (
    <div className="flex items-start gap-2 mt-1">
      <span className="text-[10px] text-warm-gray-light shrink-0 w-14 pt-0.5">{label}</span>
      <code className="text-[11px] text-ink/80 break-all flex-1">{text}</code>
      <CopyBtn text={text} />
    </div>
  )
}

function VisualAssets({ script }: { script: Script }) {
  const m = script.meta
  const hasStyle = !!(m.genre || m.style || m.visual_style_prompt)
  const props = script.props || []
  const chars = script.characters || []
  const scenes = script.scenes || []
  return (
    <div className="space-y-5 text-sm">
      {!hasStyle && props.length === 0 && chars.every((c) => !c.voice_profile || Object.keys(c.voice_profile).length === 0) && (
        <div className="text-amber-600 text-xs">尚未生成出图素材。可在上方点「AI 补全缺失信息」，或先完成一次转换。</div>
      )}

      {hasStyle && (
        <section>
          <h3 className="font-serif font-bold text-ink mb-1">全局画风</h3>
          <div className="text-xs text-warm-gray">题材：<b className="text-ink">{m.genre || '—'}</b> ｜ 画风：<b className="text-ink">{m.style || '—'}</b> ｜ 比例：<b className="text-ink">{m.aspect_ratio || '—'}</b></div>
          <PromptRow label="style" text={m.visual_style_prompt || ''} />
          <PromptRow label="negative" text={m.negative_prompt || ''} />
        </section>
      )}

      <section>
        <h3 className="font-serif font-bold text-ink mb-2">道具 ({props.length})</h3>
        {props.length === 0 ? <div className="text-xs text-warm-gray-light">无（点上方「AI 补全缺失信息」生成）</div> : (
          <div className="grid gap-2 sm:grid-cols-2">
            {props.map((p) => (
              <div key={p.id || p.name} className="p-3 bg-soft-amber/30 rounded-lg">
                <div className="flex items-center gap-2"><span className="font-medium text-ink text-sm">{p.name}</span>
                  {p.prop_type && <span className="text-[10px] bg-border/60 text-warm-gray px-1.5 py-0.5 rounded">{p.prop_type}</span>}
                  {p.owner && <span className="text-[10px] text-warm-gray-light">归属:{p.owner}</span>}</div>
                <p className="text-xs text-warm-gray mt-1">{p.description}</p>
                <PromptRow label="visual" text={p.visual_prompt || ''} />
              </div>
            ))}
          </div>
        )}
      </section>

      <section>
        <h3 className="font-serif font-bold text-ink mb-2">角色外观 & 声线 ({chars.length})</h3>
        <div className="grid gap-2 sm:grid-cols-2">
          {chars.map((c) => {
            const v = c.voice_profile || {}
            const voiceStr = [v.gender, v.age_group, v.timbre, v.pace, v.tone].filter(Boolean).join(' / ')
            const app = c.appearance || {}
            return (
              <div key={c.id} className="p-3 bg-soft-amber/30 rounded-lg">
                <span className="font-medium text-ink text-sm">{c.name}</span>
                {Object.keys(app).length > 0 && <div className="text-[11px] text-warm-gray mt-1">外观：{Object.entries(app).map(([k, val]) => `${k}:${val}`).join('，')}</div>}
                <PromptRow label="visual_tags" text={c.visual_tags || ''} />
                <PromptRow label="portrait" text={c.image_prompt || ''} />
                {voiceStr && <div className="text-[11px] text-warm-gray mt-1">声线：<b className="text-ink">{voiceStr}</b></div>}
              </div>
            )
          })}
        </div>
      </section>

      <section>
        <h3 className="font-serif font-bold text-ink mb-2">场景出图提示词 ({scenes.length})</h3>
        <div className="space-y-2">
          {scenes.map((s) => (
            <div key={s.scene_number} className="p-2 bg-soft-amber/20 rounded">
              <div className="text-[11px] text-warm-gray">#{s.scene_number} {s.location?.name} · {s.location?.time} {s.camera && <span className="text-warm-gray-light">｜ {s.camera}</span>}{s.lighting && <span className="text-warm-gray-light">｜ {s.lighting}</span>}</div>
              <PromptRow label="prompt" text={s.image_prompt || ''} />
            </div>
          ))}
        </div>
      </section>
    </div>
  )
}

function StatCard({ label, value }: { label: string; value: string }) {
  return <div className="text-center p-4 bg-soft-amber/40 rounded-lg"><div className="text-xl font-bold text-ink font-serif">{value}</div><div className="text-xs text-warm-gray mt-0.5">{label}</div></div>
}
