type FreeeLine = {
  transaction_date?: string
  receipt_id?: number | null
  expense_application_lines?: Array<{
    description?: string
    amount?: number
  }>
}

type Props = {
  details: Record<string, unknown>
}

const statusLabels: Record<string, string> = {
  draft: '下書き',
  in_progress: '申請中',
  approved: '承認済み',
  rejected: '却下',
  feedback: '差戻し',
}

export function FreeeDetailsCard({ details }: Props) {
  const id = details.id as number | undefined
  const title = details.title as string | undefined
  const issueDate = details.issue_date as string | undefined
  const status = details.status as string | undefined
  const totalAmount = details.total_amount as number | undefined
  const applicationNumber = details.application_number as string | undefined
  const purchaseLines = (details.purchase_lines ?? []) as FreeeLine[]

  return (
    <div className="mt-4 rounded-lg border border-blue-200 bg-blue-50 p-4">
      <h3 className="mb-2 text-sm font-semibold text-blue-900">
        Freee 登録内容 (審査員向け確認用)
      </h3>
      <dl className="space-y-1 text-xs text-blue-900">
        {applicationNumber && (
          <div className="flex">
            <dt className="w-32 text-blue-700">申請番号</dt>
            <dd className="font-medium">{applicationNumber}</dd>
          </div>
        )}
        {id && (
          <div className="flex">
            <dt className="w-32 text-blue-700">Freee 内部ID</dt>
            <dd className="font-medium">{id}</dd>
          </div>
        )}
        {title && (
          <div className="flex">
            <dt className="w-32 text-blue-700">タイトル</dt>
            <dd className="font-medium">{title}</dd>
          </div>
        )}
        {issueDate && (
          <div className="flex">
            <dt className="w-32 text-blue-700">申請日</dt>
            <dd className="font-medium">{issueDate}</dd>
          </div>
        )}
        {status && (
          <div className="flex">
            <dt className="w-32 text-blue-700">ステータス</dt>
            <dd className="font-medium">{statusLabels[status] ?? status}</dd>
          </div>
        )}
        {typeof totalAmount === 'number' && (
          <div className="flex">
            <dt className="w-32 text-blue-700">合計金額</dt>
            <dd className="font-medium">¥{totalAmount.toLocaleString()}</dd>
          </div>
        )}
      </dl>

      {purchaseLines.length > 0 && (
        <div className="mt-3">
          <p className="mb-1 text-xs font-semibold text-blue-900">明細</p>
          <ul className="space-y-2">
            {purchaseLines.map((line, i) => (
              <li
                key={i}
                className="rounded border border-blue-200 bg-white p-2 text-xs"
              >
                <div className="flex justify-between text-blue-700">
                  <span>発生日: {line.transaction_date}</span>
                  {typeof line.receipt_id === 'number' && (
                    <a
                      href={`/api/freee/receipt/${line.receipt_id}`}
                      target="_blank"
                      rel="noreferrer"
                      className="text-blue-600 underline"
                    >
                      添付領収書を表示
                    </a>
                  )}
                </div>
                {line.expense_application_lines?.map((eal, j) => (
                  <div key={j} className="mt-1 flex justify-between">
                    <span className="text-gray-700">
                      {eal.description ?? '(内容未指定)'}
                    </span>
                    <span className="font-medium">
                      ¥{eal.amount?.toLocaleString() ?? 0}
                    </span>
                  </div>
                ))}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
