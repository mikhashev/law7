-- Flattened superscripts in the February 2026 public backup. Each guard identifies
-- one imported row. A different title, body, version or occupied destination
-- leaves the row untouched. Existing IDs and import provenance are preserved.
-- Sources are electronic editions of the Collection of Legislation of the Russian Federation.
-- 214.2.1: https://www.szrf.ru/api/issues/document?volid=1002010031000&nd=22
-- 284.2.1: https://www.szrf.ru/api/issues/document?volid=1002016001010&nd=16
-- 333.32.1: https://www.szrf.ru/api/issues/document?volid=1002010015000&nd=2
-- 333.32.2: https://www.szrf.ru/api/issues/document?volid=1002013048000&nd=9
-- 333.32.3: https://www.szrf.ru/api/issues/document?volid=1002017011000&nd=3
-- 333.32.4: https://www.szrf.ru/api/issues/document?volid=1002021049010&nd=5
-- 346.25.1: https://www.szrf.ru/api/issues/document?volid=1002012026000&nd=14
-- 1244.1: https://www.szrf.ru/api/issues/document?volid=1002017047000&nd=7
-- 1244.2: https://www.szrf.ru/api/issues/document?volid=1002024031000&nd=5
WITH corrections(code_id, old_number, new_number, record_date, title_md5, body_md5) AS (
  VALUES
    ('NK_RF_2', '2142.1', '214.2.1', DATE '2000-07-31', '509e524b06682ca17224b5096d71f3b8', '63cac35b76714c5b45c222c4102af684'),
    ('NK_RF_2', '2842.1', '284.2.1', DATE '2000-07-31', '2c289e3021fea3794de14bf58df87dc7', 'ea9f872d0f50bda7fe1c3157178672af'),
    ('NK_RF_2', '33332.1', '333.32.1', DATE '2000-07-31', 'f298e5fdbdc9736193083e55cce26d4a', 'b6d65f0ac812883b61723d284cc8a90b'),
    ('NK_RF_2', '33332.2', '333.32.2', DATE '2000-07-31', '5f6a11ff7f476715019d005ff264abba', 'b452f050e6bf93dbc42cb8aa216aa6ce'),
    ('NK_RF_2', '33332.3', '333.32.3', DATE '2000-07-31', '1bcb07ee4cf2a97b97c950c7c9c053af', '5f3277be220dd085c94c570a491eb807'),
    ('NK_RF_2', '33332.4', '333.32.4', DATE '2000-07-31', '122f6b76e40acb8f81112316b2e30f4e', '3673cdeb4a11fd1082cafd7b468fc592'),
    ('NK_RF_2', '34625.1', '346.25.1', DATE '2000-07-31', 'e16815def9020dcbf92198091b093fde', '3f10084d80d42b2d7f74b8fa56f83da1'),
    ('GK_RF_4', '12441', '1244.1', DATE '1994-11-30', '26156f2a050b136393a99f280e68c4d4', '4862d3583394f065e4140fc51561614d'),
    ('GK_RF_4', '12442', '1244.2', DATE '1994-11-30', 'c2e503e69b4448236d85c6fbe6c58806', '5943fde0463c770de27c8f1e1b1d3080')
), audited AS (
  SELECT v.id, v.article_number, v.article_title, c.new_number,
         c.new_number = '346.25.1' AS repealed,
         -- The first paragraph contains both article-level notes. Every later
         -- paragraph belongs to a neighbouring chapter in this specific row.
         split_part(v.article_text, E'\n\n', 1) AS repeal_note
  FROM code_article_versions v
  JOIN corrections c ON v.code_id = c.code_id AND v.article_number = c.old_number
  WHERE v.source = 'kremlin.ru' AND v.version_date = c.record_date
    AND v.is_current AND NOT v.is_repealed
    AND md5(v.article_title) = c.title_md5 AND md5(v.article_text) = c.body_md5
    AND NOT EXISTS (
      SELECT 1 FROM code_article_versions dest
      WHERE dest.code_id = c.code_id AND dest.article_number = c.new_number
    )
)
UPDATE code_article_versions v
SET article_number = a.new_number,
    article_title = 'Статья ' || a.new_number ||
      CASE WHEN a.repealed THEN '. Утратила силу.'
           ELSE substr(a.article_title, length('Статья ' || a.article_number) + 1) END,
    article_text = CASE WHEN a.repealed THEN a.repeal_note ELSE v.article_text END,
    text_hash = CASE WHEN a.repealed THEN md5(a.repeal_note) ELSE v.text_hash END,
    is_repealed = a.repealed
FROM audited a
WHERE v.id = a.id;
