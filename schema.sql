-- KPSS Habercim PostgreSQL / Supabase Şeması
CREATE TABLE IF NOT EXISTS postings (
  id TEXT PRIMARY KEY,
  institution TEXT NOT NULL,
  title TEXT NOT NULL,
  source TEXT NOT NULL,
  city TEXT NOT NULL,
  contract_type TEXT NOT NULL,
  start_date DATE NOT NULL,
  end_date DATE NOT NULL,
  interview BOOLEAN DEFAULT FALSE,
  notice TEXT,
  notice_note TEXT,
  official_url TEXT NOT NULL,
  positions JSONB NOT NULL,
  updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS active_sessions (
  session_id TEXT PRIMARY KEY,
  last_seen TIMESTAMPTZ DEFAULT NOW()
);
