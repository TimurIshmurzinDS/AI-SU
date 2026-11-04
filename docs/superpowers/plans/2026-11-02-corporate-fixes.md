# Approved corporate fixes implementation plan

**Goal:** Correct audited usability and functional gaps while preserving real scientific data, access controls and backend contracts.

**Ownership:** Profile account states, localization and accessibility: Profile.tsx/Profile.css/profile locale keys. Site-wide visual and navigation changes, analytics link and research-context work remain with their assigned owners. Browser regression fixtures are maintained by verification.

- [x] Decouple profile and credential requests and feedback; preserve unsaved edits when changing language.
- [x] Improve profile identity hierarchy, localized API-key labels and 44px controls without changing API or secret handling.
- [ ] Complete approved analytics and research-context changes in their owned modules.
- [ ] Run focused regression tests, build and desktop/mobile QA, reporting any remaining limitations.

**Verification:** Profile draft and partial-loading browser fixtures passed; recent navigation privacy/unit tests passed; full integration checks are reported separately.
