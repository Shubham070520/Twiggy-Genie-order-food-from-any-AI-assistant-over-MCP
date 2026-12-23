import { expect, test, type Page } from '@playwright/test';

async function signUp(page: Page) {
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

async function say(page: Page, text: string) {
  await page.getByLabel('Message Genie').fill(text);
  await page.getByRole('button', { name: 'Send' }).click();
}

test('sign up, order through chat, confirm and see it delivered', async ({ page }) => {
  await signUp(page);
  await say(page, 'masala dosa');

  const preview = page.getByRole('region', { name: 'Order preview' });
  await expect(preview).toBeVisible();
  await expect(preview).toContainText('Masala Dosa');
  await expect(preview).toContainText(/Contains |None of the allergens we track/);
  await expect(page.getByText('Shall I place it?')).toBeVisible();

  // The tool trace opens to show each step.
  await page.getByText('Used 3 tools').click();
  await expect(page.getByText(/Searched for 'masala dosa'/)).toBeVisible();

  // A reload mid-order loses nothing: the preview can still be confirmed.
  await page.reload();
  await expect(preview).toBeVisible();
  await preview.getByRole('button', { name: 'Confirm order' }).click();

  await expect(page.getByText('Your order is placed.')).toBeVisible();
  await expect(page.getByText('Order update: Delivered.')).toBeVisible({ timeout: 60_000 });

  await page.getByRole('link', { name: 'Orders' }).click();
  await expect(page.getByText('Delivered', { exact: true })).toBeVisible();
});

test('the cart can be edited, and an edited cart needs a new preview', async ({ page }) => {
  await signUp(page);
  await say(page, 'masala dosa');
  const preview = page.getByRole('region', { name: 'Order preview' });
  await expect(preview.getByRole('button', { name: 'Confirm order' })).toBeVisible();

  const cart = page.getByRole('complementary', { name: 'Cart and orders' });
  if (!(await cart.isVisible())) await page.getByRole('button', { name: /^Cart/ }).click();
  await cart.getByRole('button', { name: /^One more/ }).click();
  await expect(cart.getByRole('group', { name: /^Quantity of/ })).toContainText('2');
  await expect(preview.getByRole('button', { name: 'Confirm order' })).toHaveCount(0);
  await expect(preview).toContainText('The cart changed');
});

test('text with HTML in it is shown as plain text', async ({ page }) => {
  await signUp(page);
  const attack = '<img src=x onerror="window.hacked=1"><b>bold?</b>';
  await say(page, `repeat: ${attack}`);
  await expect(page.locator('.bubble.genie').last()).toHaveText(attack);
  await expect(page.locator('.chat-log img, .chat-log b')).toHaveCount(0);
  expect(await page.evaluate(() => (window as { hacked?: number }).hacked)).toBeUndefined();
});
