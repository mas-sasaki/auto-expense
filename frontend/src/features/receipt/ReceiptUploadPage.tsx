import { useCallback, useRef, useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { uploadReceipt, submitExpense } from './api'
import { FreeeDetailsCard } from './FreeeDetailsCard'
import { useJobPoller } from '../../hooks/useJobPoller'
import { Button } from '../../components/ui/Button'
import { Input } from '../../components/ui/Input'
import { StatusBadge } from '../../components/ui/StatusBadge'
import type { MissingField } from '../../types/api'

export function ReceiptUploadPage() {
  const [jobId, setJobId] = useState<string | null>(null)
  const [isDragging, setIsDragging] = useState(false)
  const [userInputs, setUserInputs] = useState<Record<string, string>>({})
  const [submitResult, setSubmitResult] = useState<{
    success: boolean
    message: string
    freee_expense_id: string | null
    freee_url: string | null
    freee_details: Record<string, unknown> | null
  } | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)

  const { data: jobData, isLoading: isPolling } = useJobPoller(jobId)

  const uploadMutation = useMutation({
    mutationFn: uploadReceipt,
    onSuccess: (data) => {
      setJobId(data.job_id)
    },
  })

  const submitMutation = useMutation({
    mutationFn: submitExpense,
    onSuccess: (data) => {
      setSubmitResult(data)
    },
  })

  const handleFile = useCallback(
    (file: File) => {
      if (!file.type.startsWith('image/')) return
      setJobId(null)
      setSubmitResult(null)
      setUserInputs({})
      uploadMutation.mutate(file)
    },
    [uploadMutation],
  )

  const handleFileInput = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (file) handleFile(file)
  }

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault()
    setIsDragging(false)
    const file = e.dataTransfer.files[0]
    if (file) handleFile(file)
  }

  const handleDragOver = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault()
    setIsDragging(true)
  }

  const handleDragLeave = () => setIsDragging(false)

  const handleSubmitMissing = (e: React.FormEvent) => {
    e.preventDefault()
    if (!jobId) return
    submitMutation.mutate({
      job_id: jobId,
      user_data: userInputs,
    })
  }

  const renderMissingField = (field: MissingField) => {
    if (field.type === 'select' && field.options) {
      return (
        <div key={field.field_key} className="flex flex-col gap-1">
          <label
            htmlFor={field.field_key}
            className="text-sm font-medium text-gray-700"
          >
            {field.label}
          </label>
          <p className="text-xs text-gray-500">{field.reason}</p>
          <select
            id={field.field_key}
            value={userInputs[field.field_key] ?? ''}
            onChange={(e) =>
              setUserInputs((prev) => ({
                ...prev,
                [field.field_key]: e.target.value,
              }))
            }
            className="rounded-md border border-gray-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
          >
            <option value="">選択してください</option>
            {field.options.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
      )
    }

    return (
      <div key={field.field_key}>
        <p className="mb-1 text-xs text-gray-500">{field.reason}</p>
        <Input
          label={field.label}
          id={field.field_key}
          type={field.type}
          value={userInputs[field.field_key] ?? ''}
          onChange={(e) =>
            setUserInputs((prev) => ({
              ...prev,
              [field.field_key]: e.target.value,
            }))
          }
        />
      </div>
    )
  }

  const isUploading = uploadMutation.isPending
  const isSubmitting = submitMutation.isPending

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="border-b bg-white px-6 py-4">
        <div className="mx-auto flex max-w-2xl items-center justify-between">
          <h1 className="text-lg font-semibold text-gray-900">領収書アップロード</h1>
          <Link to="/" className="text-sm text-blue-600 hover:underline">
            トップへ戻る
          </Link>
        </div>
      </header>

      <main className="mx-auto max-w-2xl px-6 py-8 space-y-6">
        <div
          onDrop={handleDrop}
          onDragOver={handleDragOver}
          onDragLeave={handleDragLeave}
          onClick={() => fileInputRef.current?.click()}
          className={`flex cursor-pointer flex-col items-center justify-center gap-3 rounded-xl border-2 border-dashed p-12 transition-colors ${
            isDragging
              ? 'border-blue-400 bg-blue-50'
              : 'border-gray-300 bg-white hover:border-blue-300 hover:bg-gray-50'
          }`}
        >
          <input
            ref={fileInputRef}
            type="file"
            accept="image/*"
            className="hidden"
            onChange={handleFileInput}
          />
          <div className="text-4xl text-gray-300">+</div>
          <p className="text-sm font-medium text-gray-700">
            領収書画像をドラッグ&ドロップ
          </p>
          <p className="text-xs text-gray-500">または、クリックしてファイルを選択</p>
        </div>

        {uploadMutation.isError && (
          <div className="rounded-md border border-red-200 bg-red-50 px-4 py-3">
            <p className="text-sm text-red-700">
              アップロードに失敗しました: {String(uploadMutation.error)}
            </p>
          </div>
        )}

        {isUploading && (
          <div className="flex items-center gap-3 rounded-md border bg-white px-4 py-3">
            <span className="h-4 w-4 animate-spin rounded-full border-2 border-blue-600 border-t-transparent" />
            <p className="text-sm text-gray-700">アップロード中...</p>
          </div>
        )}

        {jobId && (
          <div className="rounded-xl border bg-white p-6 space-y-4">
            <div className="flex items-center justify-between">
              <span className="text-sm font-medium text-gray-700">処理状況</span>
              {jobData && <StatusBadge status={jobData.status} />}
              {isPolling && !jobData && (
                <span className="h-4 w-4 animate-spin rounded-full border-2 border-gray-400 border-t-transparent" />
              )}
            </div>

            {jobData?.status === 'processing' && (
              <p className="text-sm text-gray-500">AIが領収書を解析しています...</p>
            )}

            {jobData?.status === 'failed' && (
              <div className="rounded-md border border-red-200 bg-red-50 px-4 py-3">
                <p className="text-sm text-red-700">
                  {jobData.error_message ?? '処理中にエラーが発生しました'}
                </p>
              </div>
            )}

            {jobData && jobData.warnings && jobData.warnings.length > 0 && (
              <div className="rounded-md border border-amber-200 bg-amber-50 px-4 py-3">
                <p className="mb-1 text-sm font-medium text-amber-800">警告</p>
                <ul className="list-disc space-y-1 pl-5 text-sm text-amber-700">
                  {jobData.warnings.map((w, i) => (
                    <li key={i}>{w}</li>
                  ))}
                </ul>
              </div>
            )}

            {jobData?.status === 'ready' && jobData.result && !submitResult && (
              <div className="space-y-3">
                <h2 className="text-sm font-semibold text-gray-900">抽出結果</h2>
                <dl className="divide-y rounded-md border bg-gray-50">
                  {Object.entries(jobData.result).map(([key, value]) => (
                    <div key={key} className="flex justify-between px-4 py-2">
                      <dt className="text-sm text-gray-500">{key}</dt>
                      <dd className="text-sm font-medium text-gray-900">
                        {String(value)}
                      </dd>
                    </div>
                  ))}
                </dl>
                <Button
                  onClick={() =>
                    submitMutation.mutate({ job_id: jobId, user_data: {} })
                  }
                  loading={isSubmitting}
                >
                  Freeeに登録する
                </Button>
              </div>
            )}

            {jobData?.status === 'incomplete' &&
              jobData.missing_fields.length > 0 &&
              !submitResult && (
                <form onSubmit={handleSubmitMissing} className="space-y-4">
                  <p className="text-sm text-gray-600">
                    以下の情報を入力してください
                  </p>
                  {jobData.missing_fields.map(renderMissingField)}
                  {submitMutation.isError && (
                    <p className="text-sm text-red-600">
                      送信に失敗しました: {String(submitMutation.error)}
                    </p>
                  )}
                  <Button type="submit" loading={isSubmitting}>
                    Freeeに登録する
                  </Button>
                </form>
              )}

            {submitResult && (
              <div
                className={`rounded-md border px-4 py-3 ${
                  submitResult.success
                    ? 'border-green-200 bg-green-50'
                    : 'border-red-200 bg-red-50'
                }`}
              >
                <p
                  className={`text-sm font-medium ${
                    submitResult.success ? 'text-green-800' : 'text-red-800'
                  }`}
                >
                  {submitResult.message}
                </p>
                {submitResult.freee_expense_id && (
                  <p className="mt-1 text-xs text-green-700">
                    Freee 経費ID: {submitResult.freee_expense_id}
                  </p>
                )}
                {submitResult.freee_url && (
                  <p className="mt-1 text-xs">
                    <a
                      href={submitResult.freee_url}
                      target="_blank"
                      rel="noreferrer"
                      className="text-blue-600 underline hover:text-blue-800"
                    >
                      Freee で申請を開く →
                    </a>
                  </p>
                )}
                {submitResult.freee_details && (
                  <FreeeDetailsCard
                    details={submitResult.freee_details as Record<string, unknown>}
                  />
                )}
              </div>
            )}
          </div>
        )}
      </main>
    </div>
  )
}
