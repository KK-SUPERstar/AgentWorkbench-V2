export function GraphToolbar({
  onRefresh,
  onExpand,
  onSearch,
}: {
  onRefresh: () => void
  onExpand: () => void
  onSearch: (query: string) => void
}) {
  return (
    <div className="flex shrink-0 items-center gap-2 border-b border-border px-2 py-1.5" role="toolbar">
      <input
        aria-label="搜索节点"
        className="min-w-0 flex-1 rounded-md border border-border bg-surface-2 px-2 py-1 text-[11px]"
        placeholder="搜索节点"
        onKeyDown={(event) => {
          if (event.key === 'Enter') onSearch(event.currentTarget.value)
        }}
      />
      <button
        type="button"
        aria-label="展开选中节点"
        className="rounded-md border border-border px-2 py-1 text-[11px] hover:bg-surface-2"
        onClick={onExpand}
      >
        展开
      </button>
      <button
        type="button"
        aria-label="刷新索引"
        className="rounded-md border border-border px-2 py-1 text-[11px] hover:bg-surface-2"
        onClick={onRefresh}
      >
        刷新索引
      </button>
    </div>
  )
}