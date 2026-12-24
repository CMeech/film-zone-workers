import { randomUUID } from 'node:crypto';
import { expect, test } from '@playwright/test';
import { loginAsCoach, loginAsPlayer } from './helpers.js';

const GAME_ID = 501;
const GAME_PAGE = `/games/view/${GAME_ID}`;
const GAME_DATA = `/games/${GAME_ID}`;
const GAME_SAVE = `/games/update/game_data/${GAME_ID}`;
const GAME_DETAILS = `/games/update/${GAME_ID}`;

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

function waitForRoute(page, method, path) {
  return page.waitForResponse(response =>
    new URL(response.url()).pathname === path && response.request().method() === method,
  );
}

for (const [role, login, expected, excluded] of [
  ['coach', loginAsCoach, 'Tournament reminder', 'Junior Varsity notices'],
  ['player', loginAsPlayer, 'Junior Varsity notices', 'Tournament reminder'],
]) {
  test(`${role} signs in and sees only active-team announcements`, async ({ page }) => {
    const errors = monitorLocalErrors(page);
    const announcements = waitForRoute(page, 'GET', '/announcements/team');
    await login(page);
    await expect(page.getByText('Welcome to the Dashboard!')).toBeVisible();
    const response = await announcements;
    expect(response.ok()).toBe(true);
    const body = await response.text();
    expect(body).toContain(expected);
    expect(body).not.toContain(excluded);
    await expect(page.locator('#announcements-page')).toContainText(expected);

    if (role === 'player') {
      await page.goto('/team/select/101');
      await page.goto(GAME_PAGE);
      await expect(page.getByRole('heading', { name: 'Statistics', exact: true })).toBeVisible();
      await expect(page.getByRole('button', { name: 'Edit Rotations' })).toHaveCount(0);
      await expect(page.getByRole('button', { name: 'Save Changes' })).toHaveCount(0);
    }
    expect(errors).toEqual([]);
  });
}

async function openRotationEditor(page) {
  await page.getByRole('button', { name: 'Edit Rotations', exact: true }).click();
  return page.locator('[x-show="mode === \'setRotation\'"] input').first();
}

function importedSetScore(page) {
  const heading = page.getByRole('heading', { name: 'Statistics', exact: true });
  return page.locator('section').filter({ has: heading })
    .getByText('Set 1 Score — Team 25 : Opponent 19', { exact: true });
}

async function expectEditedGame(page, rotationEditing) {
  await expect(importedSetScore(page)).toBeVisible();
  if (rotationEditing) {
    await expect(await openRotationEditor(page)).toHaveValue('17');
  } else {
    await expect(page.getByLabel('Final Score')).toHaveValue('3-2');
  }
}

test('coach loads and edits an imported game through autosave', async ({ page, browser, baseURL }, testInfo) => {
  const errors = monitorLocalErrors(page);
  // Rotation controls are desktop-only. The mobile details form also triggers
  // the game's debounced stats save, which must preserve the imported sets.
  const rotationEditing = testInfo.project.name === 'desktop';
  await loginAsCoach(page);
  await page.goto(GAME_PAGE);
  const original = await page.request.get(GAME_DATA);
  expect(original.ok()).toBe(true);
  const { game_data: gameData, final_score: finalScore, video_url: videoUrl } = await original.json();
  const csrf = await page.locator('meta[name="csrf-token"]').getAttribute('content');
  await expect(importedSetScore(page)).toBeVisible();

  const saved = waitForRoute(page, 'POST', GAME_SAVE);
  try {
    if (rotationEditing) {
      const position = await openRotationEditor(page);
      await expect(position).toHaveValue('1');
      await position.fill('17');
      await page.getByRole('button', { name: 'Update Rotations', exact: true }).click();
    } else {
      await expect(page.getByLabel('Final Score')).toHaveValue(finalScore);
      await page.getByLabel('Final Score').fill('3-2');
      await page.getByRole('button', { name: 'Save Changes' }).click();
    }
    const autosave = await saved;
    expect(autosave.ok()).toBe(true);
    if (!rotationEditing) {
      expect(autosave.request().postDataJSON().game_data).toEqual(gameData);
    }
    await page.reload();
    await expectEditedGame(page, rotationEditing);

    // A fresh context has no localStorage copy of the game.
    const fresh = await browser.newContext({ baseURL, viewport: page.viewportSize() });
    try {
      const newPage = await fresh.newPage();
      await loginAsCoach(newPage);
      await newPage.goto(GAME_PAGE);
      await expectEditedGame(newPage, rotationEditing);
    } finally {
      await fresh.close();
    }
    expect(errors).toEqual([]);
  } finally {
    const restored = await page.request.post(rotationEditing ? GAME_SAVE : GAME_DETAILS, {
      headers: { 'X-CSRFToken': csrf },
      data: rotationEditing ? { game_data: gameData } : { final_score: finalScore, video_url: videoUrl },
    });
    expect(restored.ok()).toBe(true);
  }
});

test('coach can upload, retrieve, and delete a private resource', async ({ page }) => {
  const errors = monitorLocalErrors(page);
  await loginAsCoach(page);
  await page.goto('/resources/list');

  const filename = `practice-${randomUUID()}.pdf`;
  const content = '%PDF-1.4\nFilmZone private resource fixture\n';
  await page.locator('#file').setInputFiles({
    name: filename,
    mimeType: 'application/pdf',
    buffer: Buffer.from(content),
  });
  const uploaded = waitForRoute(page, 'POST', '/resources/create');
  await page.getByRole('button', { name: 'Upload Resource' }).click();
  expect((await uploaded).ok()).toBe(true);

  const row = page.locator('#resources-content > div').filter({ hasText: filename });
  const resourceId = await row.getByRole('button', { name: 'View PDF' }).getAttribute('data-resource-id');
  const path = `/resources/view/${resourceId}`;
  const resource = await page.request.get(path);
  expect(resource.ok()).toBe(true);
  expect(await resource.text()).toBe(content);

  const deleted = waitForRoute(page, 'DELETE', `/resources/delete/${resourceId}`);
  page.once('dialog', dialog => dialog.accept());
  await row.getByRole('button', { name: 'Delete' }).click();
  expect((await deleted).ok()).toBe(true);
  await expect(row).toHaveCount(0);
  expect((await page.request.get(path)).status()).toBe(404);
  expect(errors).toEqual([]);
});
