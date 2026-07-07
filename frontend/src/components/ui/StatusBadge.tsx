import type { JobStatus } from '../../types/api'

type StatusBadgeProps = {
  status: JobStatus
}

const statusConfig: Record<JobStatus, { label: string; className: string }> = {
  processing: {
    label: '処理中',
    className: 'bg-yellow-100 text-yellow-800 border-yellow-200',
  },
  incomplete: {
    label: '情報不足',
    className: 'bg-orange-100 text-orange-800 border-orange-200',
  },
  ready: {
    label: '完了',
    className: 'bg-green-100 text-green-800 border-green-200',
  },
  failed: {
    label: 'エラー',
    className: 'bg-red-100 text-red-800 border-red-200',
  },
}

export function StatusBadge({ status }: StatusBadgeProps) {
  const config = statusConfig[status]

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${config.className}`}
    >
      {status === 'processing' && (
        <span className="h-2 w-2 animate-spin rounded-full border border-current border-t-transparent" />
      )}
      {config.label}
    </span>
  )
}
