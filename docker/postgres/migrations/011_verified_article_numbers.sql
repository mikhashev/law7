-- February 2026 backup. Each official heading and answer was checked against
-- the Collection of Legislation of the Russian Federation. The saved UPK 28.1
-- contains only editorial notes. Its 2018 title comes from 533-ФЗ:
-- https://www.szrf.ru/api/issues/document?volid=1002018053010&nd=60
-- GRK_RF 8.1: https://www.szrf.ru/api/issues/document?volid=1002006052000&nd=41
-- GRK_RF 8.2: https://www.szrf.ru/api/issues/document?volid=1002015001010&nd=38
-- GRK_RF 8.3: https://www.szrf.ru/api/issues/document?volid=1002016027020&nd=150
-- UPK_RF 28.1: https://www.szrf.ru/api/issues/document?volid=1002010001000&nd=4
-- UPK_RF 40.1: https://www.szrf.ru/api/issues/document?volid=1002007024000&nd=36
-- VZK_RF 8.3: https://www.szrf.ru/api/issues/document?volid=1002023032020&nd=5
-- GRK 8.1 ends mid-word in stored paragraph 13. Paragraphs 14–19 reproduce
-- parts 4–8 of GRK 6.1. The final note identifies the act that introduced 6.1.
-- Compare 199-ФЗ, art. 33, and 232-ФЗ, art. 1, which amended 6.1 and added 8.1:
-- https://www.szrf.ru/api/issues/document?volid=1002006001000&nd=158
-- https://www.szrf.ru/api/issues/document?volid=1002006052000&nd=41
WITH corrections(code_id, old_number, new_number, record_date, source, title_md5, body_md5) AS (
  VALUES
    ('GRK_RF', '81', '8.1', DATE '2004-12-29', 'government.ru', '418df0202b4323300cf31dfcd7b97396', '03bd67dcc1c9fed6fa7bb57730e63662'),
    ('GRK_RF', '82', '8.2', DATE '2004-12-29', 'government.ru', '01da77af4c78eaae6685b93f1da038f7', '002adee53df489e2c32c736a89d0a4e2'),
    ('GRK_RF', '83', '8.3', DATE '2004-12-29', 'government.ru', '6cc639f45ef44f546353419cd836f6bb', 'b2fecaa820745747f39217b3c825f3b1'),
    ('UPK_RF', '281', '28.1', DATE '2001-12-18', 'kremlin.ru', '8c1cecaad9b9ea44ad5759001943e424', '825f5eb1cb8be57b6b03623a457ce98b'),
    ('UPK_RF', '401', '40.1', DATE '2001-12-18', 'kremlin.ru', 'f7dd4381966c578288b6ae0d3be3ea79', 'a7f101ee740ff4ecbd9125b2a8a0f64b'),
    ('VZK_RF', '83', '8.3', DATE '1997-03-19', 'government.ru', '4877795bcf8a7cf905c39dc20c52aa19', 'fef52235edf430a94daac6b0e23aaa29')
), audited AS (
  SELECT v.id, c.new_number,
         'Статья ' || c.new_number || substr(v.article_title, length('Статья ' || c.old_number) + 1) AS title,
         c.code_id = 'GRK_RF' AND c.new_number = '8.1' AS trim_tail,
         CASE WHEN c.code_id = 'GRK_RF' AND c.new_number = '8.1'
           THEN array_to_string((string_to_array(v.article_text, E'\n\n'))[1:13], E'\n\n')
           ELSE v.article_text END AS body
  FROM code_article_versions v
  JOIN corrections c ON v.code_id = c.code_id AND v.article_number = c.old_number
  WHERE v.version_date = c.record_date AND v.source = c.source
    AND v.is_current AND NOT v.is_repealed
    AND md5(v.article_title) = c.title_md5 AND md5(v.article_text) = c.body_md5
    AND NOT EXISTS (
      SELECT 1 FROM code_article_versions dest
      WHERE dest.code_id = c.code_id AND dest.article_number = c.new_number
    )
)
UPDATE code_article_versions v
SET article_number = a.new_number,
    article_title = a.title,
    article_text = a.body,
    text_hash = CASE WHEN a.trim_tail THEN md5(a.body) ELSE v.text_hash END
FROM audited a
WHERE v.id = a.id
  AND (NOT a.trim_tail OR md5(a.body) = 'bacaedfa5ecff81c8a73973cbaaa7880');
