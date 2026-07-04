-- 008: Forum tables (Epic C foundation — T-C1.1/T-C1.2/T-C1.3/T-C1.4/T-C1.5).
-- One migration for the whole forum data model so parallel feature work
-- builds against a frozen schema. Mirrored in db/schema.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS forum_posts (
  post_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,

  title TEXT NOT NULL CHECK (char_length(title) BETWEEN 1 AND 200),
  body  TEXT NOT NULL CHECK (char_length(body)  BETWEEN 1 AND 10000),

  media_ref  TEXT,
  media_type TEXT CHECK (media_type IN ('image','video')),

  created_at TIMESTAMP NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_forum_posts_created ON forum_posts(created_at DESC);

CREATE TABLE IF NOT EXISTS forum_comments (
  comment_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  post_id UUID NOT NULL REFERENCES forum_posts(post_id) ON DELETE CASCADE,
  user_id UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,

  body TEXT NOT NULL CHECK (char_length(body) BETWEEN 1 AND 5000),

  media_ref  TEXT,
  media_type TEXT CHECK (media_type IN ('image','video')),

  created_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_forum_comments_post ON forum_comments(post_id, created_at);

-- Polymorphic target (post/comment) — integrity enforced in app code;
-- UNIQUE gives one reaction per user per target (toggle = upsert/delete).
CREATE TABLE IF NOT EXISTS forum_reactions (
  reaction_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,

  target_type TEXT NOT NULL CHECK (target_type IN ('post','comment')),
  target_id UUID NOT NULL,
  reaction TEXT NOT NULL CHECK (reaction IN ('like','dislike')),

  created_at TIMESTAMP NOT NULL DEFAULT NOW(),

  UNIQUE(user_id, target_type, target_id)
);
CREATE INDEX IF NOT EXISTS idx_forum_reactions_target ON forum_reactions(target_type, target_id);

CREATE TABLE IF NOT EXISTS direct_messages (
  message_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  sender_id    UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
  recipient_id UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,

  body TEXT NOT NULL CHECK (char_length(body) BETWEEN 1 AND 5000),

  media_ref  TEXT,
  media_type TEXT CHECK (media_type IN ('image','video')),

  created_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_dm_conversation
  ON direct_messages(sender_id, recipient_id, created_at);
CREATE INDEX IF NOT EXISTS idx_dm_recipient
  ON direct_messages(recipient_id, created_at);

CREATE TABLE IF NOT EXISTS forum_notifications (
  notification_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,

  type TEXT NOT NULL CHECK (type IN ('dm','reaction')),
  payload JSONB NOT NULL DEFAULT '{}'::jsonb,

  read_at TIMESTAMP,
  created_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_forum_notifications_user
  ON forum_notifications(user_id, created_at DESC);

COMMIT;
