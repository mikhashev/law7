-- Repair two specific imports in the 2026-02-11 public backup. Checked against
-- the dated TK_RF text cited in scripts/test/fixtures/article_audit/labor.json.
BEGIN;

-- Serialize with imports and concurrent migration runs while checking whether
-- either destination already holds a locally maintained version.
LOCK TABLE code_article_versions IN SHARE ROW EXCLUSIVE MODE;

-- Both the heading and the reference at the end of the single paragraph lost
-- their proper separators during import. Preserve the existing row's identity.
UPDATE code_article_versions AS v
SET article_number = '336.3',
    article_title = replace(v.article_title, 'Статья 3.363.', 'Статья 336.3.'),
    article_text = replace(v.article_text, 'статьей 3362', 'статьей 336.2'),
    text_hash = md5(replace(v.article_text, 'статьей 3362', 'статьей 336.2'))
WHERE v.code_id = 'TK_RF'
  AND v.article_number = '3.363'
  AND v.source = 'kremlin.ru'
  AND v.version_date = DATE '2001-12-30'
  AND v.article_title = 'Статья 3.363. Дополнительные основания прекращения трудового договора с руководителем, заместителем руководителя научной организации'
  AND md5(v.article_text) = '64d75f2baabc2f0064882f6c279813f9'
  AND NOT EXISTS (
    SELECT 1 FROM code_article_versions AS dest
    WHERE dest.code_id = v.code_id AND dest.article_number = '336.3'
  );

-- Article 398 ends after the definition of a strike. The following damaged
-- heading and seven paragraphs belong to Article 399. Reuse the stored bodies,
-- including the editorial notes, and retain their source and snapshot dates.
WITH boundary(marker) AS (
  VALUES (E'\n\nя 399. Выдвижение требований работников и их представителей\n\n')
), parts AS (
  SELECT v.*, split_part(v.article_text, marker, 1) AS body_398,
         split_part(v.article_text, marker, 2) AS body_399
  FROM code_article_versions AS v CROSS JOIN boundary
  WHERE v.code_id = 'TK_RF'
    AND v.article_number = '398'
    AND v.source = 'kremlin.ru'
    AND v.version_date = DATE '2001-12-30'
    AND v.article_title = 'Статья 398. Основные понятия'
    AND v.is_current AND NOT v.is_repealed AND v.repealed_date IS NULL
    AND md5(v.article_text) = '5875864af334a34ae5ec8e52ad51463c'
    AND NOT EXISTS (
      SELECT 1 FROM code_article_versions AS dest
      WHERE dest.code_id = v.code_id AND dest.article_number = '399'
    )
), added AS (
  INSERT INTO code_article_versions (
    code_id, article_number, version_date, article_text, article_title,
    amendment_eo_number, amendment_date, is_current, is_repealed, repealed_date,
    text_hash, created_at, source
  )
  SELECT code_id, '399', version_date, body_399,
         'Статья 399. Выдвижение требований работников и их представителей',
         amendment_eo_number, amendment_date, is_current, is_repealed, repealed_date,
         md5(body_399), created_at, source
  FROM parts
  WHERE md5(body_398) = 'a384c2b3cace1182a1f27c3d2b823827'
    AND md5(body_399) = 'be24f008097b2d0fd7bad755da40ae6e'
  RETURNING code_id, version_date
)
UPDATE code_article_versions AS v
SET article_text = p.body_398, text_hash = md5(p.body_398)
FROM parts AS p JOIN added USING (code_id, version_date)
WHERE v.id = p.id;

COMMIT;
