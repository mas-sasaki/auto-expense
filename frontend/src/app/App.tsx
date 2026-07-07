import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { Providers } from './providers'
import { HomePage } from '../pages/HomePage'
import { ReceiptUploadPage } from '../features/receipt/ReceiptUploadPage'
import { TransportationPage } from '../features/transportation/TransportationPage'

export function App() {
  return (
    <Providers>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/receipt" element={<ReceiptUploadPage />} />
          <Route path="/transportation" element={<TransportationPage />} />
        </Routes>
      </BrowserRouter>
    </Providers>
  )
}
