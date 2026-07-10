import { useCallback, useEffect, useRef, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { uploadReceipts, submitExpense } from './api'
import { FreeeDetailsCard } from './FreeeDetailsCard'
import { useJobPoller } from '../../hooks/useJobPoller'
import { Button } from '../../components/ui/Button'
import { Input } from '../../components/ui/Input'
import { StatusBadge } from '../../components/ui/StatusBadge'
import type { MissingField } from '../../types/api'

const ACCEPTED_MIME_PREFIXES = ['image/', 'application/pdf']

function isAccepted(file: File): boolean {
  return ACCEPTED_MIME_PREFIXES.some((prefix) =>
    prefix.endsWith('/') ? file.type.startsWith(prefix) : file.type === prefix,
  )
}

type ExtractedReceipt = {
  index: number
  extracted?: Record<string, unknown>
  receipt_id: number | null
  staged?: boolean
}

export function ReceiptUploadPage() {
  const [sessionJobId, setSessionJobId] = useState<string | null>(null)
  const [isDragging, setIsDragging] = useState(false)
  const [userInputs, setUserInputs] = useState<Record<string, string>>({})
  // 登録ボタンが 1 回でも押されたら true にして、以降のクリックを封じる。
  // submitMutation.isPending が false → true になる微小な間の二重発火を防ぐ。
  const [submitTriggered, setSubmitTriggered] = useState(false)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const queryClient = useQueryClient()

  const { data: jobData } = useJobPoller(sessionJobId)

  // jobData が incomplete (追加入力待ち) に遷移したら submitTriggered をリセット。
  // これにより missing_fields フォームでの再送信が可能になる。
  useEffect(() => {
    if (jobData?.status === 'incomplete') {
      setSubmitTriggered(false)
    }
  }, [jobData?.status])

  const uploadMutation = useMutation({
    mutationFn: (params: { files: File[]; jobId?: string }) =>
      uploadReceipts(params.files, params.jobId),
    onSuccess: (data) => {
      setSessionJobId(data.job_id)
    },
  })

  const submitMutation = useMutation({
    mutationFn: submitExpense,
    onSettled: () => {
      // mutation 完了 (成功/失敗いずれも) 時点で job 状態を即座に refetch。
      // useJobPoller は status='processing' 中しかポーリングしないため、
      // ここで明示的に無効化して最新の freee_expense_id を取り込む。
      if (sessionJobId) {
        queryClient.invalidateQueries({ queryKey: ['job', sessionJobId] })
      }
    },
  })

  const acceptFiles = useCallback(
    (fileList: FileList | File[]) => {
      const accepted = Array.from(fileList).filter(isAccepted)
      if (accepted.length === 0) return
      uploadMutation.mutate({
        files: accepted,
        jobId: sessionJobId ?? undefined,
      })
    },
    [uploadMutation, sessionJobId],
  )

  const handleFileInput = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files.length > 0) {
      acceptFiles(e.target.files)
      e.target.value = ''
    }
  }

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault()
    setIsDragging(false)
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      acceptFiles(e.dataTransfer.files)
    }
  }

  const handleDragOver = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault()
    setIsDragging(true)
  }

  const handleDragLeave = () => setIsDragging(false)

  const handleRegister = () => {
    if (!sessionJobId) return
    if (submitTriggered) return // 二重発火防止
    setSubmitTriggered(true)
    submitMutation.mutate({ job_id: sessionJobId, user_data: userInputs })
  }

  const handleReset = () => {
    setSessionJobId(null)
    setUserInputs({})
    setSubmitTriggered(false)
    submitMutation.reset()
    uploadMutation.reset()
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
  const isAnalyzing = jobData?.status === 'processing'
  // アップロード送信中・バックグラウンド解析中・Freee 登録中はページ離脱不可
  const isBusy = isUploading || isAnalyzing || isSubmitting

  const receipts: ExtractedReceipt[] = ((jobData?.result?.extracted_receipts ??
    []) as ExtractedReceipt[]) ?? []
  const hasReceipts = receipts.length > 0
  const isRegistered = Boolean(jobData?.freee_expense_id)
  const registerFailed = submitMutation.isError

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="border-b bg-white px-6 py-4">
        <div className="mx-auto flex max-w-2xl items-center justify-between">
          <h1 className="text-lg font-semibold text-gray-900">領収書アップロード</h1>
          {isBusy ? (
            <span
              className="cursor-not-allowed text-sm text-gray-400"
              aria-disabled="true"
              title={
                isSubmitting
                  ? '登録処理中は移動できません'
                  : '処理中は移動できません'
              }
            >
              トップへ戻る
            </span>
          ) : (
            <Link to="/" className="text-sm text-blue-600 hover:underline">
              トップへ戻る
            </Link>
          )}
        </div>
      </header>

      <main className="mx-auto max-w-2xl px-6 py-8 space-y-6">
        {/* ドロップエリア: 処理中 (アップロード送信・解析・登録) と登録完了後は非活性化 */}
        {!isRegistered && (
          <div
            onDrop={isBusy ? undefined : handleDrop}
            onDragOver={isBusy ? undefined : handleDragOver}
            onDragLeave={isBusy ? undefined : handleDragLeave}
            onClick={isBusy ? undefined : () => fileInputRef.current?.click()}
            aria-disabled={isBusy}
            className={`flex flex-col items-center justify-center gap-3 rounded-xl border-2 border-dashed p-10 transition-colors ${
              isBusy
                ? 'cursor-not-allowed border-gray-200 bg-gray-100 opacity-60'
                : isDragging
                  ? 'cursor-pointer border-blue-400 bg-blue-50'
                  : 'cursor-pointer border-gray-300 bg-white hover:border-blue-300 hover:bg-gray-50'
            }`}
          >
            <input
              ref={fileInputRef}
              type="file"
              accept="image/*,application/pdf"
              multiple
              className="hidden"
              disabled={isBusy}
              onChange={handleFileInput}
            />
            <div className="text-4xl text-gray-300">+</div>
            <p className="text-sm font-medium text-gray-700">
              領収書 (画像 / PDF) をドラッグ&ドロップ
            </p>
            <p className="text-xs text-gray-500">
              {isSubmitting ? (
                <>登録処理中は追加できません...</>
              ) : isUploading || isAnalyzing ? (
                <>解析処理中は追加できません...</>
              ) : (
                <>
                  1枚ずつ追加 / 複数枚まとめて 両方対応。
                  {hasReceipts && (
                    <>
                      <br />
                      現在 {receipts.length} 件アップロード済。
                      下のボタンで Freee に登録できます。
                    </>
                  )}
                </>
              )}
            </p>
          </div>
        )}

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
            <p className="text-sm text-gray-700">解析中...</p>
          </div>
        )}

        {sessionJobId && jobData && (
          <div className="rounded-xl border bg-white p-6 space-y-4">
            <div className="flex items-center justify-between">
              <span className="text-sm font-medium text-gray-700">処理状況</span>
              <StatusBadge status={jobData.status} />
            </div>

            {jobData.status === 'processing' && (
              <p className="text-sm text-gray-500">
                AIが領収書を解析しています... (複数枚の場合は少し時間がかかります)
              </p>
            )}

            {jobData.status === 'failed' && (
              <div className="rounded-md border border-red-200 bg-red-50 px-4 py-3">
                <p className="text-sm text-red-700">
                  {jobData.error_message ?? '処理中にエラーが発生しました'}
                </p>
              </div>
            )}

            {jobData.warnings && jobData.warnings.length > 0 && (
              <div className="rounded-md border border-amber-200 bg-amber-50 px-4 py-3">
                <p className="mb-1 text-sm font-medium text-amber-800">警告</p>
                <ul className="list-disc space-y-1 pl-5 text-sm text-amber-700">
                  {jobData.warnings.map((w, i) => (
                    <li key={i}>{w}</li>
                  ))}
                </ul>
              </div>
            )}

            {hasReceipts && (
              <div className="space-y-3">
                <h2 className="text-sm font-semibold text-gray-900">
                  抽出結果 ({receipts.length}件)
                </h2>
                {receipts.map((r) => (
                  <div key={r.index} className="rounded-md border bg-gray-50 p-3">
                    <p className="mb-2 text-xs font-semibold text-gray-700">
                      領収書 {r.index}
                      {r.receipt_id ? (
                        <span className="ml-2 text-green-700">
                          (Freeeファイルボックス ID: {r.receipt_id})
                        </span>
                      ) : r.staged === false ? (
                        <span className="ml-2 text-amber-600">
                          (一時保存に失敗 — サイズ超過)
                        </span>
                      ) : (
                        <span className="ml-2 text-gray-500">
                          (解析済 — 登録時に Freee へアップロード)
                        </span>
                      )}
                    </p>
                    <dl className="divide-y">
                      {r.extracted &&
                        Object.entries(r.extracted).map(([key, value]) => (
                          <div key={key} className="flex justify-between py-1">
                            <dt className="text-xs text-gray-500">{key}</dt>
                            <dd className="text-xs font-medium text-gray-900">
                              {value == null ? '-' : String(value)}
                            </dd>
                          </div>
                        ))}
                    </dl>
                  </div>
                ))}
              </div>
            )}

            {isRegistered && (
              <div className="rounded-md border border-green-200 bg-green-50 px-4 py-3">
                <p className="text-sm font-medium text-green-800">
                  Freeeに経費申請を登録しました
                </p>
                <p className="mt-1 text-xs text-green-700">
                  Freee 経費ID: {jobData.freee_expense_id}
                </p>
                {jobData.freee_url && (
                  <p className="mt-1 text-xs">
                    <a
                      href={jobData.freee_url}
                      target="_blank"
                      rel="noreferrer"
                      className="text-blue-600 underline hover:text-blue-800"
                    >
                      Freee で申請を開く →
                    </a>
                  </p>
                )}
                {jobData.freee_details && (
                  <FreeeDetailsCard
                    details={jobData.freee_details as Record<string, unknown>}
                  />
                )}
                <div className="mt-3">
                  <Button onClick={handleReset} variant="secondary">
                    新しい経費申請を作成
                  </Button>
                </div>
              </div>
            )}

            {!isRegistered &&
              hasReceipts &&
              jobData.status === 'incomplete' &&
              jobData.missing_fields.length > 0 && (
                <div className="space-y-3 rounded-md border border-blue-200 bg-blue-50 p-4">
                  <p className="text-sm font-medium text-blue-900">
                    以下の情報を入力してください
                  </p>
                  {jobData.missing_fields.map(renderMissingField)}
                  {registerFailed && (
                    <p className="text-sm text-red-600">
                      登録に失敗しました: {String(submitMutation.error)}
                    </p>
                  )}
                  <Button
                    onClick={handleRegister}
                    loading={isSubmitting}
                    disabled={isSubmitting || isUploading}
                  >
                    入力内容で Freee に登録する
                  </Button>
                </div>
              )}

            {!isRegistered &&
              hasReceipts &&
              jobData.status === 'ready' &&
              (!jobData.missing_fields || jobData.missing_fields.length === 0) &&
              !submitTriggered && (
                <div className="flex flex-col gap-2">
                  <Button
                    onClick={handleRegister}
                    loading={isSubmitting}
                    disabled={isSubmitting || isUploading}
                  >
                    Freeeに経費申請を登録する
                  </Button>
                  <p className="text-xs text-gray-500">
                    ※ 上のドロップエリアで領収書を追加してから登録することも可能です。
                  </p>
                </div>
              )}

            {/* 登録処理中の表示: submit 発火 後 かつ 完了前 */}
            {submitTriggered && !isRegistered && (
              <div className="flex flex-col gap-2 rounded-md border border-blue-200 bg-blue-50 px-4 py-3">
                {isSubmitting ? (
                  <div className="flex items-center gap-3">
                    <span className="h-4 w-4 animate-spin rounded-full border-2 border-blue-600 border-t-transparent" />
                    <p className="text-sm text-blue-900">
                      Freeeに登録処理中... (証憑登録 → 経費申請作成、しばらくお待ちください)
                    </p>
                  </div>
                ) : registerFailed ? (
                  <>
                    <p className="text-sm text-red-600">
                      登録に失敗しました: {String(submitMutation.error)}
                    </p>
                    <button
                      type="button"
                      onClick={() => {
                        setSubmitTriggered(false)
                        submitMutation.reset()
                      }}
                      className="self-start text-xs text-blue-600 hover:underline"
                    >
                      再試行する
                    </button>
                  </>
                ) : (
                  <p className="text-sm text-blue-900">結果を確認中...</p>
                )}
              </div>
            )}
          </div>
        )}
      </main>
    </div>
  )
}
