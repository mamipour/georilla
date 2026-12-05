import { defineConfig, devices } from "@playwright/test";

// The end-to-end test runs the real API, worker and web app in fixture mode:
// a scripted model and search, on a database that is rebuilt for every run.
// Ports differ from the development servers so both can run side by side.
const API = "http://127.0.0.1:8021";
const WEB = "http://127.0.0.1:5181";
const python = process.env.E2E_PYTHON ?? "uv run python";
const database =
  process.env.E2E_DATABASE_URL ?? "postgresql+psycopg://postgres:postgres@localhost:5432/georilla_e2e_test";

export const E2E_USER = "e2e";
export const E2E_PASSWORD = "e2e test password";

export default defineConfig({
  testDir: "e2e",
  timeout: 120_000,
  fullyParallel: false,
  workers: 1,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: { baseURL: WEB, trace: "retain-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      // Rebuild the database, start a worker beside the API, then serve.
      command:
        `${python} -m backend.app.devtools.reset_demo --user ${E2E_USER} --password "${E2E_PASSWORD}" && ` +
        `(${python} -m backend.app.jobs.worker &) && exec ${python} -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8021`,
      cwd: "..",
      url: `${API}/api/v1/health/ready`,
      timeout: 180_000,
      reuseExistingServer: false,
      env: {
        DATABASE_URL: database,
        FIXTURE_MODE: "true",
        ENVIRONMENT: "test",
        SECRET_KEY: "e2e-secret",
        SESSION_COOKIE_SECURE: "false",
        OPENAI_API_KEY: "",
        SEARCH_API_KEY: "",
        ALLOWED_ORIGIN: WEB,
      },
    },
    {
      command: "npx vite --port 5181 --strictPort",
      url: WEB,
      timeout: 60_000,
      reuseExistingServer: false,
      env: { VITE_API_PROXY: API },
    },
  ],
});
