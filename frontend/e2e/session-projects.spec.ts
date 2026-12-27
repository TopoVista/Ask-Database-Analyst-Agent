import { test, expect } from "@playwright/test";

test.use({ browserName: "chromium", launchOptions: process.env.CHROME_BIN ? { executablePath: process.env.CHROME_BIN } : {} });

test("private project creation, bounded older transcript and pinned resume", async ({ page }) => {
  const owner = "synthetic-db-user";
  const now = "2026-12-27T10:00:00Z";
  const connection = { id: "db-one", user_id: owner, name: "Synthetic sales DB", is_active: true };
  const project = { id: "p-one", connection_id: connection.id, name: "Sales project", created_at: now };
  const session = { id: "s-one", user_id: owner, connection_id: connection.id, project_id: project.id, title: "Revenue thread", created_at: now, updated_at: now, query_count: 2 };
  const row = (id: string, question: string, answer: string) => ({
    id, session_id: session.id, user_id: owner, user_question: question, final_insight: answer, created_at: now,
  });
  const projects = [project];
  const calls: string[] = [];
  let created = false;
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url());
    calls.push(path.pathname + path.search);
    if (path.pathname.endsWith("/connections")) return route.fulfill({ json: [connection, { ...connection, id: "db-two", name: "Other synthetic DB" }] });
    if (path.pathname.endsWith("/sessions/projects")) {
      if (route.request().method() === "POST") {
        const body = route.request().postDataJSON();
        const next = { ...body, created_at: now };
        projects.push(next); created = true;
        return route.fulfill({ json: next });
      }
      return route.fulfill({ json: projects });
    }
    if (path.pathname.endsWith("/sessions")) return route.fulfill({ json: path.searchParams.get("project_id") && path.searchParams.get("project_id") !== project.id ? [] : [session] });
    if (path.pathname.endsWith("/resume")) {
      const older = path.searchParams.get("before");
      return route.fulfill({ json: {
        session, history: older ? [row("older", "Earlier question", "Earlier answer")] : [row("latest", "Latest question", "Latest answer")],
        has_more: !older, next_before: older ? null : "latest", can_continue: true,
      } });
    }
    return route.fulfill({ json: [] });
  });
  await page.goto("/history");
  await expect(page.getByRole("heading", { name: "Projects & history", level: 1 })).toBeVisible();
  await page.getByRole("button", { name: /Sales project/ }).click();
  await expect(page.getByText("Latest answer", { exact: true })).toBeVisible();
  await expect(page.getByText("Earlier answer", { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Load older messages" }).click();
  await expect(page.getByText("Earlier answer", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Continue chat" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.getByText("Latest answer", { exact: true })).toBeVisible();
  await expect(page.getByText("Earlier answer", { exact: true })).toBeVisible();
  await expect(page.getByLabel("Pinned database")).toHaveText("Synthetic sales DB");
  await expect(page.getByRole("combobox", { name: "Active database connection" })).toHaveCount(0);
  // Use the sidebar link rather than page.goto: hard reload intentionally
  // restores no sensitive in-memory transcript.
  await page.getByRole("link", { name: "Projects & history" }).click();
  await page.getByRole("button", { name: "New project" }).click();
  await page.getByLabel("Project name").fill("Other analysis");
  await page.getByLabel("Database", { exact: true }).selectOption("db-two");
  await page.getByRole("button", { name: "Save project" }).click();
  await expect(page.getByRole("button", { name: /Other analysis/ })).toBeVisible();
  expect(created).toBe(true);
  expect(calls.some((call) => call.includes("/resume?limit=50&before=latest"))).toBe(true);
});
