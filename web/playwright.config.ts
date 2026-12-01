import { defineConfig, devices } from "@playwright/test";

const PORT = 8123;

export default defineConfig({
  testDir: "e2e",
  timeout: 30_000,
  retries: 0,
  reporter: [["list"]],
  use: { baseURL: `http://127.0.0.1:${PORT}`, trace: "retain-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    // The real API serves the built UI, so the test exercises the deployed shape end to end.
    command: `uv run --frozen uvicorn api.main:app --port ${PORT}`,
    cwd: "..",
    url: `http://127.0.0.1:${PORT}/api/health`,
    reuseExistingServer: false,
    // No LLM key in tests: Ask Recount must answer 503 "not configured", never a made-up answer.
    env: { ANTHROPIC_API_KEY: "" },
    timeout: 60_000,
  },
});
