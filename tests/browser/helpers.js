import { expect } from '@playwright/test';

export async function loginAsPlayer(page) {
  await page.goto('/auth/login/access');
  await page.getByPlaceholder('Password').fill('player-access');
  await page.getByRole('button', { name: 'Access' }).click();
  await expect(page).toHaveURL(/\/dashboard/);
}

export async function loginAsCoach(page) {
  await page.goto('/auth/login/user');
  await page.getByPlaceholder('Username').fill('browser-coach');
  await page.getByPlaceholder('Password').fill('coach-pass');
  await page.getByRole('button', { name: 'Login', exact: true }).click();
  await expect(page).toHaveURL(/\/dashboard/);
}
