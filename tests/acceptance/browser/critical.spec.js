import { expect, test } from '@playwright/test';
import { loginAsPlayer } from '../../browser/helpers.js';

async function loginAsCoach(page) {
  await page.goto('/auth/login/user');
  await page.getByPlaceholder('Username').fill('browser-coach');
  await page.getByPlaceholder('Password').fill('coach-pass');
  await page.getByRole('button', { name: 'Login', exact: true }).click();
  await expect(page).toHaveURL(/\/dashboard/);
}

function dashboardAnnouncements(page) {
  return page.waitForResponse(response => new URL(response.url()).pathname === '/announcements/team');
}

function monitorLocalErrors(page) {
  const errors = [];
  const origin = new URL(test.info().project.use.baseURL).origin;
  page.on('pageerror', error => errors.push(error.message));
  page.on('console', message => {
    if (message.type() === 'error') errors.push(message.text());
  });
  page.on('requestfailed', request => {
    if (new URL(request.url()).origin === origin && request.failure().errorText !== 'net::ERR_ABORTED') {
      errors.push(request.url());
    }
  });
  page.on('response', response => {
    if (new URL(response.url()).origin === origin && response.status() >= 400) {
      errors.push(`${response.status()} ${response.url()}`);
    }
  });
  return errors;
}

for (const [role, login, expected, excluded] of [
  ['coach', loginAsCoach, 'Tournament reminder', 'Junior Varsity notices'],
  ['player', loginAsPlayer, 'Junior Varsity notices', 'Tournament reminder'],
]) {
  test(`${role} dashboard only loads active-team announcements`, async ({ page }) => {
    const errors = monitorLocalErrors(page);
    const announcements = dashboardAnnouncements(page);
    await login(page);
    await expect(page.getByText('Welcome to the Dashboard!')).toBeVisible();
    const response = await announcements;
    expect(response.ok()).toBe(true);
    const body = await response.text();
    expect(body).toContain(expected);
    expect(body).not.toContain(excluded);
    await expect(page.locator('#announcements-page')).toContainText(expected);
    expect(errors).toEqual([]);
  });
}

const GAME_URL = '/games/view/501';
const ROTATION = ['3', '7', '12', '6', '8', '11', '1', '2', '4', '5', '9', '10'];
const RESOURCE = 'acceptance-restart.pdf';
const RESOURCE_CONTENT = '%PDF-1.4\nFilmZone restart acceptance fixture\n';

async function rotationInputs(page) {
  await page.getByRole('button', { name: 'Edit Rotations', exact: true }).click();
  return page.locator('[x-show="mode === \'setRotation\'"] input');
}

async function expectSavedRotation(page) {
  const inputs = await rotationInputs(page);
  for (const [index, number] of ROTATION.entries()) {
    await expect(inputs.nth(index)).toHaveValue(number);
  }
}

test('coach autosaves a seeded game and uploads a resource @restart-prepare', async ({ page, browser }) => {
  const errors = monitorLocalErrors(page);
  await loginAsCoach(page);
  await page.goto(GAME_URL);
  const inputs = await rotationInputs(page);
  for (const [index, number] of ROTATION.entries()) {
    await inputs.nth(index).fill(number);
  }
  const saved = page.waitForResponse(response =>
    response.url().endsWith('/games/update/game_data/501') && response.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Update Rotations', exact: true }).click();
  expect((await saved).ok()).toBe(true);
  await page.reload();
  await expectSavedRotation(page);

  // A fresh browser context confirms the reload did not just restore localStorage.
  const fresh = await browser.newContext({ baseURL: test.info().project.use.baseURL });
  try {
    const newPage = await fresh.newPage();
    await loginAsCoach(newPage);
    await newPage.goto(GAME_URL);
    await expectSavedRotation(newPage);
  } finally {
    await fresh.close();
  }

  await page.goto('/resources/list');
  await page.locator('#file').setInputFiles({
    name: RESOURCE,
    mimeType: 'application/pdf',
    buffer: Buffer.from(RESOURCE_CONTENT),
  });
  const uploaded = page.waitForResponse(response =>
    response.url().endsWith('/resources/create') && response.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Upload Resource' }).click();
  expect((await uploaded).ok()).toBe(true);
  await expect(page.locator('#resources-content')).toContainText(RESOURCE);
  expect(errors).toEqual([]);
});

test('fresh coach session sees both persisted records @restart-verify', async ({ page }) => {
  const errors = monitorLocalErrors(page);
  await loginAsCoach(page);
  await page.goto(GAME_URL);
  await expectSavedRotation(page);
  await page.goto('/resources/list');
  const row = page.locator('#resources-content > div').filter({ hasText: RESOURCE });
  const resourceId = await row.locator('[data-action=view]').getAttribute('data-resource-id');
  expect(resourceId).toMatch(/^\d+$/);
  const response = await page.request.get(`/resources/view/${resourceId}`);
  expect(response.ok()).toBe(true);
  expect(await response.text()).toBe(RESOURCE_CONTENT);
  expect(errors).toEqual([]);
});
