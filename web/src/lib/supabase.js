// Supabase is used only for login. Pantry data still goes through our API (src/api/client.js).
import { createClient } from '@supabase/supabase-js'

const url = import.meta.env.VITE_SUPABASE_URL
const publishableKey = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY

/** null when web/.env.local doesn't have the Supabase settings; the login screen says so. */
export const supabase = url && publishableKey ? createClient(url, publishableKey) : null
