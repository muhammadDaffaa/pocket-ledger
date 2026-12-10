import { BrowserRouter, Link, Navigate, Route, Routes } from 'react-router-dom'
import { AppShell } from './app/AppShell'
import { DashboardPage } from './app/DashboardPage'
import { AddTransactionPage } from './app/AddTransactionPage'
import { HistoryPage } from './app/HistoryPage'
import { SettingsPage } from './app/SettingsPage'
import { BudgetingPage } from './app/BudgetingPage'

function NotFoundPage() {
  return (
    <main className="app-not-found">
      <h1>Page not found</h1>
      <p>The requested Pocket Ledger page does not exist.</p>
      <Link className="ledger-button ledger-button-primary" to="/dashboard">
        Return to Dashboard
      </Link>
    </main>
  )
}

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<Navigate to="/dashboard" replace />} />
        <Route path="/dashboard" element={<DashboardPage />} />
        <Route path="/add-transaction" element={<AddTransactionPage />} />
        <Route path="/history" element={<HistoryPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="/budgeting" element={<BudgetingPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  )
}

function App() {
  return (
    <BrowserRouter basename="/ui-shell">
      <AppRoutes />
    </BrowserRouter>
  )
}

export default App
