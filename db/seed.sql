-- =====================================
-- Seed data for Inclusify
-- =====================================

-- 1) Source (guidelines)
INSERT INTO guideline_sources (name, publisher, url, last_reviewed_at)
VALUES (
  'Inclusive language guideline (demo)',
  'Inclusify',
  'https://example.com/guideline',
  NOW()
);

-- 2) Admin user (demo)
INSERT INTO users (email, role, locale, consent_store_text)
VALUES ('admin@demo.org', 'site_admin', 'he', FALSE);

-- 4) Glossary terms (demo)
INSERT INTO glossary_terms (language, term, definition, inclusive_alternative, tags, source_id)
SELECT
  'he',
  'להט"ב',
  'ראשי תיבות לקהילה הגאה.',
  'קהילה גאה',
  '["community","hebrew"]'::jsonb,
  s.source_id
FROM guideline_sources s
WHERE s.name='Inclusive language guideline (demo)';

-- 5) Forum cold-seed (T-C1.6, AC-C6): fixed UUIDs + ON CONFLICT DO NOTHING so
-- re-running this file (e.g. local reset) never duplicates rows. These demo
-- accounts have no password_hash — they never log in, they only author seed content.
INSERT INTO users (user_id, email, role, full_name, locale, consent_store_text)
VALUES
  ('99999999-0000-0000-0000-000000000001', 'maya@inclusify-demo.org', 'user', 'Maya Cohen', 'en', FALSE),
  ('99999999-0000-0000-0000-000000000002', 'noa@inclusify-demo.org', 'user', 'Noa Levi', 'he', FALSE),
  ('99999999-0000-0000-0000-000000000003', 'yuval@inclusify-demo.org', 'user', 'Yuval Mizrahi', 'en', FALSE)
ON CONFLICT (user_id) DO NOTHING;

INSERT INTO forum_posts (post_id, user_id, title, body)
VALUES
  ('99999999-0001-0000-0000-000000000001', '99999999-0000-0000-0000-000000000001',
   'Welcoming everyone to the forum!',
   'Hi all, excited to see this space open up. Feel free to share resources, ask questions about inclusive terminology, or just introduce yourselves. Looking forward to learning together!'),
  ('99999999-0001-0000-0000-000000000002', '99999999-0000-0000-0000-000000000002',
   'טרמינולוגיה מכילה - מאיפה מתחילים?',
   'שלום לכולם! אני מתעניינת בשימוש נכון ומכבד בשפה כשמדברים על זהות מגדרית ונטייה מינית. יש למישהו טיפים למקורות טובים בעברית?'),
  ('99999999-0001-0000-0000-000000000003', '99999999-0000-0000-0000-000000000003',
   'Suggestion: a short "they/them" usage guide',
   'Would love to see a short guide on singular they/them usage in academic writing — happy to help draft one if there''s interest.'),
  ('99999999-0001-0000-0000-000000000004', '99999999-0000-0000-0000-000000000001',
   'Reminder: be kind, we''re all learning',
   'This is a space for growth, not gotchas. If you spot outdated language in a post, feel free to gently suggest an alternative instead of calling someone out.')
ON CONFLICT (post_id) DO NOTHING;

INSERT INTO forum_comments (comment_id, post_id, user_id, body)
VALUES
  ('99999999-0002-0000-0000-000000000001', '99999999-0001-0000-0000-000000000001', '99999999-0000-0000-0000-000000000002',
   'So glad this exists! Been waiting for a space like this.'),
  ('99999999-0002-0000-0000-000000000002', '99999999-0001-0000-0000-000000000001', '99999999-0000-0000-0000-000000000003',
   'Same here — thanks for setting this up, Maya.'),
  ('99999999-0002-0000-0000-000000000003', '99999999-0001-0000-0000-000000000002', '99999999-0000-0000-0000-000000000001',
   'יש כמה מדריכים טובים בעמוד המילון של האתר, שווה להתחיל שם.'),
  ('99999999-0002-0000-0000-000000000004', '99999999-0001-0000-0000-000000000002', '99999999-0000-0000-0000-000000000003',
   'מסכים עם מאיה, וגם כדאי לעקוב אחרי עדכוני מינוח כי השפה משתנה עם הזמן.'),
  ('99999999-0002-0000-0000-000000000005', '99999999-0001-0000-0000-000000000003', '99999999-0000-0000-0000-000000000002',
   'This would be super useful, especially for thesis writers.'),
  ('99999999-0002-0000-0000-000000000006', '99999999-0001-0000-0000-000000000004', '99999999-0000-0000-0000-000000000003',
   'Well said. Assuming good intent goes a long way.')
ON CONFLICT (comment_id) DO NOTHING;
