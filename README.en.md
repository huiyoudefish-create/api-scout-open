# API Scout · From expectations to verdicts

[中文](README.md) · Source edition

How can the same HTTP 200 response pass one test and fail another? This Python/Tk workbench separates the rule, the assertion, human review, permission to send and the observed result. You can point to the exact check that failed.

## Try two exercises

Use the root of a separate writable source copy. Preserve the directory layout and original bytes. Use Python 3.11+ with Tk for the desktop. No third-party Python runtime packages are required. These commands inspect a synthetic sample, run three standard-library checks and open the desktop. The second command includes eight automated fixed AIR cases using local loopback. Run it only where permitted.

    python -IB scout.py import tests/fixtures/air.json
    python -IB check_source.py -v
    python -IB desktop.py

1. From the empty workbench, open **Expectation guide** and choose A2. GET /demo/items reads a synthetic list.
2. Read S1-v1. Rule 1 specifies HTTP 200. Rule 2 requires an array in data. Choose DOCUMENTED twice. Unresolved or conflicting sources allow reading but block review and sending.
3. Choose 200 and array. Review both checks yourself. Review sends nothing.
4. Prepare separately and confirm once within 30 seconds. The app uses its own temporary port on 127.0.0.1. Editing, expiry and retesting require fresh review and permission.
5. Compare the two result lines. A2 should PASS only the selected status and type checks. Switch to A1. Keep HTTP documented but choose HUMAN_CONFIRMED for data and deliberately expect object. Review, prepare and confirm again. The actual array produces a teaching FAIL. This establishes neither a backend defect nor the correctness of counts or stock. Cancellation and blocking give no business verdict.

Expand the window report for details. Explicitly clear it after 20 records. Closing this window discards its records. Switch languages or use professional mode in the main window for supported evidence and JSON views.

## Explore existing workflows

- Open the air example, create a V1 review, approve the contract, preview and confirm each case, then run and inspect reports. Try V2 for a value mismatch. In Test projects, select the stock example, save, preview and confirm. Change the expectation and review again. The separate one-shot and fixed project windows retain their own permission steps.
- Preview, draft and review supported subsets of authorized local synthetic OpenAPI or Postman JSON. The scout.py verbs openapi, postman, draft-openapi and draft-postman take an absolute local JSON path. Imported endpoints are never contacted.
- Try offline comparison and a local draft below. Replace air with arrays or missing to compare another sample. Substitute the returned sheet_id for SHEET. Inspect show first. Approve V1 and confirm the case only if you agree with the expectations. Export returns data without sending requests.

    python -IB scout.py compare tests/fixtures/openapi_match.json air
    python -IB scout.py draft --contract tests/fixtures/air_contract_v1.json tests/fixtures/air.json
    python -IB scout.py show SHEET
    python -IB scout.py approve SHEET 1
    python -IB scout.py confirm SHEET AIR-01 1
    python -IB scout.py export SHEET 1 AIR-01

## Evidence and limits

Use synthetic data only. Projects, drafts and historical reports can persist locally. Keep real captures, accounts, secrets and business data out. This exercise tool cannot run arbitrary URLs or call live models. It does not replace Apifox or Postman.

One reported Windows 11 AMD64 26300.9457 source trial used Python 3.14.4, Tk 8.6.15, 1024×768 and Tk scaling 1.33300533. It covered automated A2, A1 and retest steps plus a manual A2 run. The user reported improvements in report folding, source labels and missing-choice prompts. Other DPI settings for this reduced tree, unaided learner outcomes, independent OS resource events and the complete desktop matrix remain unverified. No executable is supplied.

A personal project led by huiyoudefish-create with AI-assisted development and review. The public source is provided under the [MIT License](LICENSE); third-party materials retain their respective terms and [notices](THIRD_PARTY_NOTICES.md).
