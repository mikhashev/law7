-- These rows in the public 2026-02-11 backup contain an explicit publisher's
-- notice repealing the entire article. The dated control texts and act numbers
-- are in scripts/test/fixtures/article_audit/{civil,labor}.json.
-- Keep the latest stored row accessible. The date on the repealing act alone
-- cannot establish its effective date.
WITH verified(code_id, article_number, body_md5) AS (
  VALUES
    ('GK_RF', '91', '4eb85120d94af5b353e6f8a6278bae9c'),
    ('GK_RF', '103', '4eb85120d94af5b353e6f8a6278bae9c'),
    ('GK_RF', '115', '62142a3da45735d41d2bd0d20e280ee1'),
    ('GK_RF', '123.13', '6d7a221b391c41a465a597dd8e2196b0'),
    ('GK_RF', '138', '5e956113e63687bbeae3a039577a8d6b'),
    ('GK_RF', '139', '5e956113e63687bbeae3a039577a8d6b'),
    ('GK_RF', '270', '58857b222d91c161a9490937a5daa284'),
    ('GK_RF', '283', 'b02d7eec289bd0fbf36e9ebd601d98b4'),
    ('GK_RF', '293', 'f9d86062e9bc5d65dd4d277f063745e1'),
    ('GK_RF', '369', '4042973506f9390e416337ab6613aa09'),
    ('TK_RF', '7', 'aec3732bc5c114925e4cbbbdf46b86ba'),
    ('TK_RF', '85', '73d8e0c836fb6bd9a6817138bb6304f4'),
    ('TK_RF', '98', 'aec3732bc5c114925e4cbbbdf46b86ba'),
    ('TK_RF', '175', 'a92a048c692eb6453e4ad77b9e063e14'),
    ('TK_RF', '360', 'a19280ae2363e0a2eaa163bfb9d80654')
)
UPDATE code_article_versions AS v
SET is_repealed = TRUE
FROM verified AS a
WHERE v.code_id = a.code_id AND v.article_number = a.article_number
  AND v.source = 'kremlin.ru' AND v.is_current AND NOT v.is_repealed
  AND md5(v.article_text) = a.body_md5;
