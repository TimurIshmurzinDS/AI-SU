import assert from "node:assert/strict";
import test from "node:test";
import { resolveInitialTheme } from "./initialTheme.ts";

test("the first visit uses the light theme", () => {
  assert.equal(resolveInitialTheme(null, null), "light");
});

test("a saved light preference is preserved", () => {
  assert.equal(resolveInitialTheme(null, "light"), "light");
});

test("a saved dark preference is preserved", () => {
  assert.equal(resolveInitialTheme(null, "dark"), "dark");
});

test("the already applied document theme wins during module reload", () => {
  assert.equal(resolveInitialTheme("dark", "light"), "dark");
});
