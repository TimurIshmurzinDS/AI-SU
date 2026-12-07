import assert from "node:assert/strict";
import test from "node:test";
import {
  getAgentPromptExamples,
  getAgentPromptExamplesLabel,
} from "./promptExamples.ts";

test("offers complete decision-analysis prompts in every interface language", () => {
  for (const language of ["ru", "kk", "en"]) {
    const prompts = getAgentPromptExamples(language);
    assert.equal(prompts.length, 7);
    assert.ok(prompts.every((item) => item.title.trim() && item.prompt.length > 80));
    assert.ok(prompts.some((item) => item.id === "weather_ml_forecast"));
    assert.ok(prompts.some((item) => item.id === "hydropower_potential"));
    assert.ok(prompts.some((item) => item.id === "balkhash_surface"));
    assert.ok(prompts.some((item) => item.id === "ili_delta"));
    assert.ok(prompts.some((item) => item.id === "monthly_surface_table"));
    assert.ok(prompts.some((item) => item.id === "water_balance"));
    assert.ok(getAgentPromptExamplesLabel(language).length > 10);
  }
});

test("falls back to Russian examples for an unsupported locale", () => {
  assert.deepEqual(getAgentPromptExamples("de"), getAgentPromptExamples("ru"));
  assert.equal(getAgentPromptExamplesLabel("de"), getAgentPromptExamplesLabel("ru"));
});
