-- Recover 39 KoAP numbers in the public 2026-02-11 backup. Migration 005
-- covers four others. The January 9, 2026 text and page references are in
-- src/test/tools/koap-expanded-backup.test.ts. The two digests identify the
-- exact stored title and body, including whitespace. Keep record identities.
BEGIN;

LOCK TABLE code_article_versions IN SHARE ROW EXCLUSIVE MODE;

WITH corrections(id, old_number, new_number, title_md5, body_md5, repealed) AS (
  VALUES
    ('03041ca0-8b6c-471f-8c7e-def3df667a80'::uuid, '1.31', '1.3.1', '1134776c398b5e6ec6af31f1f1283572', '9bf18f7f70bad748ada4c2cf53d98906', false),
    ('a9f0a203-bd8f-42aa-a99c-dca8e37681d6'::uuid, '2.61', '2.6.1', 'df83b07c883141cae1647fdcd960ea15', '431facd436e4bac146b9a7b7c4224486', false),
    ('b4c341a9-52ae-431d-90e8-24c4cf8cef6c'::uuid, '2.62', '2.6.2', '4b55e36ffc037bd1cfef8b73ba83e506', 'b26175f11e533c5434251ace2ac48489', false),
    ('2c7b83c9-4ff0-4497-b24a-16b8fd39cbf5'::uuid, '4.11', '4.1.1', 'dd1d02a08081cccbb58fb0af8f74411d', 'ff58efa770fec32550edbf79bc23629e', false),
    ('e5f23698-f2cc-485d-afe8-52d1a940e4b3'::uuid, '4.12', '4.1.2', '7b48dbb6f74c52118648f7d34aed0adf', '8b7078c141721c1c4054c12e615b7a90', false),
    ('3dc468f3-c0bb-482b-8390-5fd06c05ca88'::uuid, '5.271', '5.27.1', '4eb28357ac9670cf129e93b6f786458e', '32cd4f1e206f9cde7f0ab4a1b08e54a4', false),
    ('560d1a37-3415-4ad5-b11c-6600a64c6b9b'::uuid, '5.272', '5.27.2', 'cf9b4d65dcd693c9ac1bd0bfecccd42e', '70b471cd334411de2050d7d31bfc3ee4', false),
    ('104d9312-8114-4587-bf80-de05cac35ebf'::uuid, '5.351', '5.35.1', '840468c60b00e04fa8d70514926d1183', '6cd83d1081aa0820cbe4e943e8eba3d0', false),
    ('65de2aa4-f9b9-4635-85ea-6fa653059b95'::uuid, '5.611', '5.61.1', 'c13d0b86da24d925a8df02c0abb8a2d1', 'dad0afbc23c1c299d13fbac5394408eb', false),
    ('30741c58-383b-4d78-9f3a-35082b675b7b'::uuid, '5.631', '5.63.1', '8611da9e24566bfae8d0b9a7a397149f', '152d5468eabcd0838f0ef13e9372d2d9', false),
    ('a91e8c83-daa9-4211-9a15-4451bab285e5'::uuid, '6.91', '6.9.1', 'c310847d7fc1897d76e67977437d7bda', 'f64ec428a3ecf2c83772a78eb174d296', false),
    ('7da7c664-7490-4be1-a0b6-ce5f240052e0'::uuid, '6.131', '6.13.1', 'a523799f49731c6f030a77b946661a6c', 'ca09b75ef0b9ad710c0f597b38d68432', false),
    ('4f32c40c-2ec6-4a81-ae9f-db26a6d7c6ca'::uuid, '6.161', '6.16.1', '637a42c64f41988dba910e3fc2a8434c', '03a899f12a99bb62ee5f38ba34356729', false),
    ('cc125a79-4ff2-48d2-a9a5-3c229d7c7a48'::uuid, '6.211', '6.21.1', '656e3633d559047d784eddc765164115', 'dfbed79a2b2e1a1bd019e9776385e96f', false),
    ('700fe30c-ed37-4d9e-aad2-8b1d382fb19c'::uuid, '6.212', '6.21.2', 'f53e6a40cece16a7e03091a4ee7f6e97', '52566721b95358811ea0123119515295', false),
    ('efb3e04d-ae4e-41c4-9918-cf3e9a3bdb19'::uuid, '7.141', '7.14.1', '7eddfce5390416ebe3ef66d774341da0', '20022c2f9aa7756323035ebdbcb731e6', false),
    ('7db0750c-78b1-46b1-842b-84276ea424f2'::uuid, '7.142', '7.14.2', 'bc6349a5bf24dad62c12349c4e920b74', 'e8900830f50a0a71172157239618ecf9', false),
    ('4126c704-55d2-4cc4-b477-328f24f5cd1c'::uuid, '7.151', '7.15.1', '8dec4462387fee9347c1aca1711ac2e3', 'e2a6ae6d8ad0583b56ba15386040f78b', false),
    ('e5fd476e-7e2a-4734-83a0-e4f5400410bc'::uuid, '7.231', '7.23.1', '1b1c1016242a08cce663187b14f1a988', '757a53f63b77e43c5b4fc94af1293ec6', true),
    ('8ea2c371-8a72-4338-8235-c63a06fe20b1'::uuid, '7.232', '7.23.2', '4f039f7768396825d63173481703ae83', '428de753f85f943f91899486710f3904', false),
    ('fa790365-b2fa-456c-b929-1bd1f64303ef'::uuid, '7.233', '7.23.3', 'bf2ed764bf13a1dc9637e5ce0dd97a70', '4b9dc967638f7d9ed4c77e4619685324', false),
    ('b2bcba8c-8386-4ebc-a10b-3710b8dd5673'::uuid, '7.271', '7.27.1', '57489740aa95edf32083880a11178805', '70989db7822550e62ed7c3a86d28f603', false),
    ('69a6ebc3-14de-445e-80eb-e44040d1a574'::uuid, '7.291', '7.29.1', 'f96593923fd4b33f3206f3978fd7d4e2', '21e38f9b6e4f3a83ef4f9ed713765a68', true),
    ('b2e6006a-7d12-412c-ae5a-ee42404fa780'::uuid, '7.292', '7.29.2', '3b409a284ea02544a0133766f81e47a3', '21e38f9b6e4f3a83ef4f9ed713765a68', true),
    ('58953812-eef4-47b8-9eff-b987804afffc'::uuid, '7.293', '7.29.3', 'ad02e6c30f9b118082a6034b7e618bc0', '4315d40ba7d5b92fa30362836363101f', true),
    ('83b87219-b886-45b2-8d5b-c7702011f9f4'::uuid, '7.301', '7.30.1', '35e7ac4a1ce794637f60b8a74f462ca6', '95bf4b0fffea784a29f9be4435e3f7ef', false),
    ('275fdea5-0e1c-4d73-8ab5-601889d9b7da'::uuid, '7.302', '7.30.2', '211139872dcb34d7d0e7aa8c4b18b8cc', 'f006e589744e1657a4706460907b8b01', false),
    ('40974d8b-f69c-4dfe-9c8c-deb5530a8131'::uuid, '7.304', '7.30.4', '726d93642dd1dfbacea021c2275ff756', 'f5c9c1bb119753cd1b045db9528104c8', false),
    ('0018ce49-6bfe-49b6-9366-9a45e0b2afdf'::uuid, '7.305', '7.30.5', '49bbe67ea07a3f7187b0e19c00b4158f', '560d1577da17dfa7737dfaf31a6a6ca9', false),
    ('cd8fe7b8-bed9-4629-ad53-19e32cc9112b'::uuid, '7.306', '7.30.6', 'd591232742fc7bcc4bdaea302d3dc485', '054dc38b4adc496aa51d09f07c5e90b3', false),
    ('b4f5add3-2ca4-412d-aeb2-2f2239c435ab'::uuid, '7.311', '7.31.1', '5395ab1b791aa427a791a88006033551', 'a038e29a988cfcdc74600976bf957f42', true),
    ('86e171ed-4667-4db2-ab0f-ae4555a5511f'::uuid, '7.321', '7.32.1', 'cacb4acb7f948009c0ac9edb635699c2', '21e38f9b6e4f3a83ef4f9ed713765a68', true),
    ('62b0a7a7-f55c-4ad1-aa80-ed1a8ea0dc67'::uuid, '7.322', '7.32.2', '44c12d8fcf525871727efdca22fe9330', '6be3dc7bb83d9fb188bcb50b446b9635', false),
    ('85a03df4-604b-4f62-9c01-14381d4ad929'::uuid, '7.323', '7.32.3', '397af9446f4328bd09dbfe07931b41ac', 'd1cb86183ebbd96504707973f5ebd8a3', true),
    ('1dad5b93-164e-417c-ae8d-58b6e7e5246c'::uuid, '7.324', '7.32.4', '178e881906027e0cc4d5389f8c1caaf1', '10a8684ca2f7f21da4ec5769a42e4f47', true),
    ('c582b07f-3dea-41c6-8ba4-4a01ceea5997'::uuid, '7.325', '7.32.5', 'cecf8d61e95cac4ae878cb470fd136be', '075da7c3fe5d05446fae1e3607f3ecd4', true),
    ('43199992-aa71-4f72-b296-ca6b22fe6033'::uuid, '7.326', '7.32.6', 'd5fced6433a614c015872df7a47c24dd', '9f2ca90ebe4c127a7d19e87b45c8f26b', false),
    ('a680412d-a6e7-4086-ab7b-5f04cac5d629'::uuid, '8.51', '8.5.1', 'bf44e9ccf27494339c0a8c45033ce969', 'fc44ae195f471ddfa3de83a64c480733', false),
    ('b622ac3b-b302-4c73-b9b4-64bf2c0af7bf'::uuid, '8.53', '8.5.3', 'ebd9a8174b8cff778d90784de4f07351', 'a78175bb84af325d2745145dbd490435', false)
)
UPDATE code_article_versions AS v
SET article_number = c.new_number,
    article_title = CASE WHEN c.repealed THEN 'Статья ' || c.new_number || '. Утратила силу.'
                         ELSE 'Статья ' || c.new_number ||
                              substr(v.article_title, length('Статья ' || c.old_number) + 1)
                    END,
    is_repealed = c.repealed
FROM corrections AS c
WHERE v.id = c.id AND v.code_id = 'KoAP_RF'
  AND v.source = 'kremlin.ru' AND v.version_date = DATE '2001-12-30'
  AND v.amendment_eo_number = '195-ФЗ' AND v.amendment_date = DATE '2001-12-30'
  AND v.is_current AND v.repealed_date IS NULL AND md5(v.article_text) = c.body_md5
  AND (
    (v.article_number = c.old_number AND NOT v.is_repealed AND md5(v.article_title) = c.title_md5)
    -- An earlier run of this migration wrote a number-only heading for repealed rows.
    OR (c.repealed AND v.is_repealed AND v.article_number = c.new_number
        AND v.article_title = 'Статья ' || c.new_number || '.')
  )
  AND NOT EXISTS (
    SELECT 1 FROM code_article_versions AS other
    WHERE other.code_id = v.code_id
      AND other.article_number IN (c.old_number, c.new_number) AND other.id <> v.id
  );

COMMIT;
