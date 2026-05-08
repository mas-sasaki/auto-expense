---
paths:
  - "frontend/**/*.{ts,tsx}"
---

# React (TypeScript) 規約

## 基本方針

- 関数コンポーネント + TypeScript strict モードのみ使用
- `any` 型は禁止。不明な型は `unknown` を使い明示的にナローイング
- スタイリングは Tailwind CSS のみ (インラインスタイル禁止)

## ディレクトリ構成

[bulletproof-react](https://github.com/alan2207/bulletproof-react) をベースに機能単位で分割する:

```
frontend/src/
├── app/                  # ルート・レイアウト設定
│   ├── routes/
│   └── layout/
├── assets/               # 画像・フォント・グローバルCSS
├── components/           # 再利用可能UIコンポーネント
│   ├── ui/               # Button等の汎用コンポーネント
│   └── forms/            # Form関連コンポーネント
├── features/             # 機能ごとに分割
│   ├── receipt/          # 領収書解析機能
│   │   ├── components/
│   │   ├── hooks/
│   │   ├── services/
│   │   ├── types/
│   │   └── ReceiptPage.tsx
│   ├── expense/          # 経費登録機能
│   └── transportation/   # 交通費入力機能
├── hooks/                # グローバル共通カスタムフック
├── services/             # APIクライアント (バックエンドAPI呼び出し)
├── types/                # 共有型定義 (バックエンドモデルと同期)
└── utils/                # 共有関数
```

## ファイル命名

- コンポーネント: `PascalCase.tsx` (例: `ReceiptUploader.tsx`)
- ページ: `PascalCase.tsx`、ファイル名末尾に `Page` をつける (例: `ReceiptPage.tsx`)
- カスタムフック: `useCamelCase.ts` (例: `useExpenseStatus.ts`)
- サービス: `camelCase.ts` (例: `expenseApi.ts`)
- 型定義: `camelCase.ts` (例: `api.ts`)

## types/ ディレクトリのルール

`types/` には**型定義のみ**を記述し、関数の記述は禁止:

```typescript
// OK: types/ には型定義のみ
export type AnalyzeStatus = "processing" | "incomplete" | "ready" | "failed";

export type MissingField = {
  field_key: string;
  label: string;
  type: "text" | "select" | "date";
  options?: string[];
};

// NG: types/ に関数を書かない
export function isReadyStatus(s: AnalyzeStatus): s is "ready" { ... }
```

型ガード・バリデーション関数は `utils/` に配置する。

## コンポーネント構造

```tsx
// Props型は同ファイル内でコンポーネント直上に定義
type ReceiptUploaderProps = {
  onUpload: (jobId: string) => void;
  disabled?: boolean;
};

export function ReceiptUploader({ onUpload, disabled = false }: ReceiptUploaderProps) {
  // ...
}
```

- `export default` は使わず named export を使う
- Props は型エイリアス (`type`) で定義する

## サーバー状態管理

- バックエンドAPIとのやり取りは **TanStack Query (React Query)** を使用
- ポーリング (ジョブステータス確認) も `refetchInterval` で実装

```ts
// services/expenseApi.ts にAPI呼び出しを集約
export async function analyzeReceipt(file: File): Promise<AnalyzeResponse> {
  const form = new FormData();
  form.append('file', file);
  const res = await fetch('/api/analyze-receipt', { method: 'POST', body: form });
  if (!res.ok) throw new Error(await res.text());
  // response.json() は Promise<any> を返すため型アサーションで any を回避する
  return (await res.json()) as AnalyzeResponse;
}
```

## 動的フォーム生成

不足フィールドのレンダリングは `missing_required_fields` 配列をマップして生成する:

```tsx
{missingFields.map((field) => (
  <DynamicField key={field.field_key} field={field} onChange={...} />
))}
```

`field.type` が `select` なら `<select>`, `text` なら `<input type="text">` を返す共通コンポーネントを使う。

## エラーハンドリング

- APIエラーはユーザーに表示するメッセージに変換する
- ローディング/エラー/成功の3状態を必ず管理する
- コンソールへの `console.log` はデバッグ目的のみ、コミット前に削除

## テスト

| ツール | 用途 |
|---|---|
| **Vitest** | ユニット・コンポーネントテスト |
| **React Testing Library** | コンポーネントの描画とユーザー操作の検証 |
| **MSW (Mock Service Worker)** | APIのモック (機能テスト向け) |

テストファイルは対象ファイルと同階層の `__tests__/` ディレクトリに配置する:

```
features/receipt/
├── components/
│   ├── __tests__/
│   │   └── ReceiptUploader.test.tsx
│   └── ReceiptUploader.tsx
├── hooks/
│   ├── __tests__/
│   │   └── useAnalyzeReceipt.test.ts
│   └── useAnalyzeReceipt.ts
└── __tests__/
    └── ReceiptPage.test.tsx   # ページ全体のフロー検証
```

## 禁止事項

- `useEffect` でのデータフェッチ (TanStack Query を使う)
- Props の過剰なバケツリレー (3階層以上はコンテキストまたはグローバル状態を検討)
- `types/` への関数の記述 (型定義のみ許可)
