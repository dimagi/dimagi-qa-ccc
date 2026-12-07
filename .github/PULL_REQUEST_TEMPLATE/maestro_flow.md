<!-- For a Maestro flow written by a mobile developer (see maestro_mobile/README.md,
"Developer-written flows"). Open it as a draft until the feature is in a release. -->

**Jira ticket:**
**commcare-android PR:**
**Build the video was recorded on:** <!-- e.g. cccStagingQaAutomation from branch X -->
**Local passing run:** <!-- link or log -->

### Checklist
- [ ] Shared subflows (`shared_*.yaml`) are reused for setup and sign-in.
- [ ] No hardcoded data: phone numbers, backup codes and app codes come from `test_data/mobile_workers.yaml` or secrets.
- [ ] Selectors are stable (ids or fixed texts, no screen positions).
- [ ] Assertions are meaningful, and no label replaces one.
- [ ] Labels are short imperative captions; `shared_*` / `seed_*` subflows have none.
- [ ] The flow's header comment references the Jira ticket.
- [ ] A flow that creates or changes shared data restores it.
- [ ] Green on BrowserStack as well as locally, on the qaAutomation build of the release tag (QA confirms before merge).
