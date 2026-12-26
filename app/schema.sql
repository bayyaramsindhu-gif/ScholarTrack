CREATE TABLE IF NOT EXISTS students (
  id INTEGER PRIMARY KEY,
  full_name TEXT NOT NULL,
  email TEXT NOT NULL UNIQUE COLLATE NOCASE,
  password_hash TEXT NOT NULL,
  college TEXT NOT NULL,
  course TEXT NOT NULL,
  year INTEGER NOT NULL CHECK (year BETWEEN 1 AND 5),
  marks_type TEXT NOT NULL CHECK (marks_type IN ('percentage','cgpa')),
  marks REAL NOT NULL CHECK (marks BETWEEN 0 AND 100),
  percentage_equivalent REAL CHECK (percentage_equivalent BETWEEN 0 AND 100),
  income INTEGER NOT NULL CHECK (income >= 0),
  category TEXT NOT NULL,
  state TEXT NOT NULL,
  CHECK (marks_type = 'percentage' OR marks <= 10)
);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
  expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS scholarships (
  id INTEGER PRIMARY KEY,
  slug TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  provider TEXT NOT NULL,
  description TEXT NOT NULL,
  benefit TEXT NOT NULL,
  amount INTEGER NOT NULL CHECK (amount >= 0),
  min_percentage REAL CHECK (min_percentage BETWEEN 0 AND 100),
  max_income INTEGER CHECK (max_income >= 0),
  courses TEXT NOT NULL DEFAULT '[]',
  years TEXT NOT NULL DEFAULT '[]',
  categories TEXT NOT NULL DEFAULT '[]',
  states TEXT NOT NULL DEFAULT '[]',
  manual_checks TEXT NOT NULL DEFAULT '[]',
  application_deadline TEXT NOT NULL,
  verification_deadline TEXT NOT NULL,
  url TEXT NOT NULL CHECK (url LIKE 'https://%'),
  is_demo INTEGER NOT NULL DEFAULT 1 CHECK (is_demo IN (0,1)),
  source_url TEXT,
  extra_sources TEXT NOT NULL DEFAULT '[]',
  deadline_source_url TEXT,
  last_verified TEXT,
  verification_notes TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS scholarship_documents (
  id INTEGER PRIMARY KEY,
  scholarship_id INTEGER NOT NULL REFERENCES scholarships(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  UNIQUE (scholarship_id, name)
);
CREATE TABLE IF NOT EXISTS applications (
  id INTEGER PRIMARY KEY,
  student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
  scholarship_id INTEGER NOT NULL REFERENCES scholarships(id) ON DELETE CASCADE,
  submitted_on TEXT,
  college_verified INTEGER NOT NULL DEFAULT 0 CHECK (college_verified IN (0,1)),
  UNIQUE (student_id, scholarship_id)
);
-- A row means "this student has this document ready".
CREATE TABLE IF NOT EXISTS document_progress (
  student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
  document_id INTEGER NOT NULL REFERENCES scholarship_documents(id) ON DELETE CASCADE,
  PRIMARY KEY (student_id, document_id)
);
