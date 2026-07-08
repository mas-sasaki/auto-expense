export type JobStatus = 'processing' | 'incomplete' | 'ready' | 'failed'

export type FieldOption = {
  value: string
  label: string
}

export type MissingField = {
  field_key: string
  label: string
  type: 'text' | 'select' | 'date' | 'number'
  options?: FieldOption[]
  reason: string
}

export type AnalyzeReceiptResponse = {
  job_id: string
  status: JobStatus
}

export type JobStatusResponse = {
  job_id: string
  status: JobStatus
  created_at: string
  updated_at: string
  result: Record<string, unknown> | null
  missing_fields: MissingField[]
  warnings: string[]
  error_message: string | null
}

export type SubmitExpenseRequest = {
  job_id: string
  user_data: Record<string, unknown>
}

export type SubmitExpenseResponse = {
  success: boolean
  freee_expense_id: string | null
  freee_url: string | null
  freee_details: Record<string, unknown> | null
  message: string
}

export type TransportationRequest = {
  date: string
  from_station: string
  to_station: string
  purpose: string
  department: string
}

export type TransportationResponse = {
  job_id: string
  status: string
}
