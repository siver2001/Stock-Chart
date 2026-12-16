// Lazy-loaded Supabase client: keeps @supabase/supabase-js (~230KB) out of the initial critical bundle!
// Synchronous helpers (isCloudEnabled, getSyncKey, setSyncKey, getDeviceId) remain 0ms instant.

const DEFAULT_SUPABASE_URL = 'https://eaxxqgjcxwysftflgqlm.supabase.co'
const DEFAULT_SUPABASE_ANON_KEY = 'sb_publishable_f_kD5wsipKmlCCWDkqDyGA_tR8APss_'

const supabaseUrl = import.meta.env.VITE_SUPABASE_URL || DEFAULT_SUPABASE_URL
const supabaseAnonKey = import.meta.env.VITE_SUPABASE_ANON_KEY || DEFAULT_SUPABASE_ANON_KEY

export const isCloudEnabled = () => {
  return (
    typeof supabaseUrl === 'string' &&
    supabaseUrl.trim().length > 0 &&
    !supabaseUrl.includes('your-project-id') &&
    typeof supabaseAnonKey === 'string' &&
    supabaseAnonKey.trim().length > 0 &&
    !supabaseAnonKey.includes('your-anon-key')
  )
}

let _clientInstance = null
let _clientPromise = null

export async function getSupabaseClient() {
  if (!isCloudEnabled()) return null
  if (_clientInstance) return _clientInstance
  if (!_clientPromise) {
    _clientPromise = import('@supabase/supabase-js')
      .then(({ createClient }) => {
        _clientInstance = createClient(supabaseUrl, supabaseAnonKey, {
          auth: {
            persistSession: true,
            autoRefreshToken: true,
          },
        })
        return _clientInstance
      })
      .catch((err) => {
        console.warn('[Supabase] Lazy load failed:', err)
        _clientPromise = null
        return null
      })
  }
  return _clientPromise
}

export const SYNC_KEY_STORAGE = 'vn_stock_sync_key'
export const DEFAULT_SYNC_KEY = 'default_user'

export const getSyncKey = () => {
  try {
    const key = localStorage.getItem(SYNC_KEY_STORAGE)
    if (key && key.trim()) {
      return key.trim()
    }
    return DEFAULT_SYNC_KEY
  } catch (err) {
    console.warn('[Supabase] Không thể truy cập localStorage để lấy Sync Key:', err)
    return DEFAULT_SYNC_KEY
  }
}

export const setSyncKey = (newKey) => {
  try {
    const trimmed = (newKey || '').trim()
    if (!trimmed || trimmed === DEFAULT_SYNC_KEY) {
      localStorage.setItem(SYNC_KEY_STORAGE, DEFAULT_SYNC_KEY)
    } else {
      localStorage.setItem(SYNC_KEY_STORAGE, trimmed)
    }
    return getSyncKey()
  } catch (err) {
    console.warn('[Supabase] Không thể lưu Sync Key vào localStorage:', err)
    return DEFAULT_SYNC_KEY
  }
}

export const getDeviceId = () => {
  return getSyncKey()
}
