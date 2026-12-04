import axios from 'axios'

const api = axios.create({ baseURL: '/api' })

export default api

export interface Source {
  id: number
  name: string
  default_fee_percent: number | null
  clearing_days: number | null
  created_at: string
}

export interface BankAccount {
  id: number
  name: string
  created_at: string
}

export interface Entry {
  id: number
  project_client_name: string
  gross_amount: number
  gross_currency: string
  fx_rate: number | null
  platform_fee: number
  withdrawal_fee: number
  net_income: number
  source_id: number | null
  bank_account_id: number | null
  status: string
  date_received: string | null
  date_available: string | null
  date_expiry: string | null
  current_location: string | null
  date_withdrawn: string | null
  date_cleared: string | null
  invoice_ref: string | null
  notes: string | null
  created_at: string
  updated_at: string
  source: Source | null
  bank_account: BankAccount | null
}

export interface EntryPayload {
  project_client_name: string
  gross_amount: number
  gross_currency: string
  fx_rate: number | null
  platform_fee: number
  withdrawal_fee: number
  source_id: number | null
  bank_account_id: number | null
  status: string
  date_received: string | null
  date_available: string | null
  date_expiry: string | null
  current_location: string | null
  date_withdrawn: string | null
  date_cleared: string | null
  invoice_ref: string | null
  notes: string | null
}

export interface DashboardData {
  total_gross_all_time: number
  total_net_all_time: number
  total_fees_all_time: number
  gross_this_month: number
  net_this_month: number
  fees_this_month: number
  cleared_this_month: number
  platform_fees_this_month: number
  withdrawal_fees_this_month: number
  per_source_breakdown: { source_name: string; total_gross: number; total_net: number; entry_count: number; total_fees: number; fee_pct: number }[]
  status_counts: { pending: number; available: number; withdrawn: number; in_bank: number }
  pending_net: number
  available_net: number
  withdrawn_net: number
  in_bank_net: number
  avg_days_to_clear: number
  avg_days_per_source: { source_name: string; avg_days: number }[]
  missing_rate_count: number
  base_currency: string
  available_overdue_amount: number
  available_overdue_days: number
  expiry_warnings: { date: string; net: number; currency: string; label: string }[]
  month: string
  month_entry_count: number
  month_platform_fees: number
  month_withdrawal_fees: number
  month_pending_net: number
  month_available_net: number
  month_withdrawn_net: number
  month_in_bank_net: number
  month_ready_source: string | null
  avg_days_earned_to_bank: number
  available_entries: { id: number; title: string; source_name: string; amount: number; days_available: number }[]
}

export interface Settings {
  id: number
  base_currency: string
}

export const entriesApi = {
  list: (params?: Record<string, string>) => api.get<Entry[]>('/entries', { params }),
  get: (id: number) => api.get<Entry>(`/entries/${id}`),
  create: (data: EntryPayload) => api.post<Entry>('/entries', data),
  update: (id: number, data: Partial<EntryPayload>) => api.put<Entry>(`/entries/${id}`, data),
  delete: (id: number) => api.delete(`/entries/${id}`),
}

export const sourcesApi = {
  list: () => api.get<Source[]>('/sources'),
  create: (name: string) => api.post<Source>('/sources', { name }),
  update: (id: number, patch: Partial<Pick<Source, 'name' | 'default_fee_percent' | 'clearing_days'>>) =>
    api.patch<Source>(`/sources/${id}`, patch),
  delete: (id: number) => api.delete(`/sources/${id}`),
}

export const banksApi = {
  list: () => api.get<BankAccount[]>('/bank-accounts'),
  create: (name: string) => api.post<BankAccount>('/bank-accounts', { name }),
  delete: (id: number) => api.delete(`/bank-accounts/${id}`),
}

export const dashboardApi = {
  get: (month?: string) => api.get<DashboardData>('/dashboard', { params: month ? { month } : undefined }),
}

export const settingsApi = {
  get: () => api.get<Settings>('/settings'),
  update: (base_currency: string) => api.put<Settings>('/settings', { base_currency }),
}

export interface BackupInfo {
  name: string
  size: number
  created_at: string
}

export interface ImportPreview {
  token: string
  kind: 'json' | 'sqlite'
  exported_at: string | null
  app_version: string | null
  file: { entries: number; sources: number; bank_accounts: number; first_date: string | null; last_date: string | null }
  current: { entries: number; sources: number; bank_accounts: number }
  merge: { new: number; duplicates: number }
}

export interface ImportResult {
  added: number
  skipped: number
  safety_snapshot: string | null
}

export const dataApi = {
  previewFile: (file: File) =>
    api.post<ImportPreview>('/data/import/preview', file, { headers: { 'Content-Type': 'application/octet-stream' } }),
  previewSnapshot: (name: string) => api.post<ImportPreview>('/data/import/preview', null, { params: { snapshot: name } }),
  applyImport: (token: string, mode: 'merge' | 'replace') => api.post<ImportResult>('/data/import/apply', { token, mode }),
  backups: () => api.get<{ directory: string; backups: BackupInfo[] }>('/data/backups'),
  createBackup: () => api.post<{ name: string }>('/data/backups'),
}
