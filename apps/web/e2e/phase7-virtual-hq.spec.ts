import { expect, test } from "@playwright/test";

test.describe("NEXORA Bureau des agents E2E", () => {
  test.use({ contextOptions: { reducedMotion: "reduce" } });

  test("redirige vers /login si non authentifié sur /virtual-hq", async ({ page }) => {
    await page.goto("/virtual-hq");
    await expect(page).toHaveURL(/\/login/);
  });

  test("atterrit directement sur le bureau isométrique sans sidebar et permet d'écrire à un agent", async ({
    page,
  }) => {
    test.setTimeout(60_000);
    await page.goto("/login");
    await page.getByLabel(/Email/i).fill("ceo@nexora.dev");
    await page.getByLabel(/Mot de passe/i).fill("Valid-CEO-Pass-2026!");
    await page.getByRole("button", { name: /Accéder à NEXORA/i }).click();

    await expect(page).toHaveURL(/\/virtual-hq/, { timeout: 30_000 });
    await expect(page.getByRole("img", { name: "Bureau isométrique de NEXORA" })).toBeVisible();
    await expect(page.getByRole("navigation", { name: "Navigation principale" })).toHaveCount(0);

    // Bascule Phase 1 / Phase 2
    await page.getByRole("button", { name: "Phase 1 · 5 agents" }).click();
    await expect(page.getByRole("button", { name: "Écrire à Software Analyst" })).toHaveCount(0);
    await page.getByRole("button", { name: "Phase 2 · 23 agents" }).click();
    await expect(page.getByRole("button", { name: "Écrire à Software Analyst" })).toBeVisible();

    // Attendre la fin du chargement réel avant la capture
    await expect(page.getByText(/Chargement…/i)).toHaveCount(0, { timeout: 15_000 });

    // Capture plein écran du bureau isométrique
    await page.screenshot({
      path: "test-results/bureau-isometrique-desktop.png",
      fullPage: true,
    });

    // Cliquer sur Moussa ouvre le panneau de discussion et enregistre le message
    await page.getByRole("button", { name: "Écrire à Moussa" }).click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.getByPlaceholder(/Écris à Moussa/i).fill("Bonjour Moussa, point technique ?");
    await page.getByRole("button", { name: "Envoyer", exact: true }).click();
    await expect(page.getByText("Bonjour Moussa, point technique ?")).toBeVisible();
    await expect(page.getByText(/Bien reçu, CEO/i)).toBeVisible();

    await page.screenshot({
      path: "test-results/bureau-chat-moussa.png",
      fullPage: false,
    });
  });
});
