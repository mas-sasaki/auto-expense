import type {
  AnalyzeReceiptResponse,
  SubmitExpenseRequest,
  SubmitExpenseResponse,
} from '../../types/api'

export async function uploadReceipt(file: File): Promise<AnalyzeReceiptResponse> {
  const form = new FormData()
  form.append('file', file)
  const res = await fetch('/api/analyze-receipt', { method: 'POST', body: form })
  if (!res.ok) throw new Error(await res.text())
  return res.json() as Promise<AnalyzeReceiptResponse>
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
  return res.json() as Promise<SubmitExpenseResponse>
}
