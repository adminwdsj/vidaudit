# Audit Regression Report (2026-02-19 15:31)

- database_url: `sqlite://data/audit.db?mode=rwc`
- database_path: `/Users/mac/Code/001-Web/ai剧本审计/audit-api-rust/data/audit.db`
- limit: `50`

## Result

- status: FAIL
- total_reports: 17
- parse_ok: 17/17 (100.0%)
- schema_ok: 5/17 (29.4%)
- evidence_ok: 17/17 (100.0%)

## Thresholds

- min_parse_rate: 95%
- min_schema_rate: 95%
- min_evidence_rate: 95%

## Failure Samples (top 20)

- 68ebce3b-4cfa-4ef2-b5f0-e56b720d3f41 | l4VXcTvPsYk | 2026-02-16T13:56:53.444491+00:00 | missing_or_invalid:executive, missing_or_invalid:attention, missing_or_invalid:psychology, missing_or_invalid:execution, missing_or_invalid:details
- 33ae6020-bd01-4943-9141-e4eba99b4a5f | l4VXcTvPsYk | 2026-02-16T13:56:44.034203+00:00 | missing_or_invalid:executive, missing_or_invalid:attention, missing_or_invalid:psychology, missing_or_invalid:execution, missing_or_invalid:details
- 9d8b4f1c-27fa-4698-a610-ef0e233debc7 | l4VXcTvPsYk | 2026-02-16T13:56:23.230989+00:00 | missing_or_invalid:executive, missing_or_invalid:attention, missing_or_invalid:psychology, missing_or_invalid:execution, missing_or_invalid:details
- 09ade93f-c731-4cb5-ad04-61776ed175da | 9bZkp7q19f0 | 2026-02-16T13:53:01.295885+00:00 | missing_or_invalid:executive, missing_or_invalid:attention, missing_or_invalid:psychology, missing_or_invalid:execution, missing_or_invalid:details
- bc9d1551-750c-453e-b6b8-7d09fda79218 | 9bZkp7q19f0 | 2026-02-16T13:53:00.650557+00:00 | missing_or_invalid:executive, missing_or_invalid:attention, missing_or_invalid:psychology, missing_or_invalid:execution, missing_or_invalid:details
- ba2746d7-2392-49b2-b1ca-bef95f641287 | 9bZkp7q19f0 | 2026-02-16T13:52:43.570118+00:00 | missing_or_invalid:executive, missing_or_invalid:attention, missing_or_invalid:psychology, missing_or_invalid:execution, missing_or_invalid:details
- 9304e03f-2817-4615-aea5-a987ec429fc0 | f8LJloSamwg | 2026-02-16T13:50:57.028254+00:00 | missing_or_invalid:executive, missing_or_invalid:attention, missing_or_invalid:psychology, missing_or_invalid:execution, missing_or_invalid:details
- e6385d8b-443c-444d-9ecc-9fa8fc2d158c | f8LJloSamwg | 2026-02-16T13:50:51.626575+00:00 | missing_or_invalid:executive, missing_or_invalid:attention, missing_or_invalid:psychology, missing_or_invalid:execution, missing_or_invalid:details
- f39fa98a-6242-402e-a289-e6202cbc0320 | f8LJloSamwg | 2026-02-16T13:50:05.686842+00:00 | missing_or_invalid:executive, missing_or_invalid:attention, missing_or_invalid:psychology, missing_or_invalid:execution, missing_or_invalid:details
- 3d137279-e088-4b1e-9642-31f77646e125 | eMekNbFFTdI | 2026-02-16T13:48:36.099284+00:00 | missing_or_invalid:executive, missing_or_invalid:attention, missing_or_invalid:psychology, missing_or_invalid:execution, missing_or_invalid:details
- bf05f162-db42-4acb-b62c-4b13ebf870e9 | eMekNbFFTdI | 2026-02-16T13:47:48.528055+00:00 | missing_or_invalid:executive, missing_or_invalid:attention, missing_or_invalid:psychology, missing_or_invalid:execution, missing_or_invalid:details
- a4916289-545a-4a57-a001-d93ff7807930 | eMekNbFFTdI | 2026-02-16T13:47:39.349608+00:00 | missing_or_invalid:executive, missing_or_invalid:attention, missing_or_invalid:psychology, missing_or_invalid:execution, missing_or_invalid:details