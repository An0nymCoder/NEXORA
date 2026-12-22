import { expect, test } from "@playwright/test";

test.describe("NEXORA Phase 7 E2E — Virtual Headquarters", () => {
  test("redirige vers /login si non authentifié sur /virtual-hq", async ({ page }) => {
    await page.goto("/virtual-hq");
    await expect(page).toHaveURL(/\/login/);
  });

  test("parcours Siège Virtuel : navigation étages, espaces, fiche agent et verrouillage Phase 6/7", async ({
    page,
  }) => {
    await page.goto("/login");
    await page.getByLabel(/Email/i).fill("ceo@nexora.dev");
    await page.getByLabel(/Mot de passe/i).fill("Valid-CEO-Pass-2026!");
    await page.getByRole("button", { name: /Accéder à NEXORA/i }).click();
    await expect(page).toHaveURL(/\/dashboard/);

    await page
      .getByRole("navigation", { name: "Navigation principale" })
      .getByRole("link", { name: "Siège Virtuel", exact: true })
      .click();
    await expect(page).toHaveURL(/\/virtual-hq/, { timeout: 15000 });

    await expect(
      page.getByText(/Siège Virtuel NEXORA — Visualisation & Commandement/i),
    ).toBeVisible();
    await expect(page.getByText(/Exécution réelle verrouillée/i)).toBeVisible();

    // Bascule Plan 2D et navigation entre espaces
    await page.getByRole("button", { name: /Plan 2D/i }).click();
    await expect(page.getByTestId("virtual-hq-2d-floorplan")).toBeVisible();

    await page.getByRole("button", { name: "CEO Office" }).first().click();
    await expect(page.getByTestId("virtual-hq-ceo-office")).toBeVisible();

    await page.getByRole("button", { name: "R&D Laboratory" }).first().click();
    await expect(page.getByTestId("virtual-hq-rd-lab")).toBeVisible();

    await page.getByRole("button", { name: "Développement" }).first().click();
    await expect(page.getByTestId("virtual-hq-department-view")).toBeVisible();

    // Cliquer sur l'avatar de Moussa ouvre la fiche détaillée
    await page.getByRole("button", { name: "Moussa", exact: true }).first().click();
    await expect(page.getByTestId("virtual-hq-agent-profile")).toBeVisible();
    await expect(page.getByText(/Audit sécurité automatisé/i)).toBeVisible();

    // Capture d'écran actualisée du Siège Virtuel
    await page.screenshot({
      path: "test-results/phase7-virtual-hq-desktop.png",
      fullPage: false,
    });
  });
});
