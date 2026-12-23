import type { Browser, Page } from "@playwright/test";
import { STORAGE_STATE } from "../../support/auth";
import { gotoFirstRom } from "../../support/navigation";
import { expect, test } from "../../support/test";

/** A browser that never signed in, as a friend with the link has. */
async function openAsVisitor(browser: Browser): Promise<Page> {
  const context = await browser.newContext({
    storageState: { cookies: [], origins: [] },
  });
  return context.newPage();
}

test.describe("Public share links", { tag: "@page:rom" }, () => {
  test.use({ storageState: STORAGE_STATE.viewer });

  test("download the game without signing in, until they are revoked", async ({
    page,
    browser,
  }) => {
    await gotoFirstRom(page);
    await page.getByRole("button", { name: "Share public link" }).click();

    const dialog = page.getByRole("dialog");
    const link = dialog.getByText(/^https?:\/\/.+\/api\/share\/[\w-]{43}$/);
    await expect(link).toBeVisible();
    const url = await link.innerText();

    const visitor = await openAsVisitor(browser);
    const download = visitor.waitForEvent("download");
    // Chromium reports a navigation that turns into a download as an error.
    await visitor.goto(url).catch(() => null);
    expect(await (await download).failure()).toBeNull();

    await dialog.getByRole("button", { name: /^Revoke link/ }).click();
    await page
      .getByRole("button", { name: "Revoke link", exact: true })
      .last()
      .click();
    await expect(link).toBeHidden();

    const response = await visitor.goto(url);
    expect(response?.status()).toBe(404);
  });

  test("are listed from the game's menu", async ({ page }) => {
    await gotoFirstRom(page);
    await page.getByRole("button", { name: "More actions" }).first().click();
    await page.getByRole("menuitem", { name: "Manage share links" }).click();

    await expect(
      page.getByRole("dialog").getByRole("button", { name: "Create link" }),
    ).toBeVisible();
  });
});
