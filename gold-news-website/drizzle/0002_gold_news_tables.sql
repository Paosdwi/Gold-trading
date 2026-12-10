DROP TABLE IF EXISTS entry_details;
--> statement-breakpoint
DROP TABLE IF EXISTS entries;
--> statement-breakpoint
CREATE TABLE quotes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  key TEXT NOT NULL,
  name TEXT NOT NULL,
  price REAL,
  change REAL,
  change_percent REAL,
  high REAL,
  low REAL,
  as_of TEXT,
  fetched_at INTEGER NOT NULL
);
--> statement-breakpoint
CREATE TABLE chart_points (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  date TEXT NOT NULL,
  close REAL NOT NULL
);
--> statement-breakpoint
CREATE TABLE articles (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL,
  title TEXT NOT NULL,
  summary TEXT NOT NULL,
  category TEXT NOT NULL,
  impact TEXT NOT NULL,
  strength INTEGER NOT NULL DEFAULT 1,
  nature TEXT NOT NULL,
  impact_note TEXT NOT NULL,
  what_changed TEXT,
  vs_before TEXT,
  source_name TEXT NOT NULL,
  source_url TEXT NOT NULL,
  freshness TEXT,
  fetched_at INTEGER NOT NULL
);
