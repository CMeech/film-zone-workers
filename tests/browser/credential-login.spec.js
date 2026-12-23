import { expect, test } from '@playwright/test';
import { loginAsAdmin, loginAsPlayer } from './helpers.js';

for (const [role, login] of [['admin', loginAsAdmin], ['player', loginAsPlayer]]) {
  test(`${role} login loads team announcements`, async ({ page }) => {
    const pageErrors = [];
    page.on('pageerror', error => pageErrors.push(error.message));
    const announcements = page.waitForResponse(
      response => new URL(response.url()).pathname === '/announcements/team',
    );

    await login(page);
    const response = await announcements;
    expect(response.ok()).toBe(true);
    expect(await response.text()).toContain('id="announcements-page"');
    expect(await page.context().cookies()).toEqual(expect.arrayContaining([
      expect.objectContaining({ name: 'activeTeamId', value: '102' }),
    ]));
    expect(pageErrors).toEqual([]);
  });
}
