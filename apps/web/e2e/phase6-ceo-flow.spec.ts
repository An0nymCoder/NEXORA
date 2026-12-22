import { expect, test } from "@playwright/test";

test.describe("NEXORA E2E — Parcours CEO, Supervision, Exécution, FinOps, Gouvernance & Permissions", () => {
  test("redirige un utilisateur non authentifié vers /login et refuse un mauvais mot de passe", async ({
    page,
  }) => {
    await page.goto("/supervision");
    await expect(page).toHaveURL(/\/login/);

    await page.getByLabel(/Email/i).fill("ceo@nexora.dev");
    await page.getByLabel(/Mot de passe/i).fill("wrong-password");
    await page.getByRole("button", { name: /Accéder à NEXORA|Se connecter|Connexion/i }).click();
    await expect(page.getByText(/Identifiants invalides/i)).toBeVisible();
  });

  test("parcours CEO complet : login, dashboard, supervision, Awa, gouvernance, collaboration, workflows, exécution et FinOps", async ({
    page,
  }) => {
    await page.goto("/login");
    await page.getByLabel(/Email/i).fill("ceo@nexora.dev");
    await page.getByLabel(/Mot de passe/i).fill("Valid-CEO-Pass-2026!");
    await page.getByRole("button", { name: /Accéder à NEXORA|Se connecter|Connexion/i }).click();

    await expect(page).toHaveURL(/\/virtual-hq/);
    await page.goto("/dashboard");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();

    const nav = page.getByRole("navigation", { name: "Navigation principale" });

    // Navigation vers Supervision
    await nav.getByRole("link", { name: "Supervision", exact: true }).click();
    await expect(page).toHaveURL(/\/supervision/);
    await expect(page.getByText(/Supervision opérationnelle/i)).toBeVisible();

    // Navigation vers Awa
    await nav.getByRole("link", { name: "Awa Hub", exact: true }).click();
    await expect(page).toHaveURL(/\/awa/);
    await expect(page.getByText(/Plan Phase 6 E2E/i)).toBeVisible();

    // Navigation vers Gouvernance
    await nav.getByRole("link", { name: "Gouvernance", exact: true }).click();
    await expect(page).toHaveURL(/\/governance/);
    await expect(page.getByText(/Demandes de gouvernance/i)).toBeVisible();

    // Navigation vers Collaboration, Workflows, Exécution & Budget FinOps
    await nav.getByRole("link", { name: "Collaboration", exact: true }).click();
    await expect(page).toHaveURL(/\/collaboration/);
    await nav.getByRole("link", { name: "Workflows", exact: true }).click();
    await expect(page).toHaveURL(/\/workflows/);
    await nav.getByRole("link", { name: /Exécution & Livrables/i }).click();
    await expect(page).toHaveURL(/\/execution/, { timeout: 15000 });
    await expect(page.getByRole("heading", { level: 1, name: /Exécution & Livrables/i })).toBeVisible();
    await nav.getByRole("link", { name: /Budget & FinOps/i }).click();
    await expect(page).toHaveURL(/\/finops/, { timeout: 15000 });
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  });

  test("un utilisateur viewer (non-CEO) ne peut pas approuver une demande de gouvernance (403)", async ({
    page,
  }) => {
    await page.goto("/login");
    await page.getByLabel(/Email/i).fill("viewer@nexora.dev");
    await page.getByLabel(/Mot de passe/i).fill("Valid-Viewer-Pass-2026!");
    await page.getByRole("button", { name: /Accéder à NEXORA|Se connecter|Connexion/i }).click();
    await expect(page).toHaveURL(/\/virtual-hq/);

    await page.goto("/governance");
    await expect(page.getByText(/Demandes de gouvernance/i)).toBeVisible();
    await page.getByRole("button", { name: /Validation de collaboration/i }).first().click();
    const approveBtn = page.getByRole("button", { name: /Approuver \(CEO\)/i }).first();
    await expect(approveBtn).toBeVisible();
    await approveBtn.click();
    await expect(
      page.getByRole("main").getByRole("alert"),
    ).toContainText(/Permission required|403|refus/i);
  });
});
