-- In the 2026-02-11 public backup four inserted KoAP articles lost a dot.
-- The preserved body of 8.2.1, for example, was returned for a query for 8.21.
-- Federal Law 141-ФЗ of 17 June 2019 introduced 8.2.1–8.2.3; Federal Law
-- 135-ФЗ of 6 June 2019 introduced 8.5.2. Preserve the superscript suffix
-- as a dotted component in both the lookup key and the heading.
--
-- The digests identify the audited bodies. A genuine 8.21 (atmospheric air)
-- or a locally edited record must never be renamed solely on its number.
WITH corrections(old_number, new_number, body_md5) AS (
  VALUES
    ('8.21', '8.2.1', '6ee47f856bafb4152655fd505184a2cb'),
    ('8.22', '8.2.2', 'a3dd6997c687f54f70f4c34fcd56d881'),
    ('8.23', '8.2.3', '2fc872d2a389a3a38d0a978279a25431'),
    ('8.52', '8.5.2', 'e13394b22fd4464cae484c4666419fdb')
)
UPDATE code_article_versions AS v
SET article_number = c.new_number,
    article_title = 'Статья ' || c.new_number ||
                    substr(v.article_title, length('Статья ' || c.old_number) + 1)
FROM corrections AS c
WHERE v.code_id = 'KoAP_RF'
  AND v.source = 'kremlin.ru'
  AND v.version_date = DATE '2001-12-30'
  AND v.article_number = c.old_number
  AND v.article_title LIKE 'Статья ' || c.old_number || '. %'
  AND md5(v.article_text) = c.body_md5
  AND NOT EXISTS (
    SELECT 1 FROM code_article_versions AS dest
    WHERE dest.code_id = v.code_id AND dest.article_number = c.new_number
  );
