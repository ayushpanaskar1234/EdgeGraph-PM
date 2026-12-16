import type { ReactNode } from 'react'

export default function EmptyState({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return <div className="workspace-empty" role="status"><span className="workspace-empty-icon" aria-hidden="true">⌁</span><div><strong>{title}</strong><p>{children}</p>{action && <div className="mt-3">{action}</div>}</div></div>
}
