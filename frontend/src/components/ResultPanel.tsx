import { useState, useEffect } from 'react'
import yaml from 'js-yaml'
import type { Script } from '../types'
import YAMLPreview, { cleanForYaml } from './YAMLPreview'
import ScriptPreview from './ScriptPreview'
import SceneCards from './SceneCards'
import { toFountain } from '../utils/fountain'
import { produceBatch, produceEnqueue, produceStatus, type ProduceJob } from '../api'

interface Props { script: Script; onSave?: (script: Script) => void }

type Tab = 'yaml' | 'characters' | 'stats' | 'script' | 'cards' | 'assets' | 'produce'

export default function ResultPanel({ script: initialScript, onSave }: Props) {
  const [tab, setTab] = useState<Tab>('script')
  const [script, setScript] = useState<Script>(initialScript)

  useEffect(() => { setScript(initialScript) }, [initialScript])

  const tabs: { key: Tab; label: string }[] = [
    { key: 'script', label: '剧本预览' },
    { key: 'cards', label: '场景卡片' },
    { key: 'characters', label: '角色表' },
    { key: 'assets', label: '出图素材' },
    { key: 'produce', label: '🎬 出图' },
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
      {tab === 'produce' && <ProductionQueue script={script} />}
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

function ProductionQueue({ script }: { script: Script }) {
  const [projectId, setProjectId] = useState(localStorage.getItem('drama_project_id') || '')
  const [jobs, setJobs] = useState<ProduceJob[]>([])
  const [pending, setPending] = useState(0)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const chars = (script.characters || []).map((c) => c.name).filter(Boolean)

  const refresh = async () => {
    try { const d = await produceStatus(); setJobs(d.jobs || []); setPending(d.pending || 0) } catch { /* ignore */ }
  }
  useEffect(() => { refresh(); const t = setInterval(refresh, 3000); return () => clearInterval(t) }, [])

  const savePid = (v: string) => { setProjectId(v); localStorage.setItem('drama_project_id', v) }

  const doBatch = async () => {
    if (!projectId) { setMsg('请先填 DramaClaw 项目ID'); return }
    if (!chars.length) { setMsg('无角色可出图'); return }
    setBusy(true)
    try {
      const r = await produceBatch(projectId, chars, false)
      setMsg(`已入队 ${r.count} 个肖像任务，正在串行生成…`)
      await refresh()
    } catch (e: any) { setMsg('失败: ' + (e?.message || e)) } finally { setBusy(false) }
  }

  const doOne = async (name: string, kind: string) => {
    if (!projectId) { setMsg('请先填 DramaClaw 项目ID'); return }
    setBusy(true)
    try { await produceEnqueue(projectId, kind, name); setMsg(`已入队：${name} (${kind === 'portrait' ? '肖像' : '造型图'})`); await refresh() }
    catch (e: any) { setMsg('失败: ' + (e?.message || e)) } finally { setBusy(false) }
  }

  const badge = (s: string) =>
    s === 'done' ? 'bg-emerald-100 text-emerald-700' : s === 'failed' ? 'bg-red-100 text-red-700'
    : s === 'running' ? 'bg-amber-100 text-amber-700' : 'bg-border/60 text-warm-gray'

  return (
    <div className="space-y-4 text-sm">
      <section>
        <h3 className="font-serif font-bold text-ink mb-1">出图自动化（串行队列）</h3>
        <p className="text-xs text-warm-gray">统一一键出图，或逐张提交，都会进入队列<b>一次只跑一个</b>，不会再因并发点两次而报错。</p>
        <div className="flex items-center gap-2 mt-2">
          <input value={projectId} onChange={(e) => savePid(e.target.value)} placeholder="DramaClaw 项目ID (如 01M9Z…)"
            className="flex-1 text-xs px-2 py-1.5 border border-border rounded-lg focus:outline-none focus:border-warm-gray" />
        </div>
        <div className="flex items-center gap-2 mt-2">
          <button onClick={doBatch} disabled={busy || !chars.length}
            className="text-xs px-3 py-1.5 bg-ink text-white rounded-lg disabled:opacity-40 hover:opacity-90">🎬 一键出图全部角色 ({chars.length})</button>
          <button onClick={refresh} className="text-xs px-3 py-1.5 border border-border rounded-lg text-warm-gray hover:text-ink">刷新</button>
          {pending > 0 && <span className="text-[11px] text-amber-700">队列中 {pending}…</span>}
        </div>
        {msg && <div className="text-[11px] text-warm-gray mt-2">{msg}</div>}
      </section>

      {chars.length > 0 && (
        <section>
          <h4 className="text-xs font-bold text-warm-gray mb-1">逐张提交</h4>
          <div className="flex flex-wrap gap-1.5">
            {chars.map((n) => (
              <div key={n} className="flex items-center gap-1 text-[11px] border border-border rounded-lg overflow-hidden">
                <span className="px-2 py-1 text-ink">{n}</span>
                <button onClick={() => doOne(n, 'portrait')} disabled={busy} className="px-1.5 py-1 bg-soft-amber/60 hover:bg-soft-amber">肖像</button>
                <button onClick={() => doOne(n, 'identity_portrait')} disabled={busy} className="px-1.5 py-1 bg-soft-amber/30 hover:bg-soft-amber">造型</button>
              </div>
            ))}
          </div>
        </section>
      )}

      <section>
        <h4 className="text-xs font-bold text-warm-gray mb-2">任务队列 ({jobs.length})</h4>
        {jobs.length === 0 ? <div className="text-xs text-warm-gray-light">暂无任务</div> : (
          <div className="space-y-1.5">
            {jobs.map((j) => (
              <div key={j.id} className="flex items-center gap-2 text-xs p-2 bg-soft-amber/20 rounded-lg">
                <span className={`px-1.5 py-0.5 rounded text-[10px] ${badge(j.status)}`}>{j.status}</span>
                <span className="text-ink">{j.target}</span>
                <span className="text-warm-gray-light text-[10px]">{j.kind === 'portrait' ? '肖像' : j.kind === 'identity_portrait' ? '造型图' : j.kind}</span>
                <div className="flex-1" />
                {j.result_url && <a href={j.result_url} target="_blank" rel="noreferrer" className="text-ink underline text-[11px] shrink-0">查看图</a>}
                {j.result_url && <img src={j.result_url} alt="" className="w-8 h-8 object-cover rounded border border-border shrink-0" />}
                {j.error && <span className="text-red-600 text-[10px] max-w-[180px] truncate" title={j.error}>{j.error}</span>}
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  )
}
