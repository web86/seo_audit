# Framer SEO Audit

A lightweight, read-only command-line tool for technical SEO, structured data and AI-search readiness audits of Framer websites.

**Python 3.9+ · Standard library only · No API keys required**

## Features

- Discover pages through XML sitemaps, `llms.txt`, HTML and Markdown links, or explicit seed URLs.
- Audit titles, descriptions, canonical URLs, HTML language, H1 headings, Open Graph images and indexing directives.
- Parse JSON-LD and check expected schema types, unresolved CMS variables, entity references, breadcrumbs and product attributes.
- Check Markdown availability and approximate robots.txt rules for search and AI crawlers.
- Retry incomplete responses, including Framer's `optimized-stale` pages.
- Support staging-to-production domain migrations and intentionally non-indexable websites.
- Detect duplicate titles, descriptions and product SKUs; report shared Open Graph images separately.
- Export a UTF-8 CSV report with errors, warnings, notes and discovery sources.

## Quick start

```bash
git clone https://github.com/web86/seo_audit.git
cd seo_audit
python3 framer_seo_audit_v3.py --url https://example.com --csv seo-audit.csv
```

No package installation is required.

## Usage examples

### Production website

```bash
python3 framer_seo_audit_v3.py \
  --url https://example.com \
  --discover all \
  --expect-index \
  --retries 3 \
  --csv production-audit.csv
```

### Staging website before a domain migration

```bash
python3 framer_seo_audit_v3.py \
  --url https://staging.example.com \
  --canonical-domain https://example.com \
  --expect-noindex \
  --discover all \
  --csv staging-audit.csv
```

The canonical-domain option specifies the expected structured-data origin. The HTML canonical may still use the staging origin.

### Audit pages not listed in a sitemap

```bash
python3 framer_seo_audit_v3.py \
  --url https://example.com \
  --discover markdown \
  --llms-file llms.txt \
  --seeds-file urls.txt
```

Use one URL or path per line in `urls.txt`. Lines beginning with `#` are ignored. This is useful for unlinked CMS entries.

### Sitemap-only audit

```bash
python3 framer_seo_audit_v3.py https://example.com --discover sitemap
```

## Command-line options

| Option | Description |
| --- | --- |
| `site` or `--url URL` | Website to audit (provide one, not both). |
| `--canonical-domain URL` | Expected production origin for structured data. |
| `--discover {all,markdown,sitemap}` | Discovery strategy; default: all. Markdown mode includes HTML links. |
| `--profile {generic,gusto,golden-lily}` | Generic or site-specific schema checks; default: generic. |
| `--gusto` | Legacy alias for the gusto profile. |
| `--expect-noindex` | Expect pages to remain excluded from indexing. |
| `--expect-index` | Expect indexable pages and review sitemap coverage. |
| `--llms-file FILE` | Local llms.txt used for additional seeds. |
| `--seeds-file FILE` | Additional URL inventory. |
| `--seed URL` | Add a single URL or path; repeatable. |
| `--max-pages N` | Limit audited pages; default: 300. |
| `--delay SECONDS` | Request pacing; default: 0.6. |
| `--retries N`, `--recheck N` | Additional page audit attempts; default: 3. |
| `--user-agent STRING` | Override the default audit user agent. |
| `--lang CODE` | Expected HTML language, e.g. en. |
| `--csv FILE`, `--output FILE` | CSV destination; default: seo-audit.csv. |
| `--fail-on-error` | Return a nonzero exit code on technical errors or incomplete discovery, including site-level flags in launch mode. |
| `--help` | Display command-line help. |

The bundled gusto and golden-lily profiles contain site-specific route and schema expectations. Use the generic profile for unrelated websites.

## Reading the report

| Status | Meaning |
| --- | --- |
| OK | No page-level errors or warnings detected. |
| REVIEW | One or more warnings require manual review. |
| ERROR | One or more technical errors detected. |

The CSV includes HTTP status, final URL, metadata, indexing directives, JSON-LD types, expected types, SKU, Markdown status, server timing, SSG status, attempts, discovery sources, sitemap membership, errors, warnings and notes.

Shared Open Graph images may be intentional. Site-level warnings are also printed in the terminal. An OK result does not guarantee search indexing.

## Limitations

- This is a heuristic technical audit, not a complete Schema.org or Google rich-results validator.
- The tool reads HTTP responses; it does not execute browser JavaScript.
- Unlinked pages may be missed without explicit seed URLs.
- robots.txt checks use Python's robotparser and do not replicate every crawler's behavior.
- Setting a Googlebot user agent does not establish how verified Googlebot requests are treated.
- Only audit websites you are authorized to test, and adjust request pacing for the target.
- The script does not modify the audited website.

## Author

[web86](https://github.com/web86)
