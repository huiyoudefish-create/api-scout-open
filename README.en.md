# API Scout · Offline API Testing Workbench

A lightweight, offline-first Python/Tk tool for developers, QA engineers and learners. Turn synthetic HTTP observations into reviewed test cases, run controlled local checks, and inspect evidence reports.

## Languages

The desktop starts in Chinese on a Chinese system locale and English otherwise. Click **中文 / English** in the main workbench to switch without re-importing samples, resetting approvals, executing cases, or changing report JSON. The test-project editor opens in the selected language; close it (save any draft first) and switch at the main workbench to change its language. The language choice applies to the current session. User-entered names, query values and actual report JSON remain unchanged.

## Quick start

Use a complete source copy in a separate writable folder. Python 3.11+ with Tk is required for the GUI. No third-party runtime packages are needed. Windows has been tested with Python 3.14.4; other versions or clean installations are not comprehensively verified.

    python -IB scout.py import tests/fixtures/air.json
    python -IB check_source.py -v
    python -IB desktop.py

The first command accepts three synthetic observations. The second runs three built-in standard-library checks, including eight local AIR cases. The third opens the desktop.

1. Import the air sample. In the API Catalog choose **Create V1 review**.
2. Read and approve the contract, preview each case and select **Confirm case**.
3. In Run, execute confirmed cases and save a report. Reports shows the expected and actual values. In JSON mode the original structured report is unchanged.
4. To practice a failure, select the wrong-value V2, approve and confirm AIR-01 again. HTTP 200 with an incorrect record count is a failure.
5. For a different synthetic business example, open **Test projects / New case**. Select the stock example, enter a fictional project name, save, preview and confirm. The fixed response has HTTP 200, stock 7, and available=true. Change the expected status to 404, save, preview and confirm again, then compare the failed report. History is read-only; viewing or copying it does not rerun requests.

## Scope and safety

Only authorized local synthetic testing is supported in the public source edition. Do not import or upload real HAR files, credentials or business data, or target unauthorized services. Mock suggestions are not real model calls. Arbitrary real API execution, broad external-tool compatibility, clean-machine verification and public binary distribution are not supported claims. Runtime reports and drafts remain in the local working copy; back them up before changing versions. The public source contains the minimal checks rather than the complete private regression corpus.

See [SOURCE.md](SOURCE.md) for verification, contribution and security-reporting guidance. Include the operating system, software version, minimal synthetic reproduction, expected/actual result and test evidence. Do not send original captures, credentials or private logs. Report security concerns privately to a verified maintainer.

API Scout is distributed under [MIT](LICENSE); see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for the preserved notice of Reverse API Engineer. Maintained by huiyoudefish-create, with AI-assisted development and review using GPT, Codex and DSH.
