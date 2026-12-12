import { useTranslation } from 'react-i18next'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { DashboardPage } from './pages/DashboardPage.tsx'
import { CostPage } from './pages/CostPage.tsx'
import { OptimisePage } from './pages/OptimisePage.tsx'
import { StudioPage } from './pages/StudioPage.tsx'
import { VendorPage } from './pages/VendorPage.tsx'
import { DesignProvider } from './state/DesignContext.tsx'
import { VendorProvider } from './state/VendorContext.tsx'

export default function App() {
  const { t } = useTranslation()
  return (
    <DesignProvider>
      <VendorProvider>
        <BrowserRouter>
          <a
            href="#main"
            className="sr-only focus:not-sr-only focus:absolute focus:left-3 focus:top-3 focus:z-[80] focus:rounded-lg focus:bg-white focus:px-3 focus:py-2 focus:text-sm focus:shadow-card"
          >
            {t('skip')}
          </a>
          <Routes>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/studio" element={<StudioPage />} />
            <Route path="/cost" element={<CostPage />} />
            <Route path="/optimise" element={<OptimisePage />} />
            <Route path="/vendors" element={<VendorPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </VendorProvider>
    </DesignProvider>
  )
}
