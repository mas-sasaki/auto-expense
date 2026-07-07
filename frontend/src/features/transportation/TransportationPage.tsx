import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { submitTransportation } from './api'
import { useJobPoller } from '../../hooks/useJobPoller'
import { Button } from '../../components/ui/Button'
import { Input } from '../../components/ui/Input'
import { StatusBadge } from '../../components/ui/StatusBadge'
import type { JobStatus } from '../../types/api'

type FormValues = {
  date: string
  from_station: string
  to_station: string
  purpose: string
  memo_tag: string
  department: string
}

const initialForm: FormValues = {
  date: '',
  from_station: '',
  to_station: '',
  purpose: '',
  memo_tag: '',
  department: '',
}

function isJobStatus(value: string): value is JobStatus {
  return ['processing', 'incomplete', 'ready', 'failed'].includes(value)
}

export function TransportationPage() {
  const [form, setForm] = useState<FormValues>(initialForm)
  const [jobId, setJobId] = useState<string | null>(null)

  const { data: jobData } = useJobPoller(jobId)

  const mutation = useMutation({
    mutationFn: submitTransportation,
    onSuccess: (data) => {
      setJobId(data.job_id)
    },
  })

  const handleChange = (field: keyof FormValues) => (
    e: React.ChangeEvent<HTMLInputElement>,
  ) => {
    setForm((prev) => ({ ...prev, [field]: e.target.value }))
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    setJobId(null)
    mutation.mutate(form)
  }

  const jobStatus = jobData?.status && isJobStatus(jobData.status)
    ? jobData.status
    : null

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="border-b bg-white px-6 py-4">
        <div className="mx-auto flex max-w-2xl items-center justify-between">
          <h1 className="text-lg font-semibold text-gray-900">交通費登録</h1>
          <Link to="/" className="text-sm text-blue-600 hover:underline">
            トップへ戻る
          </Link>
        </div>
      </header>

      <main className="mx-auto max-w-2xl px-6 py-8 space-y-6">
        <form
          onSubmit={handleSubmit}
          className="rounded-xl border bg-white p-6 space-y-4"
        >
          <Input
            label="利用日"
            type="date"
            value={form.date}
            onChange={handleChange('date')}
            required
          />
          <div className="grid grid-cols-2 gap-4">
            <Input
              label="出発駅"
              type="text"
              placeholder="例: 渋谷"
              value={form.from_station}
              onChange={handleChange('from_station')}
              required
            />
            <Input
              label="到着駅"
              type="text"
              placeholder="例: 新宿"
              value={form.to_station}
              onChange={handleChange('to_station')}
              required
            />
          </div>
          <Input
            label="目的"
            type="text"
            placeholder="例: 顧客訪問"
            value={form.purpose}
            onChange={handleChange('purpose')}
            required
          />
          <Input
            label="メモタグ"
            type="text"
            placeholder="例: 営業"
            value={form.memo_tag}
            onChange={handleChange('memo_tag')}
          />
          <Input
            label="部門"
            type="text"
            placeholder="例: 営業部"
            value={form.department}
            onChange={handleChange('department')}
          />

          {mutation.isError && (
            <p className="text-sm text-red-600">
              送信に失敗しました: {String(mutation.error)}
            </p>
          )}

          <Button type="submit" loading={mutation.isPending} className="w-full">
            経路検索・登録
          </Button>
        </form>

        {jobId && (
          <div className="rounded-xl border bg-white p-6 space-y-4">
            <div className="flex items-center justify-between">
              <span className="text-sm font-medium text-gray-700">処理状況</span>
              {jobStatus && <StatusBadge status={jobStatus} />}
              {!jobData && (
                <span className="h-4 w-4 animate-spin rounded-full border-2 border-gray-400 border-t-transparent" />
              )}
            </div>

            {jobData?.status === 'processing' && (
              <p className="text-sm text-gray-500">
                経路を検索してFreeeに登録しています...
              </p>
            )}

            {jobData?.status === 'failed' && (
              <div className="rounded-md border border-red-200 bg-red-50 px-4 py-3">
                <p className="text-sm text-red-700">
                  {jobData.error_message ?? '処理中にエラーが発生しました'}
                </p>
              </div>
            )}

            {jobData?.status === 'ready' && jobData.result && (
              <div className="space-y-3">
                <h2 className="text-sm font-semibold text-gray-900">登録結果</h2>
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
              </div>
            )}
          </div>
        )}
      </main>
    </div>
  )
}
