# Dedicated reports library implementation plan

**Goal:** Give saved reports a dedicated route while preserving agent conversations and report actions.

**Architecture:** `Reports.tsx` loads the existing reports and thread APIs, filters the returned records locally, and reuses `AgentWorkspace`'s existing report drawer for markdown, evidence, attachments, copying and deletion. The `report` query parameter selects a saved report; source-chat links navigate to `/agents?thread=<id>`, which existing workspace bootstrap resolves against available threads once.

**Stack and constraints:** React, TypeScript, React Router, existing API and CSS tokens. No backend, auth, calculation, data, or API contract changes. Preserve the embedded agent report library and all existing report actions. No new generic download is invented.

- [x] Add browser coverage that fails for separate report route, filtering, details and chat link.
- [x] Implement the route and shared drawer/deep-link reuse; handle loading, failure, missing reports and deleted chats.
- [x] Style the library in `Reports.css` with responsive and keyboard-accessible controls.
- [x] Run focused browser tests and frontend build, and inspect desktop/mobile states.

**Verification so far:** Vite production build passed; desktop/mobile list, empty and detail fixture layouts were visually checked. Focused browser interaction scenarios passed across the initial run and targeted reruns; Windows clipboard line endings were normalized in the test assertion.
