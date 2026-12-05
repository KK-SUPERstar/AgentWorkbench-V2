import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../../api/endpoints'
import { useCanvasStore } from '../../stores/canvas'
import { useT } from '../../lib/i18n'
import type { CanvasDocument } from './canvas-types'
import { CodeGraphView } from './CodeGraphView'
import { MindMapView } from './MindMapView'

const EMPTY_COLLAPSED: string[] = []

interface SearchItem {
  id: string
  kind: string
  label: string
  path: string
  start_line: number | null
}

export function CanvasPanel({ sessionId }: { sessionId: string }) {
  const t = useT()
  const queryClient = useQueryClient()
  const activeCanvasId = useCanvasStore((s) => s.activeCanvasBySession[sessionId])
  const setActiveCanvas = useCanvasStore((s) => s.setActiveCanvas)
  const collapsedIds = useCanvasStore((s) =>
    activeCanvasId ? s.collapsedIds[activeCanvasId] : undefined
  )
  const collapsed = collapsedIds ?? EMPTY_COLLAPSED
  const setSelected = useCanvasStore((s) => s.setSelectedNode)
  const [query, setQuery] = useState('')

  const documents = useQuery({
    queryKey: ['canvas', sessionId, 'documents'],
    queryFn: () => api.canvasDocuments(sessionId).then((r) => r.items as unknown as CanvasDocument[]),
    enabled: Boolean(sessionId),
  })

  const document = useQuery({
    queryKey: ['canvas', sessionId, 'document', activeCanvasId],
    queryFn: () => api.canvasDocument(sessionId, activeCanvasId as string),
    enabled: Boolean(sessionId && activeCanvasId),
  })

  const index = useQuery({
    queryKey: ['canvas', sessionId, 'index'],
    queryFn: () => api.canvasIndex(sessionId),
    enabled: Boolean(sessionId),
  })

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ['canvas', sessionId] })
  }

  const rebuildIndex = async () => {
    await api.canvasRequestIndex(sessionId, true)
    await refresh()
  }

  const removeDocument = async () => {
    if (!activeCanvasId) return
    await api.canvasDeleteDocument(sessionId, activeCanvasId)
    setActiveCanvas(sessionId, null)
    await refresh()
  }

  const saveView = async () => {
    if (!activeCanvasId || !document.data) return
    const view = (document.data as unknown as CanvasDocument).view
    await api.canvasPatchView(sessionId, activeCanvasId, {
      request_id: `ui-view-${Date.now()}`,
      expected_view_revision: view?.view_revision ?? 1,
      collapsed_ids: collapsed,
    })
    await refresh()
  }

  const createDocument = async (kind: 'structure' | 'dependency' | 'mindmap') => {
    const created = await api.canvasCreateDocument(sessionId, {
      request_id: `ui-create-${Date.now()}`,
      kind,
      title: kind === 'mindmap' ? '业务思维导图' : '代码图谱',
    })
    const id = (created as { id?: string }).id
    if (id) setActiveCanvas(sessionId, id)
    await refresh()
  }

  const indexData = index.data as { state?: string; active_generation_id?: string } | undefined
  const active = document.data as CanvasDocument | undefined

  // P0-05 真实搜索（后端符号子串匹配；防抖 300ms；手动操作不启动模型）
  const search = useQuery({
    queryKey: ['canvas', sessionId, 'search', query],
    queryFn: () => api.canvasSearch(sessionId, query).then((r) => r.results as SearchItem[]),
    enabled: query.trim().length >= 2,
    refetchInterval: false,
  })

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-border px-2 py-1.5">
        <select
          aria-label="画布"
          className="min-w-0 flex-1 rounded-md border border-border bg-surface-2 px-2 py-1 text-[11px]"
          value={activeCanvasId ?? ''}
          onChange={(event) => setActiveCanvas(sessionId, event.target.value || null)}
        >
          <option value="">{t('canvas.noDocument')}</option>
          {(documents.data ?? []).map((item) => (
            <option key={item.id} value={item.id}>
              {item.title}（{item.kind} · r{item.revision}）
            </option>
          ))}
        </select>
        <button
          type="button"
          aria-label="新建结构图"
          className="rounded-md border border-border px-2 py-1 text-[11px] hover:bg-surface-2"
          onClick={() => void createDocument('structure')}
        >
          结构图
        </button>
        <button
          type="button"
          aria-label="新建思维导图"
          className="rounded-md border border-border px-2 py-1 text-[11px] hover:bg-surface-2"
          onClick={() => void createDocument('mindmap')}
        >
          思维导图
        </button>
        <button
          type="button"
          aria-label="删除当前画布"
          className="rounded-md border border-border px-2 py-1 text-[11px] hover:bg-surface-2"
          onClick={() => void removeDocument()}
        >
          删除
        </button>
        <button
          type="button"
          aria-label="保存视图"
          className="rounded-md border border-border px-2 py-1 text-[11px] hover:bg-surface-2"
          onClick={() => void saveView()}
        >
          保存视图
        </button>
        <button
          type="button"
          aria-label="刷新画布"
          className="rounded-md border border-border px-2 py-1 text-[11px] hover:bg-surface-2"
          onClick={refresh}
        >
          ↻
        </button>
      </div>

      <div className="shrink-0 px-2 py-1 text-[10px] text-fg-subtle" role="status">
        索引：{indexData?.state ?? '—'}（{indexData?.active_generation_id ?? '无'}）
        <button
          type="button"
          className="ml-2 text-[10px] text-accent hover:underline"
          onClick={() => void rebuildIndex()}
        >
          重建索引
        </button>
        {query ? (
          <span className="ml-2">
            搜索：{query}{' '}
            <button type="button" className="text-[10px] text-accent hover:underline" onClick={() => setQuery('')}>
              清除
            </button>
          </span>
        ) : null}
      </div>
      <input
        aria-label="搜索节点"
        className="shrink-0 border-b border-border bg-surface px-2 py-1 text-[11px]"
        placeholder="搜索符号/文件"
        value={query}
        onChange={(event) => setQuery(event.target.value)}
      />
      {search.isLoading ? (
        <div className="shrink-0 px-2 py-1 text-[10px] text-fg-subtle">搜索中…</div>
      ) : search.data ? (
        <div className="shrink-0 max-h-32 overflow-auto border-b border-border px-2 py-1 text-[10px]">
          {search.data.length === 0 ? (
            <div className="text-fg-subtle">无匹配结果</div>
          ) : (
            search.data.map((item) => {
              const known = (active?.graph?.nodes ?? []).some((n) => n.id === item.id)
              return (
                <button
                  key={item.id}
                  type="button"
                  className="block w-full truncate text-left text-accent hover:underline"
                  title={item.path}
                  onClick={() => known && setSelected(item.id)}
                >
                  {item.kind}：{item.label}
                </button>
              )
            })
          )}
        </div>
      ) : null}

      {!activeCanvasId ? (
        <div className="flex h-full items-center justify-center px-4 text-center text-[11px] text-fg-muted">
          {t('canvas.emptyHint')}
        </div>
      ) : active && active.status === 'failed' ? (
        <div className="px-3 py-3 text-[11px] text-danger">{t('canvas.failed')}</div>
      ) : active && active.graph ? (
        active.kind === 'mindmap' ? (
          <MindMapView sessionId={sessionId} document={active} />
        ) : (
          <CodeGraphView sessionId={sessionId} document={active} />
        )
      ) : (
        <div className="flex h-full items-center justify-center text-[11px] text-fg-muted">
          {t('canvas.loading')}
        </div>
      )}
      <span className="hidden">{collapsed.length}</span>
    </div>
  )
}