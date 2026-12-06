CREATE TABLE IF NOT EXISTS entity_package_overview (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  checked_at TEXT NOT NULL,
  data TEXT NOT NULL
);
