import type { Ticket } from '../types/ticket'

export function PriorityBadge({ priority }: { priority: Ticket['priority'] }) {
  return <span className={`queue-priority ${priority.toLowerCase()}`} title={`優先級：${priority}`}><i aria-hidden="true" />{priority}</span>
}

export function StatusBadge({ status }: { status: Ticket['status'] }) {
  return <span className={`workspace-status ${status.toLowerCase()}`}>{status === 'Open' ? '待處理' : '已結案'}</span>
}
