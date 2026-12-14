import assert from "node:assert/strict";
import { chromium } from "playwright";

const origin = "http://localhost:8787";
const session = process.env.SPIKE_SESSION;
assert(session, "SPIKE_SESSION must contain a local signed fixture session");

const browser = await chromium.launch();
try {
  for (const viewport of [{ width: 390, height: 844 }, { width: 1440, height: 900 }]) {
    const context = await browser.newContext({ viewport });
    await context.addCookies([
      { name: "session", value: session, url: origin },
      { name: "activeTeamId", value: "1", url: origin },
    ]);
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("console", message => {
      if (message.type() === "error") errors.push(message.text());
    });
    page.on("requestfailed", request => errors.push(request.url()));
    page.on("response", response => {
      if (response.status() >= 400) errors.push(response.url());
    });

    const response = await page.goto(origin + "/_spike/team");
    assert.equal(response.status(), 200);
    assert.equal(await page.locator("h1").innerText(), "Spike Team One");
    assert.equal(await page.locator("#spike-resource").innerText(), "Found");

    const announcements = page.waitForResponse(response =>
      new URL(response.url()).pathname === "/announcements/team"
    );
    await page.goto(origin + "/dashboard/");
    assert.equal((await announcements).status(), 200);
    await page.locator("#announcements-page h3").first().waitFor();
    assert.equal(await page.locator("#announcements-page h3").first().innerText(), "Spike Coach");
    await page.goto(origin + "/resources/list");
    const name = `Browser fixture ${viewport.width}.pdf`;
    await page.locator("#file").setInputFiles({
      name, mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.7\nBrowser fixture"),
    });
    await page.getByRole("button", { name: "Upload Resource" }).click();
    const row = page.locator("#resources-content > div").filter({ hasText: name });
    await row.waitFor();
    const id = await row.locator("[data-action=view]").getAttribute("data-resource-id");
    const file = await context.request.get(origin + "/resources/view/" + id);
    assert.equal(await file.text(), "%PDF-1.7\nBrowser fixture");
    page.once("dialog", dialog => dialog.accept());
    await row.locator("[data-action=delete]").click();
    await row.waitFor({ state: "detached" });
    assert.deepEqual(errors, []);
    console.log(`Authenticated SSR passed at ${viewport.width}x${viewport.height}`);
    await context.close();
  }
} finally {
  await browser.close();
}
