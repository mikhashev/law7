---
status: proposed  # proposed | accepted | superseded
date: YYYY-MM-DD  # the date the decision was accepted (kept when it is later superseded)
deciders:  # the maintainer who accepts it; left empty while proposed
superseded_by:  # NNNN-short-title.md of the replacing ADR, when superseded
---

# NNNN. Schema generalisation for a second country

> **Draft with open decisions.** This proposal states what earlier decisions already settle and lays out options for the rest. Each open point is numbered D1-D9, lists its options with neutral pros and cons, and marks one option **recommended** with the reason. The maintainer decides; nothing here is decided by this text.

## Context

[Issue #110](https://github.com/mikhashev/law7/issues/110) asks for a schema that a second country can be loaded into without colliding with Russia on a unique key or being searched with the Russian text search configuration. It is part of gate (b) of the country adapter epic, "schema generalisation" (`docs/ROADMAP.md:117`; [issue #120](https://github.com/mikhashev/law7/issues/120)). Three issues wait for it: the rendering config of [issue #111](https://github.com/mikhashev/law7/issues/111), which an outside contributor has offered to take once its dependencies are settled; the adapter kit of [issue #109](https://github.com/mikhashev/law7/issues/109), which needs "one country identifier format, agreed with #110"; and the data pack loader of [issue #112](https://github.com/mikhashev/law7/issues/112), which loads "into the generalised schema from #110".

**Frame of the references.** Code, schema and documentation lines are cited at `8096ffc` (`main`, 2026-12-19). The issue was written against an earlier commit; where its line numbers have moved, the current ones are given below. Measurements marked *working database* were read on 2026-12-19 between 05:13 and 05:15 UTC with `\d`, `information_schema` and `SELECT` only, on the maintainer's local PostgreSQL 15.18 database `law7`; a review read the same values there at 04:19 UTC the same day. That database is not the public backup: its migration history is not recorded, so a value read there is a fact about that database, not about the backup or a fresh `init.sql` build.

**What the schema does today.**

1. **Document identity is a portal key.** `documents.eo_number VARCHAR(50) UNIQUE NOT NULL`, commented "Natural key from pravo.gov.ru" (`docker/postgres/init.sql:85-86`), is the only natural key. `documents.country_id` is nullable (`docker/postgres/init.sql:114`). The two writers of `documents` key on it: `scripts/indexer/postgres_indexer.py:124-127` upserts with `index_elements=["eo_number"]`, and `scripts/search_and_ingest.py:348-351` inserts `eo_number` with a fixed `country_id` (`RUSSIA_COUNTRY_ID = 1`, `scripts/search_and_ingest.py:65`). `get-law` takes `eo_number` as its only identifier (`src/tools/get-law.ts:12`) and looks it up with `WHERE d.eo_number = $1` (`src/db/postgres.ts:129`).
2. **Source-specific columns sit on `documents`.** `jd_reg_number` / `jd_reg_date`, the Russian Ministry of Justice registration (`docker/postgres/init.sql:105-107`), and `publication_block_id` (`docker/postgres/init.sql:112`), a reference to the portal's own publication blocks (`docker/postgres/init.sql:21-38`). The issue names these three; the table carries other fields of the portal's API response too (`view_date`, `has_svg`, `zip_file_length`, `docker/postgres/init.sql:97-103`; the table comment says it is "based on /api/Documents response", `docker/postgres/init.sql:80`). *Working database:* `jd_reg_number` is set in 840,042 of 1,136,605 `documents` rows and `jd_reg_date` in 267,949; `publication_block_id` is NULL in every row, as `docs/SCOPE.md:173` also records for the snapshot. `get-statistics` reads `publication_block_id` for its breakdown by block (`src/tools/get-statistics.ts:204-205`).
3. **Full-text search is hardcoded to Russian.** `query-laws` uses `to_tsvector('russian', …)` and `plainto_tsquery('russian', …)` / `to_tsquery('russian', …)` (`src/db/postgres.ts:175` and `:178`). Article search does the same (`src/db/consolidation_queries.ts:340-346`); its function `searchArticles` (`src/db/consolidation_queries.ts:331-352`) has no caller (`git grep -n searchArticles` finds only the definition). The GIN indexes are one per configuration, each over every row: `to_tsvector('russian', full_text)` and `to_tsvector('english', full_text)` (`docker/postgres/init.sql:152-156`); no query reads the English one. Nothing records which configuration belongs to which country. Open [PR #121](https://github.com/mikhashev/law7/pull/121) (the OR-fallback fix of issue #116) rewrites `searchWithTsQuery` and adds a further literal `plainto_tsquery('russian', $n)` in a new `buildOrTsQuery`.
4. **`consolidated_codes` has no country.** The schema records it as debt: "a second country adapter MUST add a jurisdiction column and extend this index" (`docker/postgres/init.sql:266-275`; the index comment at `docker/postgres/init.sql:305-306`, written also by migration `004_consolidated_codes_referents.sql:351-352`). `consolidated_codes.code` is globally unique (`docker/postgres/init.sql:205`), and three tables key on it by `code_id` with no country column of their own: `code_article_versions` (`docker/postgres/init.sql:748`), `amendment_applications` (`:776`) and `court_decision_article_references` (`:875`). `get-statistics` says so to the client: "The consolidation tables carry no country column, so country_code does not narrow those counters" (`src/tools/get-statistics.ts:343-344`).
5. **Country codes use four forms.**

| Where | Form |
|---|---|
| `countries.code` (`VARCHAR(2)`, `docker/postgres/init.sql:14`) | Seeded lowercase `'ru'` (`docker/postgres/init.sql:312-315`). *Working database:* one row, `'ru'`. |
| Migration `001_phase7_countries.sql` | Updates Russia's row `WHERE code = 'RU'` (`docker/postgres/migrations/001_phase7_countries.sql:61-83`). The comparison is case-sensitive, so on a fresh `init.sql` database it matches no row (`docker/postgres/migrations/README.md:104`, known gap 4). *Working database:* the Russia row holds the values that update writes (`legal_system_type = 'civil_law'`, `official_languages = {ru}`) although its code is `'ru'`, while the same file's second update, which sets `jurisdiction_level = 'federal'` on every document without one (`:90-92`), is reflected in 1 of 1,136,605 rows. How that database got these values is not determined. |
| `getCountryIdFromCode` | Hides the mismatch with `LOWER(code) = LOWER($1)` (`src/db/postgres.ts:264`); `listCountryCodes` upper-cases what it reads (`src/db/postgres.ts:272-275`). The MCP input accepts either case and upper-cases it (`src/tools/schema-utils.ts:42-63`). `list-countries` prints the stored value as is (`src/tools/list-countries.ts:62`), so it prints `ru` where every other tool prints `RU`. |
| Python adapters and the registry | ISO alpha-3 `"RUS"` under the name `country_id` (`scripts/country_modules/registry.py:44-47`; `scripts/country_modules/russia/scrapers/pravo_api_client.py:40-42`). Importers hardcode the integer `country_id = 1` (`scripts/country_modules/russia/import/import_regional_koap.py:49-50`; `scripts/indexer/postgres_indexer.py:71`). |
| Legacy tables of migration `001_phase7c` | A `country_code VARCHAR(2) DEFAULT 'RU'` next to an integer `country_id` on eight tables (for example `docker/postgres/migrations/001_phase7c_regional_courts_ministry.sql:62-65`, `regional_codes`). *Working database:* `regional_codes` has instead `country_id VARCHAR(3) NOT NULL DEFAULT 'RUS'` and no `country_code`, a shape no file in the repository creates (`git grep` at `8096ffc`). Rows: `court_decisions` 619 and `official_interpretations` 32,263, all with `country_code = 'RU'`; `government_agencies` 3, all with `'ru'`; `regional_documents`, `regional_codes`, `regional_code_articles`, `practice_reviews` and `legal_positions` are empty (`docs/SCOPE.md:22` reports the interpretations and court decisions loaded). So the upper-casing of D2 A changes 3 rows, those of `government_agencies`, and the conversion of `regional_codes` meets an empty table. |

`get-regional-koap-article` hardcodes `'RU'` (`src/tools/get-regional-koap-article.ts:101`) and compares it with `regional_code_articles.country_code` (`:121`). Its comment says `regional_codes` "keys its country as `country_id` ('RUS')" (`:97-98`): that contradicts migration `001_phase7c` (integer, `:64`) and matches the working database, which shows that the schema in use and the files in the repository have drifted apart.

**Numbering.** This file keeps the placeholder `NNNN`, as `docs/adr/README.md` and `CONTRIBUTING.md:41` require: the maintainer assigns the number at merge. On 2026-12-19 the ADRs on `main` are 0001 and 0002; the manifest ADR of [issue #105](https://github.com/mikhashev/law7/issues/105) is being drafted at the same time, and whichever is accepted first takes the next number.

## Decision drivers

1. **No collision and no mis-search for a second country.** A second country's documents and codes insert without touching Russia's unique keys, and are searched with their own language (issue #110, *Done when*).
2. **Russian answers do not change.** Every existing MCP tool returns the same output for Russia; any visible change is named and listed in `CHANGELOG.md` (`CONTRIBUTING.md:8`, `:132`).
3. **One spelling for one thing.** One country-code form, stored and compared exactly; no case-folding that hides a second spelling (issue #110).
4. **Refuse rather than guess,** in the migration as in the tools: a database whose shape the migration does not expect stops it with a message, it is not skipped or coerced (`docs/ROADMAP.md:19`).
5. **Migration rules hold:** idempotent, mirrored in `init.sql` with a test, merged files never edited (`docker/postgres/migrations/README.md:108-125`).
6. **Little new machinery.** Change what a second country needs; leave renames and data moves that nothing needs yet.

## Prior art

- **PostgreSQL 15, *Tables and Indexes* for text search** (read 2026-12-19, <https://www.postgresql.org/docs/15/textsearch-tables.html>): "Only text search functions that specify a configuration name can be used in expression indexes". It shows two ways to mix languages in one table: an expression index whose configuration is "specified by another column", `to_tsvector(config_name, body)`, which queries must repeat exactly to use it; and a stored generated `tsvector` column, which is faster to search and needs more disk. We take the constraint (a configuration fixed per index entry) and the two patterns as options of D6.
- **PostgreSQL 15, `ALTER TABLE`** (read 2026-12-19, <https://www.postgresql.org/docs/15/sql-altertable.html>): `ADD COLUMN` with a non-volatile default stores the value in the table's metadata, so "a rewrite of the table" is not required; `ADD CONSTRAINT … NOT VALID` skips the scan and `VALIDATE CONSTRAINT` takes only a `SHARE UPDATE EXCLUSIVE` lock. For generated columns the page lists only `ALTER COLUMN … DROP EXPRESSION`, which turns a generated column into an ordinary one; it lists no form in the other direction, and the page has no sentence saying so: that PostgreSQL 15 cannot make an existing column generated is our reading of the forms the page lists. We take these as constraints on the migration plan for a 1.1-million-row table.
- **Akoma Ntoso naming convention v1.0, section 4.5** (<https://docs.oasis-open.org/legaldocml/akn-nc/v1.0/os/akn-nc-v1.0-os.html>): a Work IRI names its country by "a two-letter … code according to ISO 3166-1", for example `/akn/sl/act/2004-02-13/2`. The convention states no letter case; its examples use lower case. We take that the country code is part of an identifier's key, which is what the three-part key of ADR 0002 does in our schema; the case in a future URI form (Stage 6 item 1, `docs/ROADMAP.md:85`) is a rendering question, not the stored value.

## Already decided elsewhere

ADR [0002](0002-source-adapter-contract-v0.md) settled these. They are not reopened here.

| Rule | Decided by |
|---|---|
| Every declaration and record names its country by ISO 3166-1 alpha-2 **upper case**; "uppercase therefore means normalising the stored value; that change belongs to issue #110, together with the alpha-3 identifiers of the Python code". | ADR 0002, D2 (`docs/adr/0002-source-adapter-contract-v0.md:86`, `:231`); follow-up F7 (`:307`) |
| The key of a record of one official source is **(country, `source_id`, `source_doc_id`)**, not the (country, `source_doc_id`) the issue proposes. The act a record belongs to is a separate, national link, "not a uniqueness constraint on the source key". | ADR 0002, D3 (`docs/adr/0002-source-adapter-contract-v0.md:95`, `:233`) |
| A source without its own identifier is identified by the exact request URI, **marked as a URI**; an identifier synthesised by the adapter is forbidden. | ADR 0002, D4 (`docs/adr/0002-source-adapter-contract-v0.md:102`, `:235`) |
| The full-text configuration is national; a shared MCP tool reads national data only through the country's configuration. | ADR 0002, Point 9 (`docs/adr/0002-source-adapter-contract-v0.md:200`) |
| Sub-national jurisdictions are not countries in v0: a regional source is a source of its country's adapter. | ADR 0002, D2 (`docs/adr/0002-source-adapter-contract-v0.md:231`) |
| A column for the final URI and the redirect chain is missing and is "a schema follow-up for issues #105 and #110". | ADR 0002, D7 (`docs/adr/0002-source-adapter-contract-v0.md:254`) and *Still open* (`:273`) |
| A merged migration is not edited; a new migration takes the next free prefix, is idempotent, is mirrored in `init.sql` and has a test. | `docker/postgres/migrations/README.md:108-125`; ADR 0001 (migration `013` as the model) |

## Options

### D1. How the stored country code becomes one form, and what replaces `LOWER()`

The form is decided (upper case, table above). Open is how storage and lookup get there, and what happens to the case-sensitive update in migration `001_phase7_countries.sql`.

**Lookup.**

- **A (recommended). Store upper case under a check; compare exactly; normalise only the case of a well-formed input.** `countries.code` gets `CHECK (code ~ '^[A-Z]{2}$')`; the lookup becomes `WHERE code = $1`; `getCountryIdFromCode` first checks the shape `^[A-Za-z]{2}$`, throws a named error for anything else (`RUS`, `''`, `R1`) without querying, and upper-cases the two letters, as the tool edge already does (`src/tools/schema-utils.ts:45-63`). Pro: one stored form, enforced; the only normalisation is the input case that the MCP contract already promises; an alpha-3 code is refused explicitly, not folded. Pro: `src/test/db/unknown-country.test.ts:98-104`, which calls the database layer directly with `'ru'`, keeps passing. Con: the database layer and the tool edge both normalise case (two places, one rule).
- *B.* **Store upper case; the database layer accepts only `^[A-Z]{2}$`.** Pro: a single normaliser, at the tool edge. Con: breaks the existing direct calls with `'ru'` (`src/test/db/unknown-country.test.ts:98`) and every internal caller that passes a stored or typed lower-case code.
- *C.* **Keep lower-case storage and `LOWER()`.** Pro: no migration. Con: contradicts ADR 0002 D2; `list-countries` keeps printing a form no other tool prints; the mask hides any second spelling.

*Recommendation:* A, because it enforces the stored form (driver 3) without changing what any caller may send (driver 2).

**Migration `001`'s `WHERE code = 'RU'`.**

- *A.* **Edit `001_phase7_countries.sql`** to compare case-insensitively. Con: a merged migration is not edited (table above).
- **B (recommended). Make the data right instead:** `init.sql` seeds `'RU'`, and the new migration upper-cases existing codes. Afterwards `001`'s comparison matches on every database built from the new `init.sql` or migrated by the new file, without touching `001`; known gap 4 of the migrations README is closed by a line that says so. Pro: no merged file changes. Con: on a restored backup, running `001` before the new migration still matches nothing, as today; the README already tells readers not to apply `001_` files to a restored backup (`docker/postgres/migrations/README.md:84`).
- *C.* **Re-apply `001`'s Russia values in the new migration.** Con: those values (`data_sources`, `parser_config`) are configuration of unknown provenance, not schema; copying them makes the new file carry them forward.

*Recommendation:* B.

### D2. Country columns on the legacy tables of migration `001_phase7c`

Eight tables carry `country_code` next to `country_id`; in the working database `regional_codes` keys its country as `VARCHAR(3) 'RUS'` and `government_agencies` stores `'ru'` (*Context*, item 5).

- **A (recommended). Normalise now, remove later.** The new migration upper-cases every `country_code`, adds `CHECK (country_code ~ '^[A-Z]{2}$')`, and brings `regional_codes` to the shape of `001_phase7c` (integer `country_id` referencing `countries`, plus `country_code`) only where the table is empty; on a non-empty `regional_codes` with a text `country_id` it stops with an error rather than convert values it has not seen. Dropping the redundant `country_code` columns is a follow-up once their readers (`src/tools/get-regional-koap-article.ts:121`) and writers (for example `scripts/country_modules/russia/import/import_regional_koap.py:95-104`) use `country_id`. Pro: one spelling everywhere at once; no reader breaks. Con: two columns for one fact stay for a while.
- *B.* **Drop every `country_code` column and convert `regional_codes` now.** Pro: one source of truth immediately. Con: changes Python writers and a tool query in the same pull request as the schema; a larger change for tables that are empty or Russia-only.
- *C.* **Leave the legacy tables out of scope.** Pro: smallest change. Con: the issue's *Done when* ("no SQL in `src/` hardcodes … a country code") cannot be met while `get-regional-koap-article` compares `country_code` with a literal.

*Recommendation:* A.

### D3. The document key, and what happens to `eo_number`

The key is decided: (country, `source_id`, `source_doc_id`) (table above). Open is its schema form and the fate of `eo_number`, which two writers, `get-law` and three tool outputs use (*Context*, item 1; `src/tools/query-laws.ts:92`, `src/tools/get-law.ts:30`, `src/tools/fetch-and-ingest.ts:140`).

- **A (recommended). Add the key next to `eo_number`, and keep `eo_number` as Russia's readable alias.** `documents` gets `source_id TEXT`, `source_doc_id TEXT` and `source_doc_id_kind TEXT CHECK (source_doc_id_kind IN ('native', 'request_uri'))` (the mark ADR 0002 D4 asks for), all `NOT NULL` after the backfill, with `country_id` made `NOT NULL` and a unique index on (`country_id`, `source_id`, `source_doc_id`). `eo_number` keeps its unique constraint but loses `NOT NULL`, so a second country's rows leave it NULL; `CHECK (eo_number IS NULL OR (source_doc_id = eo_number AND source_doc_id_kind = 'native' AND source_id = <the Russian publication source>))` stops the two from drifting. A `CHECK` cannot read another table, so the Russian `source_id` appears in it as a literal, and again in the D5 fence; to keep one place where source names live, each constraint's comment repeats the literal and names `official_sources` as that place, and the offline SQL test (*Tests*) fails when a `source_id` literal in a constraint of `016` or `init.sql` is not a value the same file seeds into `official_sources`. Pro: `get-law`, the tool outputs and `d.*` readers keep working unchanged; the key is a real constraint. Con: for Russian rows the identifier is stored twice, held equal by a check; the backfill rewrites every row of `documents` (an `UPDATE` of 1,136,605 rows on the snapshot, duration not measured).
- *B.* **Rename `eo_number` to `source_doc_id`** and alias it in queries (`source_doc_id AS eo_number`). Pro: one column. Con: every query, both writers, the `Document` interface (`src/db/postgres.ts:15`) and the existing tests change together; a rename is a contract change for anyone reading the database directly.
- *C.* **Move `eo_number` to a Russian extension table** (see D5). Pro: the shared table holds no portal key. Con: `get-law` and three outputs then need a join for their main identifier; it moves data nothing yet needs moved.
- *D.* **Make `eo_number` a generated column of `source_doc_id`.** Con: `ALTER TABLE` in PostgreSQL 15 has no form that turns an existing column into a generated one (*Prior art*, read from the forms the page lists); the column would be dropped and re-added, and both writers, which insert `eo_number`, would fail.

*Recommendation:* A, because it meets the key ADR 0002 decided while leaving every Russian reader as it is (drivers 1, 2, 6). The two writers change in the same pull request to set the new columns and to upsert on the new key; nothing else outside the tests writes `documents` (`git grep -n "INSERT INTO documents"` and the indexer's upsert at `8096ffc`).

### D4. The form of `source_id` in the schema

ADR 0002 decided that `source_id` exists, not how the database holds it or what Russia's value is.

- *A.* **Free text with a pattern check.** Pro: nothing new. Con: a misspelt source is a new source; nothing ties a source to its country.
- **B (recommended). A small table `official_sources` keyed by (`country_id`, `source_id`)**, with a composite foreign key from `documents` (`country_id`, `source_id`). Pro: one spelling per source, and a document's source belongs to the document's country by construction. Con: one more table, and one more row to add per source.
- *C.* **As B with a surrogate integer key.** Pro: narrower foreign keys. Con: the identifier in a manifest or a pack would then need a lookup; the text value is what ADR 0002 records carry.

*Recommendation:* B. The table holds the identity only; the declaration of each source (licence, horizon, profiles) stays where ADR 0002 puts it, and whether it is also stored belongs to issues #105 and #112 (*Still open*). For Russia's value, the proposal is the official host the source is declared by, `publication.pravo.gov.ru`, because conformance check C2 of ADR 0002 already compares hosts; a host can change, so the value is the identifier at the time of declaration, never re-derived from a URL. The value is confirmed in review.

### D5. Where source-specific columns go

- *A.* **Keep them on `documents`, unfenced.** Pro: nothing changes. Con: every new source adds its own nullable columns to the shared table; NULL cannot tell "not applicable to this source" from "not recorded".
- *B.* **A per-source extension table now** (`documents` row 1:1 with, for example, `documents_ru_pravo`), moving `jd_reg_*`, `publication_block_id` and the other portal fields. Pro: the shared table is clean; types and the foreign key to `publication_blocks` survive. Con: moves 840,042 set values of `jd_reg_number` (*working database*) and changes `get-statistics` (`src/tools/get-statistics.ts:204-205`) and the `Document` interface (`src/db/postgres.ts:26-29`) for no present need.
- *C.* **A JSONB `source_metadata` column.** Pro: one column for every source. Con: untyped dates, the foreign key to `publication_blocks` is lost, and the meaning of each key is defined nowhere in the schema.
- **D (recommended). Fence the existing columns, put new ones in extension tables.** The portal columns (`jd_reg_number`, `jd_reg_date`, `publication_block_id`, `view_date`, `has_svg`, `zip_file_length`) stay where they are under a check that they are NULL unless `source_id` is the Russian publication source, added `NOT VALID` and then validated. Any source-specific column a new source needs goes into a per-source extension table keyed by `documents.id`. Moving the Russian columns is a follow-up when something needs it. Pro: no data move; a second country cannot write into a Russian column by mistake; the rule for the future is the clean one. Con: Russia keeps a shape no other source may copy, which a reader has to be told (in the column comments).

*Recommendation:* D (drivers 1, 6).

### D6. Per-country text search configuration and the GIN indexes

All options add `countries.fts_config regconfig NOT NULL` (Russia: `russian`); a `regconfig` value is checked by PostgreSQL against the installed configurations. Open is how a query uses it and how the indexes are built.

- **A (recommended). The configuration of the requested country, written into the SQL as a literal; one expression index per configuration.** The database layer reads `fts_config` together with the country id, and before the value enters SQL text it must pass two checks, or the search is refused with a named error: the value matches `^[a-z][a-z0-9_]*$`, which leaves no room for a quote, a dot or a schema qualification and is tested without a database (the vitest suite runs on a mocked pool); and it is a configuration listed in `pg_ts_config`. Only then does it build `to_tsvector('<config>', dc.full_text) @@ plainto_tsquery('<config>', $1)`. For Russia the SQL text and the index expression stay exactly what they are today (`docker/postgres/init.sql:153-154`), so the plan does not change. A country with a new configuration gets its index from the migration that adds the country. Pro: Russian queries are unchanged in text, parameters and plan; no change to `document_content`. Con: each index covers every row, including rows of other languages (the existing English index already does); dynamic SQL needs both checks.
- *B.* **A configuration column on `document_content` and one index over `to_tsvector(fts_config, full_text)`**, the PostgreSQL pattern for mixed languages (*Prior art*). Pro: one index for every language, each row indexed once. Con: a new column every writer must fill (the content writer is already a gap, ADR 0002 F6); the Russian index expression changes, so the Russian plan must be measured again; whether a query whose `tsquery` configuration comes from a join can still use the index is not measured.
- *C.* **A stored generated `tsvector` column.** Pro: fastest search (*Prior art*). Con: a generated column cannot read `countries`, so it needs B's column as well; stores a second copy of the text in vector form.
- *D.* **Join `countries` and use `c.fts_config` per row in the SQL.** Pro: no literal, no extra query. Con: no expression index matches a configuration taken from another table, so every search computes `to_tsvector` over every candidate row; the cost on the snapshot is not measured.

*Recommendation:* A for now, because it is the only option under which the Russian search is provably the same (driver 2); revisit B when a third configuration is needed (*Confirmation*).

**A search with no country.** Today `query-laws` without `country_code` searches every document with the Russian configuration. With A:

- **(i) (recommended).** When `countries` holds one country, use its configuration: identical to today. When it holds more than one, refuse with a message that names the available codes and says that each country is searched in its own language, as `## Unknown country_code` already does for a code law7 does not hold (`docs/SCOPE.md:25`).
- *(ii).* Search each country with its own configuration and return the results grouped by country. Pro: more useful. Con: ranks from different configurations are not comparable, and the output shape for several countries is the rendering question of issue #111.
- *(iii).* One default configuration for all countries. Con: the mis-search issue #110 exists to remove.

*Recommendation:* (i) until issue #111 decides how several countries are rendered.

### D7. The country on `consolidated_codes`, and `uq_consolidated_codes_founding_act`

- **A (recommended). `country_id INTEGER NOT NULL REFERENCES countries(id)`**, backfilled with Russia's id, and the unique index redefined as (`country_id`, `original_eo_number`, `original_date`) under **the same name**. Keep `code` globally unique, so `code_article_versions`, `amendment_applications` and `court_decision_article_references` stay unambiguous without a country column of their own; a new country's code ids carry its own suffix, as Russia's carry `_RF`. Pro: the same country column as every other table; migrations `003` and `004` create the index with `IF NOT EXISTS` (`docker/postgres/migrations/003_consolidated_codes_official_acts.sql:245`), so keeping the name keeps a re-run of `003` a no-op. Con: a re-run of `004` after the new migration would write back the old index comment that says no country column exists (`docker/postgres/migrations/004_consolidated_codes_referents.sql:351-352`); the README order must say that `004` comes before it.
- *B.* **A country code column (`CHAR(2)`)** instead of the id. Pro: readable in a dump. Con: a second form of the same reference, the drift D1 removes.
- *C.* **Make `code` unique per country** and add a country to the three `code_id` tables. Pro: two countries may use the same code id. Con: changes four tables and every join on `code_id` for a collision no planned country has.
- *D.* **A separate table per country for codes.** Con: the consolidation queries and `get-statistics` would need a union per country.

*Recommendation:* A. The column is named `country_id`, not "jurisdiction" as the schema comment words it, because ADR 0002 D2 makes a sub-national jurisdiction a source of its country, not a country.

### D8. The final URI and redirect chain of a retrieval

ADR 0002 left this column to "issues #105 and #110" (table above).

- *A.* **Add it in this migration.** Pro: one schema change for the provenance tables. Con: the column's name and form are part of the manifest record (field groups 1-2, owned by the manifest ADR, `docs/adr/0002-source-adapter-contract-v0.md:135-136`); adding it here would fix a name before that ADR defines it.
- **B (recommended). Issue #105 owns it.** The manifest ADR defines the field (final URI, redirect chain, on `source_retrievals`, where a redirect happens per attempt, and whether `source_artifacts` needs the final URI); the migration that implements the manifest adds it. This ADR adds nothing to the provenance tables. Pro: one decision per file; the schema follows the record definition. Con: `official_pit` cannot be checked on live data until that migration lands (ADR 0002, *Consequences*, `docs/adr/0002-source-adapter-contract-v0.md:325`).
- *C.* **The shared fetch layer of issue #109 owns it.** Con: the fetch layer writes the column but does not define the record.

*Recommendation:* B. If the manifest ADR declines the field, it comes back here as an amendment by a new ADR.

### D9. Keeping `init.sql` in sync, idempotence and self-guards; backwards compatibility of tool output

**Sync with `init.sql`.**

- **A (recommended). Mirror the migration statement for statement** under a header naming the file, with an offline test that fails when the two differ, as for `013` (`docker/postgres/init.sql:422-426`; `scripts/test/test_source_provenance_sql.py`). The `INSERT INTO countries` seed changes to `'RU'` with `fts_config`, and the `consolidated_codes` seed gets its country. Pro: the model the repository already tests. Con: statements that only matter on an old database (the guarded updates) also run, as no-ops, on a fresh one.
- *B.* **Write the end state into the `CREATE TABLE` statements of `init.sql`** and rely on a test that compares a fresh database with a migrated one. Pro: a readable `init.sql`. Con: that comparison does not exist yet (proposed in issue #149, `docker/postgres/migrations/README.md:106`).

*Recommendation:* A; B arrives with issue #149.

**Idempotence and self-guards** (recommended for the plan below, no alternatives seen): every statement is guarded by the existence and the current shape of its object (`to_regclass`, `information_schema`, `pg_constraint`, `pg_get_indexdef`), so a second run changes nothing; and every guard that meets a shape it does not expect raises an exception instead of skipping. The cases known today: a `countries` code that is not two ASCII letters, or two codes equal but for case; a NULL `documents.country_id`; a non-empty `regional_codes` whose `country_id` is text; a country without an `fts_config` after the backfill. The file runs in one transaction, so a refusal changes nothing. The tables of `001_phase7c` are not created by `init.sql`, so every statement on them is guarded by `to_regclass(...) IS NOT NULL`.

**Backwards compatibility of tool output.**

- **A (recommended). No change to any tool's input, to any tool's output for Russia, or to any assertion on output or tool metadata in the vitest suite; one named exception, one fixture change.** The exception: `list-countries` prints the stored code (`src/tools/list-countries.ts:62`), so it prints `RU` instead of `ru`, the form every other tool already prints; it goes into `CHANGELOG.md`. Named with it, one type change: `Document.eo_number: string` (`src/db/postgres.ts:15`) becomes `string | null`, because D3 A drops `NOT NULL`. Russian rows keep a value (the D3 A check; *working database*: no NULL in 1,136,605 rows), so no Russian output changes, but `query-laws` (`src/tools/query-laws.ts:92`) and `get-law` (`src/tools/get-law.ts:30`) print `eo_number` as the document ID and would print `null` for a second country's document; what they print instead is G6, settled before a second country's documents are loaded. `fetch-and-ingest` also prints `eo_number` (`src/tools/fetch-and-ingest.ts:140`), but from the JSON of the Python script it runs, not from a database row, and that tool fetches only from kremlin.ru (`src/tools/fetch-and-ingest.ts:3`); it is unaffected while it stays Russian. The fixture: no design that reads the configuration from the database leaves `src/test/db/unknown-country.test.ts` literally unchanged, because its fake `countries` table holds no configuration (`:49-53`), its no-country test asserts that the search SQL names no `country_id` (`:138-144`), and its `country_id` 0 test runs against a fake that holds no country 0 (`:117-123`). The fake gains `fts_config` and the country the test names; its assertions stay as they are. The pull request lists these lines. Pro: honest about the one visible change, the one type change and the one fixture change. Con: "the existing vitest suite passes" from the issue is met at the level of assertions, not of files.
- *B.* **Not even `list-countries` changes:** it prints `lower(code)`. Con: a mask of the kind D1 removes.
- *C.* **Allow additive output now** (for example the `source_id` of each document). Con: an output contract change outside this issue; it belongs to issues #107 and #111.

*Recommendation:* A.

## Decision

Pending. The maintainer chooses an option for each of D1-D9. The recommendations above, in one table:

| Point | Recommended |
|---|---|
| D1 Stored code and lookup | A, upper case under a check, exact comparison, input case normalised; B, `001` made right by data, not edited |
| D2 Legacy country columns | A, normalise now; convert an empty `regional_codes`, refuse a non-empty one; drop `country_code` later |
| D3 Document key and `eo_number` | A, key columns next to `eo_number`, which stays as Russia's alias under a check |
| D4 Form of `source_id` | B, `official_sources` keyed by (`country_id`, `source_id`); Russia's value proposed as `publication.pravo.gov.ru` |
| D5 Source-specific columns | D, fence the existing ones; new ones in per-source extension tables |
| D6 Text search configuration | A, `countries.fts_config`, literal per country, one index per configuration; without a country, (i) |
| D7 `consolidated_codes` | A, `country_id`, same index name extended, `code` stays globally unique |
| D8 Final URI and redirect chain | B, owned by issue #105 |
| D9 `init.sql`, guards, output | A, mirrored with a test; guards that refuse; one named output change, `eo_number` typed nullable, one fixture change |

### Migration plan (sketch, not code)

One file, `docker/postgres/migrations/016_schema_generalisation.sql`: `016` is the next free prefix on `main` at `8096ffc`, and no open pull request touches the folder (`gh pr list` on 2026-12-19 at 05:16 UTC); re-check before writing it, since the manifest work may claim a number first. One transaction, in this order:

1. **Refusals first.** Check the cases listed under D9 and raise with a message naming the table and value.
2. **`countries`.** Upper-case the codes; add the shape check (guarded `DO` block); add `fts_config regconfig`, set Russia's to `russian` where NULL; then `SET NOT NULL`.
3. **Legacy tables** (each guarded by `to_regclass`): upper-case `country_code`, add its check; convert an empty text-keyed `regional_codes` to the shape of `001_phase7c`.
4. **`official_sources`.** Create it; insert Russia's publication source with `ON CONFLICT DO NOTHING`, taking Russia's id from `SELECT id FROM countries WHERE code = 'RU'`, never a constant `1` (G1 removes the same constant from the importers); if that query returns no row, the migration stops.
5. **`documents`.** Add `source_id` and `source_doc_id_kind` (each with a constant default dropped right after, so existing rows get the value without a rewrite and later inserts must name it; to be confirmed on a scratch copy), add `source_doc_id`, backfill it from `eo_number` where NULL; `SET NOT NULL` on the four key columns; create the unique index and the composite foreign key; drop `NOT NULL` on `eo_number`; add the `eo_number` check and the D5 fence `NOT VALID`, then validate both. The default trick spares only the two constant columns: the backfill `UPDATE documents SET source_doc_id = eo_number WHERE source_doc_id IS NULL` writes a new version of every row, 1,136,605 on the working database, and leaves as many dead ones. `VACUUM ANALYZE documents` follows once the transaction has committed; it cannot run inside a transaction block, so it is a separate step in the README order, not a statement of `016`.
6. **`consolidated_codes`.** Add `country_id`, backfill it with `SELECT id FROM countries WHERE code = 'RU'` (never a constant `1`), `SET NOT NULL`; replace the definition of `uq_consolidated_codes_founding_act` only when `pg_get_indexdef` shows it without `country_id`; rewrite its comment and the table comment of `init.sql:266-272`.
7. **Comments** on every new column and table, in the style of `013`.

The same pull request changes: `init.sql` (mirror and seeds); the two `documents` writers; `getCountryIdFromCode`, `searchWithTsQuery` and the no-country path; the comment and the literal `'RU'` of `get-regional-koap-article.ts:97-101` (issue #110, step 3); the migrations README (a row for `016`, known gap 4 closed, `016` after `004` in the order for a restored backup); `CHANGELOG.md`. It needs no ordering with PR #121 beyond a rebase: whichever merges second carries the configuration into `buildOrTsQuery`.

### Tests (sketch)

- **Offline SQL test** (pytest, always runs): the file uses only guarded or idempotent statements; `init.sql` mirrors it statement for statement; every `UPDATE` has a guard; every `source_id` literal in a constraint of `016` or `init.sql` is a value the same file seeds into `official_sources` (D3 A); no statement takes a country id as a constant.
- **Scratch-database test** (opt-in with `LAW7_TEST_SCRATCH_DB`, refusing `law7`): run `016` twice on a copy of a restored backup and on a fresh `init.sql` database; the second run changes no schema object and no row; the two databases end with the same definitions for every object `016` touches. Two countries hold the same `source_doc_id`; the same (country, `source_id`, `source_doc_id`) is refused; a second country's code with Russia's founding-act number and date inserts; `'ru'` is refused by the check; a non-Russian row with `jd_reg_number` set is refused by the fence; a database with a non-empty text-keyed `regional_codes` makes `016` stop and change nothing.
- **Vitest:** `getCountryIdFromCode` sends `code = $1` with the upper-cased input and throws for `RUS`, `''` and `R1` without a query; `searchDocuments` for a mocked second country with `fts_config` `english` builds SQL that names `english` and not `russian`; an `fts_config` that fails `^[a-z][a-z0-9_]*$` (for example `russian'`, `public.russian`, `Russian`) is refused before any search SQL is sent; a search with no country and two countries held is refused; no SQL string in `src/` contains the literal `'russian'` or a country code; existing assertions unchanged.
- **Pytest:** both writers set the key columns and upsert on the new key.

### Follow-up tasks

| # | Task | Where |
|---|---|---|
| G1 | Importers resolve the country by code instead of `country_id = 1`. | `scripts/indexer/postgres_indexer.py:71`; `scripts/search_and_ingest.py:65`; `scripts/country_modules/russia/import/import_regional_koap.py:49-50` |
| G2 | Python identifiers move from alpha-3 to alpha-2 upper case (ADR 0002 F7, through issue #109). | `scripts/country_modules/registry.py:44-47`; `scripts/country_modules/russia/scrapers/pravo_api_client.py:40-42` |
| G3 | Drop the redundant `country_code` columns once their readers and writers use `country_id` (D2). | `src/tools/get-regional-koap-article.ts:121`; tables of `001_phase7c` |
| G4 | Generalise or delete `searchArticles`, which has no caller. | `src/db/consolidation_queries.ts:331-352` |
| G5 | Reword the `query-laws` description ("PostgreSQL Russian full-text search") when a second country is loaded, through issue #111. | `src/tools/query-laws.ts:70`, `:107` |
| G6 | `get-law` can address only documents that have an `eo_number`, and `get-law` and `query-laws` print `eo_number` as the document ID, which is NULL for a second country (`Document.eo_number` becomes `string \| null`, D9 A); a country or source input, and what they print instead, are an output contract change for issues #107 and #111. `fetch-and-ingest` prints the `eo_number` of its Russian-only Python script and changes only if that tool is generalised. | `src/tools/get-law.ts:12`, `:30`; `src/tools/query-laws.ts:92`; `src/db/postgres.ts:15`; `src/tools/fetch-and-ingest.ts:140` |
| G7 | Move the fenced Russian columns to an extension table when a reader or a pack needs it (D5). | `docker/postgres/init.sql:97-112` |
| G8 | The court decision indexes in Russian and English are read by no query in `src/`; left as they are. | `docker/postgres/init.sql:900-903` |

## Still open

- Russia's `source_id` value (D4 proposes `publication.pravo.gov.ru`), and the `source_id` of the other Russian sources (kremlin.ru for codes, court and ministry sites), which the declaration of issue #109 names.
- Whether `official_sources` also stores the declaration (licence, horizon, profiles), or the declaration stays in adapter code only: issues #105 and #112.
- The final URI and redirect chain: issue #105 (D8).
- Rows the second writer may create. `scripts/search_and_ingest.py:277-290` stores under `eo_number` either a pravo.gov.ru `nd` or, when none is found, the synthesised `KREMLIN_{bank_id}`; the backfill of D3 A would mark both as native identifiers of Russia's publication source, and ADR 0002 D4 forbids the synthesised form. *Working database:* none today, every one of the 1,136,605 `eo_number` values is 16 digits. Which `source_id` such rows get, and whether `016` refuses them, is decided with the writer change of D3 A.
- How results for several countries are rendered in one answer: issue #111 (D6 (ii)).
- Not measured: the duration of the backfill on the snapshot; whether the public backup has the `regional_codes` shape of the working database. Read from the code, the migrations README lists what the backup is known to contain (`docker/postgres/migrations/README.md:90-93`); its `:92` says the backup contains the tables of `001_phase7c` with `court_decisions` in that file's shape; if `regional_codes` came from that file as `court_decisions` did, the backup has its integer `country_id` and `country_code`, not the working database's `VARCHAR(3) 'RUS'`. The README says nothing of `regional_codes` itself, no restored copy has been checked for it, and `:95` keeps other effects "Not determined". D2 A's guard refuses a non-empty text-keyed `regional_codes` either way; whether a parameterised `regconfig` would also match the expression index (it would remove the literal of D6 A).

## Consequences

- Easier: a second country's documents and codes insert without touching Russia's keys; each country is searched in its own language.
- Easier: one stored country-code form, enforced by checks, with no mask in the lookup.
- Harder: Russian documents carry their identifier twice (`eo_number`, `source_doc_id`), held equal by a check, until the alias is retired.
- Harder: every new text search configuration adds an index over every row, until D6 B replaces it.
- Harder: the redundant `country_code` columns and the fenced Russian columns remain as named debt (G3, G7).
- Given up: a search across several countries in one call, until issue #111 settles its output.

## Confirmation

Reopen this decision if any of the following is observed:

- **A key that does not fit.** The UK pilot (issue #113) or the data pack loader (issue #112) needs a document key part other than (country, `source_id`, `source_doc_id`). One case is enough.
- **The Russian search changes.** After the migration, `EXPLAIN` of the `query-laws` search with `country_code: "RU"` on a restored copy no longer uses `idx_document_content_full_text_russian`, or a Russian tool output in the vitest suite or the backup tests differs.
- **The index cost of D6 A.** A third text search configuration is needed: per-configuration indexes would then index every row three times, and D6 B is reconsidered.
- **A fence that blocks a real source.** A second official source of Russia needs one of the fenced columns.

## References

- [Issue #110](https://github.com/mikhashev/law7/issues/110): this decision. [Issue #120](https://github.com/mikhashev/law7/issues/120): the epic and its gates.
- [Issue #105](https://github.com/mikhashev/law7/issues/105) (manifest), [issue #107](https://github.com/mikhashev/law7/issues/107) (provenance in `get-law`), [issue #109](https://github.com/mikhashev/law7/issues/109) (adapter kit), [issue #111](https://github.com/mikhashev/law7/issues/111) (rendering config), [issue #112](https://github.com/mikhashev/law7/issues/112) (data pack), [issue #113](https://github.com/mikhashev/law7/issues/113) (UK pilot), [issue #116](https://github.com/mikhashev/law7/issues/116) and [PR #121](https://github.com/mikhashev/law7/pull/121) (OR fallback), [issue #149](https://github.com/mikhashev/law7/issues/149) (schema comparison in CI).
- ADR [0001](0001-provenance-storage.md) (provenance storage) and ADR [0002](0002-source-adapter-contract-v0.md) (source adapter contract v0).
- `docker/postgres/migrations/README.md` (migration rules); `docs/SCOPE.md` sections 1 and 2.1; `docs/GLOSSARY.md`.
- PostgreSQL 15, text search tables and indexes, read 2026-12-19: <https://www.postgresql.org/docs/15/textsearch-tables.html>
- PostgreSQL 15, `ALTER TABLE`, read 2026-12-19: <https://www.postgresql.org/docs/15/sql-altertable.html>
- OASIS Akoma Ntoso naming convention v1.0: <https://docs.oasis-open.org/legaldocml/akn-nc/v1.0/os/akn-nc-v1.0-os.html>
