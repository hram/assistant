CREATE TABLE IF NOT EXISTS rhythms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    rhythm_type TEXT NOT NULL DEFAULT 'soft' CHECK (rhythm_type IN ('soft', 'hard')),
    frequency_days INTEGER,
    weekdays TEXT,
    time_of_day TEXT,
    due_day_of_month INTEGER,
    remind_before_min INTEGER NOT NULL DEFAULT 30,
    last_done_at DATETIME,
    next_due_at DATETIME,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    notes TEXT,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS rhythm_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    rhythm_id INTEGER NOT NULL REFERENCES rhythms(id) ON DELETE CASCADE,
    done_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    comment TEXT
);

CREATE INDEX IF NOT EXISTS idx_rhythms_next_due ON rhythms(next_due_at) WHERE is_active = 1;
CREATE INDEX IF NOT EXISTS idx_rhythm_log_rhythm_id ON rhythm_log(rhythm_id);
