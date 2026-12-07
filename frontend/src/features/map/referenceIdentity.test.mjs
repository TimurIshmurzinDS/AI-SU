import assert from "node:assert/strict";
import test from "node:test";
import { resolvedReferenceEntityId } from "./referenceIdentity.ts";

test("only one explicitly resolved canonical identity can open a dossier", () => {
  assert.equal(resolvedReferenceEntityId({ identity_status: "RESOLVED", canonical_entity_ids: ["ent_lake"] }), "ent_lake");
  assert.equal(resolvedReferenceEntityId({ identity_status: "UNRESOLVED", canonical_entity_ids: ["ent_lake"] }), null);
  assert.equal(resolvedReferenceEntityId({ identity_status: "RESOLVED", canonical_entity_ids: ["ent_lake", "ent_other"] }), null);
  assert.equal(resolvedReferenceEntityId({ identity_status: "RESOLVED", canonical_entity_ids: [] }), null);
  assert.equal(resolvedReferenceEntityId({ identity_status: "RESOLVED", canonical_entity_ids: ["../other"] }), null);
});
