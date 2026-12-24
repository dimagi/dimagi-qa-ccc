# Maestro Mobile Tests

Pilot Maestro port of the Appium mobile suite in `tests/mobile_tests/`. Covers `test_tc_01` and `test_tc_02` only — see `docs/superpowers/specs/2026-07-06-maestro-mobile-migration-pilot-design.md` for the full migration plan.

## Prerequisites
- A JDK on `JAVA_HOME` (Maestro needs it to run). Android Studio ships one — point `JAVA_HOME` at its `jbr` folder (e.g. `...\Android\Android Studio\jbr`) rather than installing a separate JDK.
- Maestro CLI installed (`curl -Ls "https://get.maestro.mobile.dev" | bash`), with `~/.maestro/bin` on `PATH`.
- Android SDK platform-tools/emulator on `PATH` (`adb`, `emulator`), with `ANDROID_HOME` set.
- Android Studio emulator running, or a physical device connected over ADB. On this repo's dev machine, the emulator (`Medium_Phone_API_36.0`) needed `-gpu swiftshader_indirect` — the default hardware GL renderer crashed on launch.
- The staging APK installed on that target — it currently lives at `../app/app-cccStaging-release.apk` (i.e. `dimagi-qa-ccc/app/`, not `commcare-android/app/`): `adb install -r -g ../app/app-cccStaging-release.apk`. The `-g` grants all runtime permissions at install time, avoiding a string of permission dialogs on first launch.

## Running a flow directly
maestro test flows/login_signup_success.yaml

## Running via the data-driven runner
python scripts/run_tests.py TC_1
python scripts/run_tests.py TC_2

Any flow can also be run by its file name. The runner fills in the account from the flow's
`WORKER_BY_FLOW` entry in `test_data/mobile_workers.yaml` (staging unless `--app-env prod`),
so no BrowserStack credentials are needed and nothing is typed by hand. The exception is the
`pid_*` flows, which need their case key (e.g. `PID_48`):

    python scripts/run_tests.py profile_view.yaml

## Running on BrowserStack
python scripts/run_on_browserstack.py

Uploads `app/app-cccStaging-release.apk` and the `flows/` folder to BrowserStack App Automate via its REST API (no `browserstack-sdk` CLI wrapper exists for Maestro — this hits the API directly), triggers a build against `Google Pixel 7-13.0` (matching the existing Appium suite's device), polls until it finishes, and prints the result. Exits non-zero on failure.

Credentials: reads `BROWSERSTACK_USERNAME`/`BROWSERSTACK_ACCESS_KEY` from the environment first, falling back to the `[browserstack]` section of `settings.cfg`. This is the **same `settings.cfg` at the repo root that the existing Appium/Selenium setup already uses** — no new file or location; if you already have it configured for the old suite, nothing extra is needed. On CI the values come from the repo's existing `BROWSERSTACK_*` secrets as environment variables, so `settings.cfg` is only needed for local runs.

Only `login_signup_success.yaml` and `login_account_locked.yaml` are passed via the `execute` parameter — the `shared_*.yaml` files (`shared_login_signup.yaml`, `shared_backup_code.yaml`, and the rest) are sub-flows only, invoked via `runFlow`, and would fail if BrowserStack tried to run them standalone. They still have to be in the zip, which is why the whole `flows/` folder is uploaded rather than just the flows being executed.

**Zip structure matters**: BrowserStack requires every file to sit inside a single root folder within the uploaded zip (`flows/login_signup_success.yaml`, not flat at the zip root) — a flat zip fails with `BROWSERSTACK_TESTSUITE_PARSE_ERROR`. The `execute` paths themselves are relative to that root folder's *contents*, so they do **not** repeat the folder name (`login_signup_success.yaml`, not `flows/login_signup_success.yaml`).

## Debugging
maestro studio   # interactive element inspector against the running emulator/device

Alternative when you can't/don't want to use Maestro Studio's browser UI: `adb shell uiautomator dump /sdcard/window_dump.xml && adb pull //sdcard/window_dump.xml` (note the double leading slash on the remote path in Git Bash — a single `/` gets mangled by MSYS path conversion) gives you the same UI hierarchy as a static XML file.

## Confirmed selectors (no resource-id in the Appium locators file)
- Navigation drawer / hamburger icon: no resource-id, but has `content-desc="Open navigation drawer"` — use `tapOn: {text: "Open navigation drawer"}` (Maestro's `text:` selector matches accessibility content-description too).
- Toolbar overflow ("three-dot") menu: `content-desc="More options"` — use `tapOn: {text: "More options"}`.

## Known environment quirks (this emulator image)
- **Google phone-number / Smart Lock autofill sheet** pops up automatically whenever a phone-number-adjacent input field gains focus (country code, phone number, even the name field triggered a "stylus tips" variant) and steals the keystrokes meant for the underlying field. Fix applied throughout the flows: after `tapOn` on a text field, add `tapOn: {text: "Cancel", optional: true}` to dismiss it if present, then `tapOn` the field again before `inputText` — the popup only appears on first focus.
- **`assertVisible`/`tapOn` on `text:` selectors require a full match, not substring.** Popup body text that continues past your target phrase (e.g. "You have entered the wrong Backup Code. Please try again...") won't match a plain substring — wrap it as `.*your phrase.*`.
- **Device-level location prompts** (Google's "Location Accuracy" dialog, then the app's own "Enable Location Service" screen) block the very first sign-up attempt after a fresh install/clear. `adb shell cmd location set-location-enabled true` isn't sufficient on its own — you also have to tap through the Google Location Accuracy dialog once (choosing "Turn on") and relaunch the app for it to pass the check.
- **`maestro test`/`run_tests.py` need `maestro`, `adb`, and `java` resolvable via a real Windows `PATH` search**, not just a shell alias — Python's `subprocess.run` on Windows won't find `maestro.bat` from a bare `"maestro"` without `shutil.which` resolving it first (already handled in `run_tests.py`).

## The APKs in app/ must be qaAutomation builds

`app/app-commcare-release.apk` (prod) and `app/app-cccStaging-release.apk` (stage) are
**qaAutomation** builds (`BuildConfig.IS_QA_AUTOMATION = true`), not the APK attached to a
commcare-android GitHub release. A plain release build opens biometric/PIN setup right after
the phone number, asks for biometrics on every PersonalID unlock and needs a real camera for
the signup photo, so every flow fails on it. `apk_check.py` refuses such an APK up front.

To move the suite to a new release `X.Y.Z`:

1. Dispatch commcare-android's `commcare-android-pr-workflow.yml` on the release tag, passing
   commcare-core's commit for the same tag (without it the build cannot resolve `:commcare-core`):
   `gh workflow run commcare-android-pr-workflow.yml -R dimagi/commcare-android --ref commcare_X.Y.Z -f commcare_core_sha=$(gh api repos/dimagi/commcare-core/commits/commcare_X.Y.Z -q .sha)`
2. From that run, download `commcare-qaAutomation-release-apk` and
   `ccc-staging-qaAutomation-release-apk` (kept 3 days) and save them as
   `app/app-commcare-release.apk` and `app/app-cccStaging-release.apk`.
3. `python maestro_mobile/scripts/apk_check.py check --app-env prod --expect-version X.Y.Z`,
   and the same for `stage`.

## Stage runs on the latest dev build

Stage runs can test the dev build instead of the committed cccStaging APK (QA Plan B1/B3):
`maestro_mobile/scripts/dev_build.py` takes the `ccc-staging-qaAutomation-release-apk`
artifact from a commcare-android `master` build. It reuses a build of master's current
commit, waits for one that is still running, or dispatches one (about 30 minutes, passing
commcare-core's `master` commit as `commcare_core_sha`). If master's newest build failed, it
falls back to an older master build and says so in the job summary.

- **Manual runs:** choose `latest dev build` for `stage_apk`.
- **Weekday schedule:** uses the dev build whenever the `COMMCARE_ANDROID_TOKEN` secret
  exists, and the committed file until then. The token (requested in the A1 interrupt
  ticket) must be able to read commcare-android's Actions artifacts and run its workflows.
- **Locally:** `COMMCARE_ANDROID_TOKEN=$(gh auth token) python maestro_mobile/scripts/dev_build.py --artifact ccc-staging-qaAutomation-release-apk --out app/app-cccStaging-release.apk`

## Developer-written flows (demo videos)

Mobile developers can write the Maestro flow for their own change: the same flow is
QA's automated test for the feature and the script their `record-mobile-demo` skill
(dev-utils plugin) records as a captioned demo video for the commcare-android PR. The
process was agreed in the "Maestro for QA Automation and Demo Videos" doc.

**Where it goes.** Connect and PersonalID flows go here, in `maestro_mobile/flows/`. A
feature that touches both Connect and CommCare screens in the shared APK also goes here;
mention it in the PR so the CommCare mobile QA side knows.

**Writing the flow**
- Start from an existing flow of the same area, for example `profile_view.yaml`. Reuse the
  `shared_*.yaml` subflows for setup and sign-in instead of repeating their steps.
- Account details (phone number, backup code, names) go in `test_data/mobile_workers.yaml`;
  `run_on_browserstack.py` writes them into the flow's `env:` block at upload time. A flow
  file never contains a phone number.
- Give each meaningful step a `label:`, a short imperative caption such as
  `"Open Manage Profile"`. Labels don't change the test; they become the video captions.
  A label never replaces an assertion.
- `shared_*.yaml` and `seed_*.yaml` subflows carry no labels: the video starts at the first
  labelled step, so labels there would put setup into every demo.
- In the flow's header comment, reference the Jira ticket and the test case IDs the flow covers.
- A flow that creates or changes shared data restores it.
- Add the flow's file name to `TEST_FLOWS` in `scripts/run_on_browserstack.py`. The runner
  runs only the flows listed there, so an unlisted flow is uploaded but never run.
- If the flow can't run on BrowserStack (for example the offline half of a feature), add it to
  `NOT_RUN` in `playwright_web/tests/unit/test_maestro_flow_rules.py` instead, with a one-line
  reason.
- Add the flow to `WORKER_BY_FLOW` in `scripts/run_on_browserstack.py`, naming its entry in
  `test_data/mobile_workers.yaml`, so the runners can fill in its account. Sub-flows need no
  entry: they inherit the values through `runFlow`.
- Run it on your emulator with `python scripts/run_tests.py <flow>.yaml` until it passes.

`playwright_web/tests/unit/test_maestro_flow_rules.py` checks the label and phone-number
rules on every flow, and that every flow is run by something (`TEST_FLOWS`, a web test or
`test_data`), and runs with the unit tests on each PR.

**Getting it merged**
1. Open the flow as a **draft** PR here, on a branch named for the ticket, using the
   `maestro_flow` PR template (add `?template=maestro_flow.md` to the compare URL). Link the
   commcare-android PR, and say which build the video came from. The automatic PR run uses the
   release APK committed in `app/`, so a flow for an unreleased feature shows as failed until
   that version ships. That is expected while the PR is a draft.
2. QA runs it on BrowserStack: dispatch `maestro_mobile.yaml` on the PR branch with
   `flows` set to just this flow (and `stage_apk: latest dev build` for an unreleased
   feature). QA fixes device-specific problems or hands them back with details.
3. Once the feature is in a release, re-run the flow on the qaAutomation build of the
   release tag and update it if needed. QA then reviews it against the checklist and merges.

The developer owns the flow until it merges. After that, a PR that changes the same screen
updates the flow in the same change; QA maintains it otherwise and triages flakiness.
