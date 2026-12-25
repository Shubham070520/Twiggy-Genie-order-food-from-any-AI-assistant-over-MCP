import { expect, type Page } from '@playwright/test';

export async function signUp(page: Page) {
  const email = `shopper-${Date.now()}-${Math.floor(Math.random() * 1e6)}@twiggy.test`;
  await page.goto('/');
  await page.getByRole('tab', { name: 'Sign up' }).click();
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill('e2e-password-123');
  await page.getByRole('button', { name: 'Create account' }).click();

  await expect(page.getByRole('heading', { name: 'Before your first order' })).toBeVisible();
  await page.getByLabel('City').selectOption('Bengaluru');
  await page.getByRole('radio', { name: /^Vegetarian/ }).check();
  await page.getByLabel('Peanut').check();
  await page.getByRole('button', { name: 'Save and start ordering' }).click();
  await expect(page.getByRole('heading', { name: 'What would you like to eat?' })).toBeVisible();
}

export async function say(page: Page, text: string) {
  await page.getByLabel('Message Genie').fill(text);
  await page.getByRole('button', { name: 'Send' }).click();
}
