import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { Providers } from './providers'
import { AuthGuard } from '../components/AuthGuard'
import { HomePage } from '../pages/HomePage'
import { ReceiptUploadPage } from '../features/receipt/ReceiptUploadPage'

export function App() {
  return (
    <Providers>
      <BrowserRouter>
        <AuthGuard>
          <Routes>
            <Route path="/" element={<HomePage />} />
            <Route path="/receipt" element={<ReceiptUploadPage />} />
          </Routes>
        </AuthGuard>
      </BrowserRouter>
    </Providers>
  )
}
