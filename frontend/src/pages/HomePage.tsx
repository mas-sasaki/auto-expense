import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'

type FeatureCard = {
  to: string
  title: string
  description: string
}

const features: FeatureCard[] = [
  {
    to: '/receipt',
    title: '領収書登録',
    description: '領収書画像をアップロードするだけでAIが自動解析し、Freeeに経費を登録します。',
  },
  {
    to: '/transportation',
    title: '交通費登録',
    description: '出発駅と到着駅を入力すると、経路検索から運賃を自動取得してFreeeに登録します。',
  },
]

export function HomePage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [freeeConnected, setFreeeConnected] = useState<boolean | null>(null)
  const [demoMode, setDemoMode] = useState(false)
  const [flashMessage, setFlashMessage] = useState<string | null>(null)
  const [showTokenInput, setShowTokenInput] = useState(false)
  const tokenRef = useRef<HTMLTextAreaElement>(null)

  const handleSetToken = async () => {
    const token = tokenRef.current?.value.trim()
    if (!token) return
    await fetch('/api/auth/freee/token', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ access_token: token }),
    })
    setFreeeConnected(true)
    setShowTokenInput(false)
    setFlashMessage('アクセストークンを設定しました。')
  }

  useEffect(() => {
    const freeeParam = searchParams.get('freee')
    if (freeeParam === 'connected') {
      setFlashMessage('Freeeとの連携が完了しました。')
      setSearchParams({}, { replace: true })
    } else if (freeeParam === 'error') {
      setFlashMessage('Freee連携に失敗しました。再度お試しください。')
      setSearchParams({}, { replace: true })
    } else if (freeeParam === 'demo') {
      setFlashMessage('デモモードです。Freee連携は共有アカウントで動作します。')
      setSearchParams({}, { replace: true })
    }
  }, [searchParams, setSearchParams])

  useEffect(() => {
    fetch('/api/auth/freee/status')
      .then((r) => r.json())
      .then((data: { connected: boolean; demo: boolean }) => {
        setFreeeConnected(data.connected)
        setDemoMode(data.demo ?? false)
      })
      .catch(() => setFreeeConnected(false))
  }, [])

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="border-b bg-white px-6 py-4">
        <div className="mx-auto max-w-2xl">
          <h1 className="text-xl font-bold text-gray-900">auto-expense</h1>
          <p className="text-sm text-gray-500">自律型経費精算AIエージェント</p>
        </div>
      </header>

      <main className="mx-auto max-w-2xl px-6 py-8">
        {flashMessage && (
          <div
            className={`mb-6 rounded-lg px-4 py-3 text-sm ${
              flashMessage.includes('完了')
                ? 'bg-green-50 text-green-800'
                : 'bg-red-50 text-red-800'
            }`}
          >
            {flashMessage}
          </div>
        )}

        <div
          className={`mb-6 flex items-center justify-between rounded-xl border px-5 py-4 ${
            freeeConnected
              ? 'border-green-200 bg-green-50'
              : 'border-amber-200 bg-amber-50'
          }`}
        >
          <div>
            <p className="text-sm font-medium text-gray-900">
              Freee連携
              {freeeConnected === null && (
                <span className="ml-2 text-gray-400">確認中...</span>
              )}
              {freeeConnected === true && !demoMode && (
                <span className="ml-2 text-green-700">連携済み</span>
              )}
              {freeeConnected === true && demoMode && (
                <span className="ml-2 text-green-700">デモモード</span>
              )}
              {freeeConnected === false && (
                <span className="ml-2 text-amber-700">未連携</span>
              )}
            </p>
            {demoMode && (
              <p className="mt-0.5 text-xs text-green-700">
                共有Freeeアカウントで動作します。
              </p>
            )}
            {!freeeConnected && freeeConnected !== null && (
              <p className="mt-0.5 text-xs text-amber-600">
                経費登録にはFreeeとの連携が必要です。
              </p>
            )}
          </div>
          <div className="flex gap-2">
            <a
              href={demoMode ? '/api/auth/freee?force=true' : '/api/auth/freee'}
              className={`rounded-lg px-4 py-2 text-sm font-medium text-white ${
                freeeConnected
                  ? 'bg-gray-400 hover:bg-gray-500'
                  : 'bg-amber-600 hover:bg-amber-700'
              }`}
            >
              {demoMode
                ? '共有トークンを更新'
                : freeeConnected
                  ? '再連携する'
                  : 'Freeeと連携する'}
            </a>
            <button
              onClick={() => setShowTokenInput((v) => !v)}
              className="rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm text-gray-600 hover:bg-gray-50"
            >
              トークン設定
            </button>
          </div>
        </div>

        {showTokenInput && (
          <div className="mb-6 rounded-xl border bg-white p-5 space-y-3">
            <p className="text-sm font-medium text-gray-900">アクセストークン直接設定</p>
            <p className="text-xs text-gray-500">
              <a
                href="https://developer.freee.co.jp/startguide/getting-access-token"
                target="_blank"
                rel="noreferrer"
                className="text-blue-600 hover:underline"
              >
                Freeeデベロッパーコンソール
              </a>
              からアクセストークンを取得して貼り付けてください。
            </p>
            <textarea
              ref={tokenRef}
              rows={3}
              placeholder="アクセストークンを貼り付け"
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
            <div className="flex gap-2">
              <button
                onClick={handleSetToken}
                className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700"
              >
                設定する
              </button>
              <button
                onClick={() => setShowTokenInput(false)}
                className="rounded-lg border px-4 py-2 text-sm text-gray-600 hover:bg-gray-50"
              >
                キャンセル
              </button>
            </div>
          </div>
        )}

        <div className="grid gap-4 sm:grid-cols-2">
          {features.map((feature) => (
            <Link
              key={feature.to}
              to={feature.to}
              className="group rounded-xl border bg-white p-6 transition-shadow hover:shadow-md"
            >
              <h2 className="text-base font-semibold text-gray-900 group-hover:text-blue-600">
                {feature.title}
              </h2>
              <p className="mt-2 text-sm text-gray-500">{feature.description}</p>
              <span className="mt-4 inline-block text-sm font-medium text-blue-600">
                開始する &rarr;
              </span>
            </Link>
          ))}
        </div>
      </main>
    </div>
  )
}
