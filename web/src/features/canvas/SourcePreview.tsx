/** 受限源码预览（规格 §11：禁止 dangerouslySetInnerHTML 渲染未转义源码）。 */
export function SourcePreview({ path, lines }: { path: string; lines: string[] }) {
  return (
    <div className="mt-1 max-h-[180px] overflow-auto rounded-md border border-border bg-surface">
      <div className="sticky top-0 border-b border-border bg-surface-2 px-2 py-1 text-[9px] text-fg-subtle">
        {path || '（无源码定位）'}
      </div>
      {lines.length === 0 ? (
        <div className="px-2 py-1.5 text-[9px] text-fg-muted">（源码不可读或版本已过期）</div>
      ) : (
        lines.map((line, index) => (
          <div key={index} className="flex gap-2 px-2 py-0.5 text-[9px] leading-4 font-mono text-fg-muted">
            <span className="w-6 shrink-0 select-none text-fg-subtle">{index + 1}</span>
            <span className="whitespace-pre-wrap break-all">{line}</span>
          </div>
        ))
      )}
    </div>
  )
}