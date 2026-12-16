-- The February 2026 backup embeds the end of Civil Code I in the seventh
-- paragraph of GK_RF 451. That paragraph repeats the end of 451, followed by
-- complete articles 452 and 453 and the signature. The standalone 453 is
-- incomplete. Compare articles 451–453 in the 8 August 2024 edition:
-- https://mizo.kho.gov.ru/wp-content/uploads/2024/09/grazhdanskij-kodeks-rossijskoj-federaczii-chast-pervaya.pdf#page=239
--
-- Recover the text from the stored Kremlin import. Require the two audited
-- bodies, an empty destination and matching digests of all three outputs.
-- The original dates identify imported records, not the dates the wording
-- took effect. Keep both existing row IDs and their metadata.
WITH audited AS (
    SELECT a.id AS id451, b.id AS id453, a.code_id, a.version_date, a.source,
           a.amendment_eo_number, a.amendment_date, a.created_at,
           string_to_array(a.article_text, E'\n\n') AS paragraphs
    FROM code_article_versions a
    JOIN code_article_versions b
      ON b.code_id = a.code_id AND b.version_date = a.version_date
    WHERE a.code_id = 'GK_RF' AND a.article_number = '451' AND b.article_number = '453'
      AND a.version_date = DATE '1994-11-30'
      AND a.source = 'kremlin.ru' AND b.source = 'kremlin.ru'
      AND a.is_current AND b.is_current AND NOT a.is_repealed AND NOT b.is_repealed
      AND md5(a.article_text) = 'f460c4c90ecd412ef5ac9cc26d98a17a'
      AND md5(b.article_text) = '1c844d4aa25e1ba97ac906b66ac1b208'
      AND NOT EXISTS (
          SELECT 1 FROM code_article_versions dest
          WHERE dest.code_id = a.code_id AND dest.article_number = '452'
      )
    FOR UPDATE OF a, b
), boundaries AS (
    SELECT audited.*,
           'Статья 452. Порядок изменения и расторжения договора' AS title452,
           'Статья 453. Последствия изменения и расторжения договора' AS title453
    FROM audited
), parts AS (
    SELECT boundaries.*,
           -- Paragraph 6 ends mid-sentence. Paragraph 8 continues it and the
           -- remaining separate paragraphs complete 451 without duplication.
           array_to_string(paragraphs[1:5], E'\n\n') || E'\n\n' ||
           paragraphs[6] || ' ' || array_to_string(paragraphs[8:11], E'\n\n') AS body451,
           split_part(split_part(paragraphs[7], title452, 2), title453, 1) AS raw452,
           split_part(split_part(paragraphs[7], title453, 2), 'Президент Российской Федерации', 1) AS raw453
    FROM boundaries
), recovered AS (
    SELECT parts.*,
           regexp_replace(raw452, '([.)])([2-5]\.)', E'\\1\n\n\\2', 'g') AS body452,
           replace(replace(
               regexp_replace(raw453, '([.)])([2-5]\.)', E'\\1\n\n\\2', 'g'),
               '.В случае', E'.\n\nВ случае'),
               '.(Пункт', E'.\n\n(Пункт') AS body453
    FROM parts
), checked AS (
    SELECT * FROM recovered
    WHERE md5(body451) = '8a4d8030493e14bf652e9ec36efca814'
      AND md5(body452) = '0293eac5ae5bdc125f32b6102614fd00'
      AND md5(body453) = 'add19bdb483b71276da65731da43e5e9'
), inserted AS (
    INSERT INTO code_article_versions (
        code_id, article_number, version_date, article_text, article_title,
        amendment_eo_number, amendment_date, is_current, is_repealed, text_hash, created_at, source
    )
    SELECT code_id, '452', version_date, body452, title452,
           amendment_eo_number, amendment_date, true, false, md5(body452), created_at, source
    FROM checked
    ON CONFLICT (code_id, article_number, version_date) DO NOTHING
    RETURNING id
)
UPDATE code_article_versions v
SET article_text = CASE WHEN v.id = c.id451 THEN c.body451 ELSE c.body453 END,
    text_hash = md5(CASE WHEN v.id = c.id451 THEN c.body451 ELSE c.body453 END)
FROM checked c, inserted
WHERE v.id IN (c.id451, c.id453);
