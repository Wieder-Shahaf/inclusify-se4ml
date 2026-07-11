-- 009: profile avatar. Adds users.photo_url (relative serve path set by
-- POST /api/v1/users/me/avatar). Applied idempotently at backend startup by
-- _migrate_user_photo() in app/main.py; this file is the canonical record.
ALTER TABLE users ADD COLUMN IF NOT EXISTS photo_url TEXT;
