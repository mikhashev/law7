-- The February 2026 backup places a decimal point inside several integer
-- article numbers. Each correction below has an independently verified heading
-- and text, or an identified repeal or incomplete record. The lookup tests
-- associate each number and quotation with its published source.
-- Кодекс Российской Федерации от 25.10.2001 № 136-ФЗ  https://www.szrf.ru/api/issues/document?volid=1002001044000&nd=71
-- Федеральный закон от 03.06.2006 № 73-ФЗ  https://www.szrf.ru/api/issues/document?volid=1002006023000&nd=175
-- Федеральный закон от 03.07.2016 № 355-ФЗ  https://www.szrf.ru/api/issues/document?volid=1002016027020&nd=136
-- Федеральный закон от 03.08.2018 № 342-ФЗ  https://www.szrf.ru/api/issues/document?volid=1002018032020&nd=21
-- Федеральный закон от 04.08.2023 № 469-ФЗ  https://www.szrf.ru/api/issues/document?volid=1002023032010&nd=84
-- Федеральный закон от 04.08.2023 № 486-ФЗ  https://www.szrf.ru/api/issues/document?volid=1002023032020&nd=4
-- Федеральный закон от 11.06.2021 № 170-ФЗ  https://www.szrf.ru/api/issues/document?volid=1002021024010&nd=13
-- Федеральный закон от 19.07.2018 № 212-ФЗ  https://www.szrf.ru/api/issues/document?volid=1002018030000&nd=18
-- Федеральный закон от 20.12.2017 № 399-ФЗ  https://www.szrf.ru/api/issues/document?volid=1002017052000&nd=7
-- Федеральный закон от 21.07.2014 № 255-ФЗ  https://www.szrf.ru/api/issues/document?volid=1002014030000&nd=55
-- Федеральный закон от 23.06.2014 № 171-ФЗ  https://www.szrf.ru/api/issues/document?volid=1002014026000&nd=19
-- Федеральный закон от 25.12.2012 № 271-ФЗ  https://www.szrf.ru/api/issues/document?volid=1002012053010&nd=25
-- Федеральный закон от 27.11.2023 № 561-ФЗ  https://www.szrf.ru/api/issues/document?volid=1002023049010&nd=23
-- Федеральный закон от 27.12.2018 № 538-ФЗ  https://www.szrf.ru/api/issues/document?volid=1002018053010&nd=65
-- Федеральный закон от 29.06.2015 № 176-ФЗ  https://www.szrf.ru/api/issues/document?volid=1002015027000&nd=23
WITH corrections(code_id, old_number, new_number, title_md5, body_md5) AS (
  VALUES
    ('LK_RF', '12.1', '121', '707c690832eccb7bde2ee15953cbe3b9', '272ba7fe9bdfeceed75f65fd19acce1a'),
    ('LK_RF', '12.2', '122', 'f2d39c7ae2dcecfdbad3ffdea63379f1', '4bb830db5c740a24cb828f34f691b54a'),
    ('ZK_RF', '8.6', '86', '702d108a36b4e5eb0a2c64df051405ff', 'e11c0295787e0201ba78bf3e0ed2d99b'),
    ('ZK_RF', '8.7', '87', 'fd51c7fb1d3037257d49687c552c05bc', 'f9a522e5c95729e9b8f464ef8f0963ff'),
    ('ZK_RF', '8.8', '88', 'c15b49abb9a543b1a80ccc3dc2555e36', '984f54a2f6396517ebb7c80fcd8de9dc'),
    ('ZK_RF', '8.9', '89', '1f54f1bfbbfab01ac1782853b0be6306', '3aede0df2b15c482e2d497ee728be71b'),
    ('ZK_RF', '9.0', '90', '27e37d794f392e25791eca9df878077b', '1c9fb1df68ca5d2a87c6b9384f69a3ac'),
    ('ZK_RF', '9.1', '91', 'ac1d481c0c960c007e5006e60cdbaa5b', '565c076bf27ef0cde4f0fcd4e08ac467'),
    ('ZK_RF', '9.2', '92', 'd97216401c8a72b0136fd3ccddd98f42', 'a9de59f952787f7a9eb285aa8e60bd92'),
    ('ZK_RF', '9.3', '93', '0149ffdb09b5e164ed29ff027301872f', '300294a477150f508e33aaa93317af1f'),
    ('ZK_RF', '9.4', '94', 'ec503d40fb858a2d5c1cbc8e006934d2', 'e9fd2361fb79cd95bc902ddc95204a50'),
    ('ZK_RF', '9.5', '95', '88510691a87e2ba53710c9063aeab6a3', '65e5146e2e4b5874c0824e134882fdcd'),
    ('ZK_RF', '9.6', '96', '240ecf987d85eea4f39116733501c5e9', 'b41e9ff659fa59b0be511a8bbb53fa5d'),
    ('ZK_RF', '9.7', '97', '7a7ba2a9ac95b58edd8db55107744913', '55a45e127a21d7810c983c87c877589b'),
    ('ZK_RF', '9.8', '98', '1def45a6c7e27448a40d65ccbe7e06d4', 'f4d529be598a022bbd50d77cac965d0c'),
    ('ZK_RF', '9.9', '99', '7e8be71fdb39bdc0e7c784011fdef99a', '72bb6689e1dfd7c1457141288f593ed4'),
    ('ZK_RF', '10.0', '100', 'faf2873973c943fa17f7beed15ce72b3', 'f7f1a50e594f91697f3f13d350ca520b'),
    ('ZK_RF', '10.1', '101', '946de85714434efef92e674c20f51f3c', 'b4a08a1dc9c0e09deb422f765d8f7139'),
    ('ZK_RF', '10.2', '102', '5d8e49899710bca49b6fd7a9495f9649', 'b76df3ed7e8b21ee2db1b04765a914a7'),
    ('ZK_RF', '10.3', '103', '9ccca0e602fdfd55ce993381e807e6bc', 'f2bd10df4a4c8d443033cce21ba72241'),
    ('ZK_RF', '10.4', '104', 'f6b106ab9203a3a7bd30017206cb5535', 'cb444a8a8ac2701f835c744bbd0b45c5'),
    ('ZK_RF', '10.5', '105', '55f7ac29a486f158866aaa12c28776a6', 'c289d0d59e5c3ce36a1cb8df113140c0'),
    ('ZK_RF', '10.6', '106', '0486ed71dc6eedde1d46b823158f7d95', '89d6422263f641bb2d05f5ede39ab387'),
    ('ZhK_RF', '16.6', '166', '634ab136090872c5b2bfd760310f4392', 'c971f136272d56e161748722fb9e302e'),
    ('ZhK_RF', '16.7', '167', '3cbb44bf057e0c211ce2d0ce9184457e', '0408de82f0e2140dfe89f740c3d614c4'),
    ('ZhK_RF', '16.8', '168', 'c97a06e82dd55e8b784cf58395aa785a', '52b691617de6cc71b865aa8320c119c9'),
    ('ZhK_RF', '17.0', '170', 'a490fe37f51a8f244451a9fab5634f52', '71db23c638af215c281f9b05e2d0b867'),
    ('ZhK_RF', '17.3', '173', 'af8238973ff08b8482223f6829c45148', '22203edd6e115c477931a449c7a79812'),
    ('ZhK_RF', '17.5', '175', 'cf61ed48b6ea69e76f52b1e65474c567', '05b7a777b6f303b1a3e091af00dcf067'),
    ('ZhK_RF', '17.51', '175.1', '838fe3610f2a027b3142250fd149265e', '87a86b745933cb5e4adabbff5c81db81'),
    ('ZhK_RF', '17.6', '176', '0859b6dc5388140fa0a6fcb619c4ebfa', '9c5360eb3e0e05f638eec6f98f749f7e'),
    ('ZhK_RF', '17.7', '177', '071d67f18b8a509f930286a029e8ca32', 'c37ceec558d9915bcea342c330ddddfa'),
    ('ZhK_RF', '17.8', '178', '3ff1a85405fd63258c9b6d53231a74a6', '4d11ad41f73b15eed3aac52d985be1f8'),
    ('ZhK_RF', '17.81', '178.1', '135ccd47a5115d6e654d8b103b62893c', '9a57c25d860d2b42019dabacd2ed07df'),
    ('ZhK_RF', '17.9', '179', 'ceb2be37280bc9b72275bdde4cfec12d', '35f0554760001ab54bfa60cd10b3cabd'),
    ('ZhK_RF', '18.0', '180', '1c4992eb04fe04d37b8909f356fc5f08', '70b27f54e782e504b6c048883f15d61e'),
    ('ZhK_RF', '18.1', '181', '57937f84fa17c7b89c0447d455b066a7', 'd604ad0833e7e027f866ea113bb0f7b4'),
    ('ZhK_RF', '18.2', '182', '8c4ddf05d2641fa97deba61054e9e88c', '712c458afb585b9f3b582d80646d2817'),
    ('ZhK_RF', '18.3', '183', 'cf9d745a7099d306bca3e4107e16fa72', 'daf67cc6fcfe99a1e8a3a4da11503173'),
    ('ZhK_RF', '18.4', '184', 'ca9ed312cf7792c65792e60fd24d3524', '5dc5b2686cbd18da6a0ab65185fffee9'),
    ('ZhK_RF', '18.5', '185', '1a6713d1f68e2a4a61c45c0df1f39cb6', '30ab76994455b2f6c99e60e39499e543'),
    ('ZhK_RF', '18.6', '186', '6a03a13e12a4fd70e657ecccb5345f7e', 'e13b241834635f19ac3ed00f85482ade'),
    ('ZhK_RF', '18.7', '187', '50ce2e4fa3de6654dbc76a7641f3d3a4', 'd38a64ad3465985f0932cbbc3464bdc0'),
    ('ZhK_RF', '18.9', '189', '8cfdf2c47d75a9bdc3068ae7a9839fff', '9ddeae9afb07d60570bed70e9d253dbb'),
    ('ZhK_RF', '19.0', '190', '4072d8c70c41744e87f859811d4b0ae6', '1b951183934ed804737ab638cdffe17a'),
    ('ZhK_RF', '19.01', '190.1', '6d3b2bcb5d3609f339f15975b69c53d7', 'd3f2d0746adf6f9112c542d874aec89f'),
    ('ZhK_RF', '19.1', '191', '6ca280ef36dc533323c29014c2b560fd', 'dae0e9434b859705430e6c889262f35e'),
    ('ZhK_RF', '19.2', '192', 'ef0fd34f861241e6c5934b769133bce0', 'f777e148efa8881d016db4d1b4e4277c'),
    ('ZhK_RF', '19.3', '193', '64ad638efbafa29927933cbdcb8d666f', '9686a9452fe3c541ffe0272b912d245a'),
    ('ZhK_RF', '19.4', '194', 'ab464ba54715a13fee421bbe3bb56559', '14b53b7e845ac6e92b9e2f1f00ccca1f'),
    ('ZhK_RF', '19.5', '195', 'd9f775ef599374f56823b945ac9df9dd', 'e6bea03bf00e215a9b8da9e9bba1309b'),
    ('ZhK_RF', '19.6', '196', 'abaf3b1c10541c1938a544203be00a1e', '4df46728cb4e021f067d851d626eba75'),
    ('ZhK_RF', '19.7', '197', '92b73b4526c3fc8d0641d6ac3a22284d', '78f45442564814aa94452915aa021abb'),
    ('ZhK_RF', '19.8', '198', '50c5a3ec373471dc854934ff523dba00', '8281ca6804f0ec4d5e28857e5445c9aa'),
    ('ZhK_RF', '19.9', '199', '21b00670b284bd86f4209b38ee42553a', '5b3f8ca16fb6968bc43762d86f01e8fd'),
    ('ZhK_RF', '20.0', '200', 'd7a836a0022a477c59c8cf46b96e68b2', '63ded751e679268b96113d813d327507'),
    ('ZhK_RF', '20.1', '201', 'd65b0d7ecfbbe200fd75817013c64bd3', '276977cdb0db4e12e227b752003ef99f')
), editions(code_id, source, record_date) AS (
  VALUES ('ZhK_RF', 'kremlin.ru', DATE '2004-12-29'),
         ('ZK_RF', 'kremlin.ru', DATE '2001-10-25'),
         ('LK_RF', 'government.ru', DATE '2006-12-04')
), audited AS (
  SELECT v.id, c.new_number, v.article_number, v.article_title, v.article_text,
         v.code_id = 'ZK_RF' AND c.new_number = '86' AS repealed,
         v.code_id = 'ZhK_RF' AND c.new_number IN ('191', '198') AS no_provision
  FROM code_article_versions v
  JOIN corrections c ON v.code_id = c.code_id AND v.article_number = c.old_number
  JOIN editions e ON v.code_id = e.code_id AND v.source = e.source AND v.version_date = e.record_date
  WHERE v.is_current AND NOT v.is_repealed
    AND md5(v.article_title) = c.title_md5 AND md5(v.article_text) = c.body_md5
    AND NOT EXISTS (
      SELECT 1 FROM code_article_versions dest
      WHERE dest.code_id = c.code_id AND dest.article_number = c.new_number
    )
), repaired AS (
  SELECT a.*,
         CASE
           -- Article 86 was repealed. Its second paragraph is the next chapter heading.
           WHEN repealed THEN split_part(article_text, E'\n\n', 1)
           -- Housing Code 191 contained the next section heading, 198 the broken
           -- tail of a change note. Neither contains a word of operative text.
           WHEN no_provision THEN ''
           ELSE article_text
         END AS body
  FROM audited a
)
UPDATE code_article_versions v
SET article_number = a.new_number,
    article_title = 'Статья ' || a.new_number ||
      CASE WHEN a.repealed THEN '. Утратила силу.'
           ELSE substr(a.article_title, length('Статья ' || a.article_number) + 1) END,
    article_text = a.body,
    text_hash = CASE WHEN a.repealed OR a.no_provision THEN md5(a.body) ELSE v.text_hash END,
    is_repealed = a.repealed
FROM repaired a
WHERE v.id = a.id;
