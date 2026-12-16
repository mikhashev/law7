# Replaying the article audit

The audit asks 526 questions about three dated publications and 15 more questions whose answers changed between two published editions of the Constitution. Each case gives the Russian question, reference answer, supporting words, article or PDF page and a source link. The runner calls the registered MCP tools against PostgreSQL and retains the exact responses. It checks what information an assistant could retrieve from Law7. It does not call a language model.

| Reference set | Questions | What is checked |
| --- | ---: | --- |
| Constitution, publication of 4 July 2020 | 142 | One point from each numbered article entry, including the exclusion of Article 127 |
| Civil Code I, edition of 8 August 2024 | 111 | A substantive provision or an explicit repeal |
| Labour Code, edition of 31 July 2025 with changes effective 1 September | 120 | A substantive provision or an explicit repeal |
| Civil Code I and Labour Code | 89 + 64 | The specific federal law that added the whole article |
| Constitution, publications of 21 January 2009 and 4 July 2020 | 15 | The same question on two dates with different reference answers |

The Constitution sources are the *Rossiyskaya Gazeta* publications. The paginated Civil and Labour Code references are dated ConsultantPlus copies distributed by public authorities. Each Civil and Labour Code case also links to the relevant original act or amending acts in the electronic archive of *Sobranie Zakonodatelstva Rossiyskoy Federatsii*. For example, the 1994 Civil Code supplies the acquisition periods in Article 234 and the 2019 amendment qualifies their application. In Labour Code Article 203 the archive transcribes the first letter of «превышать» with a Latin character. The dated PDF preserves the Russian spelling. [2009 Constitution](https://rg.ru/documents/2009/01/21/konstitucia-dok.html) · [2020 Constitution](https://rg.ru/documents/2020/07/04/konstituciya-site-dok.html) · [Civil Code PDF](https://mizo.kho.gov.ru/wp-content/uploads/2024/09/grazhdanskij-kodeks-rossijskoj-federaczii-chast-pervaya.pdf) · [Labour Code PDF](https://sfr.gov.ru/files/branches/kirov/2025/3/6_Trudovoy_kodeks_Rossiyskoy_Federatsii_ot_30-12-2001_N_197-FZ.pdf)

## Running the checks

Point the project’s usual `DB_HOST`, `DB_PORT`, `DB_NAME` and `DB_USER` settings at a disposable restore. Apply the article migrations listed in [the scope and restore notes](../../docs/SCOPE.md). Build the same checkout used to run the audit.

```sh
npm ci
npm run build
LAW7_TEST_PUBLIC_BACKUP=1 npm test
node scripts/tools/audit_articles.mjs --report answers.json
```

The last command exits nonzero when a question lacks supporting evidence, historical coverage or reliable attribution. It writes the report before exiting. Each result includes the expected answer, source locator and actual MCP output. The 373 substantive controls also request the text as of the reference date. The 15 paired questions make another 30 date-specific calls. The public backup has no recorded applied amendments.

To test a migrated copy of the February 11 backup against the known outcomes, use the appropriate pair of tool and data revisions. Both modes fail if a known gap improves or a supported answer regresses, and identify the individual question that changed.

```sh
# Tools from main at 234c27b with this data PR
node scripts/tools/audit_articles.mjs --check-backup=data-only --report answers.json

# With the response-formatting changes in PR 78 as well
node scripts/tools/audit_articles.mjs --check-backup=with-output-fix --report answers.json
```

For an independent check of the evidence, save both PDFs and both HTML publications from the source links above. Run the verifier with Python, Beautiful Soup and Poppler's `pdftotext` on PATH. It checks both PDF SHA-256 values and locates all 556 excerpts within their article and cited page range, or the indicated constitutional part or point. The source passages and the reference answers can then be reviewed side by side in the [fixtures](../test/fixtures/).

```sh
python scripts/tools/verify_article_audit_sources.py \
  --civil civil-2024.pdf --labor labor-2025.pdf \
  --constitution-2009 constitution-2009.html --constitution-2020 constitution-2020.html
```

## Reading the result

A substantive case is supported when its evidence occurs in the body returned for the requested article. An article-addition case requires a note naming the expected act and date and rejects a conflicting attribution in the history output. A repeal case checks the article status and the cited repealing act. An undated match shows that the relevant passage was retrieved. Full-article completeness and the effective date of the stored wording require further evidence.

On the restored data with both changes, 425 of 526 responses supplied the required evidence. There were 62 lookups for absent articles, covering 57 distinct code/article pairs, 32 responses without an article-addition note, one note-only body and six Civil Code I articles missing the tested passage (33, 73, 130, 163, 186 and 234). Of the 373 edition-date lookups, 55 lacked the article row and 318 lacked a historical version. All 30 requests for the paired changes lacked a historical version. The rendered refusals are asserted separately so returning an undated text for one of these dates fails the check. The [per-question baseline](../test/article_audit_backup_gaps.json) records the measured gaps.

The tests for the importer also exercise source damage that survives ordinary HTML parsing. In a January 2026 capture of the Kremlin code page, the source itself spells 5.27.1 as `5.271` without a superscript tag. The replay fixture preserves the original heading and paragraph, and tests the adjacent 5.27.2 and 5.28. Independently dated code texts identify the correct article numbers. [Archived Kremlin page](https://web.archive.org/web/20260122025142id_/http://www.kremlin.ru/acts/bank/17704/page/12)


## Coverage of the article-number review

The February backup contains 6,232 distinct code/article keys across 22 imported codes. To find candidates, we compared every key with later tables of contents containing 8,186 headings. There were 166 keys for which the same digits also occurred with different punctuation and 182 keys absent from those later tables. Editions differ, so neither observation alone justifies rewriting a row. Each migrated key also required evidence identifying both the stored row and the correctly numbered legal article. The migration tests cite the dated texts behind the changes.

| Code | Rows in the backup | Audited key corrections |
| --- | ---: | ---: |
| [APK_RF](https://www.consultant.ru/document/cons_doc_LAW_37800/) | 402 | 0 |
| [BK_RF](https://www.consultant.ru/document/cons_doc_LAW_19702/) | 110 | 0 |
| [GK_RF](https://www.consultant.ru/document/cons_doc_LAW_5142/) | 554 | 0 |
| [GK_RF_2](https://www.consultant.ru/document/cons_doc_LAW_9027/) | 667 | 0 |
| [GK_RF_3](https://www.consultant.ru/document/cons_doc_LAW_34154/) | 102 | 0 |
| [GK_RF_4](https://www.consultant.ru/document/cons_doc_LAW_64629/) | 322 | 2 |
| [GPK_RF](https://www.consultant.ru/document/cons_doc_LAW_39570/) | 471 | 0 |
| [GRK_RF](https://www.consultant.ru/document/cons_doc_LAW_51040/) | 100 | 3 |
| [KONST_RF](https://www.consultant.ru/document/cons_doc_LAW_28399/) | 137 | 0 |
| [KoAP_RF](https://www.consultant.ru/document/cons_doc_LAW_34661/) | 224 | 43 |
| [LK_RF](https://www.consultant.ru/document/cons_doc_LAW_64299/) | 213 | 2 |
| [NK_RF](https://www.consultant.ru/document/cons_doc_LAW_19671/) | 250 | 0 |
| [NK_RF_2](https://www.consultant.ru/document/cons_doc_LAW_28165/) | 522 | 7 |
| [SK_RF](https://www.consultant.ru/document/cons_doc_LAW_8982/) | 73 | 0 |
| [TK_RF](https://www.consultant.ru/document/cons_doc_LAW_34683/) | 505 | 1 |
| [UIK_RF](https://www.consultant.ru/document/cons_doc_LAW_12940/) | 222 | 0 |
| [UK_RF](https://www.consultant.ru/document/cons_doc_LAW_10699/) | 524 | 0 |
| [UPK_RF](https://www.consultant.ru/document/cons_doc_LAW_34481/) | 184 | 2 |
| [VDK_RF](https://www.consultant.ru/document/cons_doc_LAW_60683/) | 79 | 0 |
| [VZK_RF](https://www.consultant.ru/document/cons_doc_LAW_13744/) | 163 | 1 |
| [ZK_RF](https://www.consultant.ru/document/cons_doc_LAW_33773/) | 181 | 21 |
| [ZhK_RF](https://www.consultant.ru/document/cons_doc_LAW_51057/) | 227 | 34 |
| **Total** | **6,232** | **116** |

For example, the repaired Criminal Procedure Code 28.1 contains only editorial notes. The real Articles 281 and 401 have different subjects and their bodies are absent from this backup. In Town Planning Code 8.1 the damaged row included an unrelated continuation of Article 6.1, including the law that added 6.1. The migration removes the verified foreign tail. The paragraph immediately before it still ends mid-word. Where the archive contains no normative text, the migrations preserve the gap. The SQL statements check the original source and digests and protect occupied destinations. Matched keys keep their original row IDs.
