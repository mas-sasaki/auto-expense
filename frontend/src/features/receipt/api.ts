import type {
  AnalyzeReceiptResponse,
  SubmitExpenseRequest,
  SubmitExpenseResponse,
} from '../../types/api'

/**
 * 複数画像を1リクエストで送信。
 * - jobId 未指定: 新規セッション (job_id が発行される)
 * - jobId 指定: 既存セッションに追記
 */
export async function uploadReceipts(
  files: File[],
  jobId?: string,
): Promise<AnalyzeReceiptResponse> {
  const form = new FormData()
  for (const file of files) {
    form.append('files', file)
  }
  const url = jobId
    ? `/api/analyze-receipt?job_id=${encodeURIComponent(jobId)}`
    : '/api/analyze-receipt'
  const res = await fetch(url, { method: 'POST', body: form })
  if (!res.ok) throw new Error(await res.text())
  return (await res.json()) as AnalyzeReceiptResponse
}

export async function submitExpense(
  payload: SubmitExpenseRequest,
): Promise<SubmitExpenseResponse> {
  const res = await fetch('/api/submit-expense', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (!res.ok) throw new Error(await res.text())
  return (await res.json()) as SubmitExpenseResponse
}
