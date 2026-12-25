import { expect, test, type Page } from '@playwright/test';
import { say, signUp } from './steps';

/** Replaces the browser's speech features: `hear` acts as the microphone, `said` as the speaker. */
async function fakeSpeech(page: Page) {
  await page.addInitScript(() => {
    const speech = { said: [] as string[], current: null as null | Record<string, unknown> };
    class Recogniser {
      onresult: ((event: unknown) => void) | null = null;
      onerror: ((event: unknown) => void) | null = null;
      onend: (() => void) | null = null;
      start() {
        speech.current = this as unknown as Record<string, unknown>;
      }
      abort() {
        speech.current = null;
      }
    }
    Object.assign(window, {
      speech,
      SpeechRecognition: Recogniser,
      hear(transcript: string, confidence: number) {
        const active = speech.current as unknown as Recogniser;
        active.onresult?.({ results: [{ isFinal: true, 0: { transcript, confidence } }] });
        active.onend?.();
      },
      refuse(error: string) {
        const active = speech.current as unknown as Recogniser;
        active.onerror?.({ error });
        active.onend?.();
      },
    });
    Object.defineProperty(window, 'speechSynthesis', {
      value: {
        cancel() {},
        speak(words: SpeechSynthesisUtterance) {
          speech.said.push(words.text);
          setTimeout(() => void words.onend?.(new Event('end') as SpeechSynthesisEvent), 50);
        },
      },
    });
  });
}

interface SpeechWindow {
  speech: { said: string[] };
  hear(text: string, confidence: number): void;
  refuse(error: string): void;
}

async function speak(page: Page, text: string, confidence = 0.95) {
  await page.getByRole('button', { name: 'Speak your message' }).click();
  await expect(page.getByText('Listening…')).toBeVisible();
  await page.evaluate(([words, sure]) => (window as unknown as SpeechWindow).hear(words, sure), [
    text,
    confidence,
  ] as const);
}

const said = (page: Page): Promise<string> =>
  page.evaluate(() => (window as unknown as SpeechWindow).speech.said.join(' | '));

test('a full order works by voice', async ({ page }) => {
  await fakeSpeech(page);
  await signUp(page);
  await speak(page, 'masala dosa');
  // The words are shown before they are sent.
  await expect(page.getByLabel('Message Genie')).toHaveValue('masala dosa');
  await expect(page.getByText('Sending what I heard…')).toBeVisible();
  await expect(page.getByRole('region', { name: 'Order preview' })).toBeVisible();
  await expect.poll(() => said(page)).toMatch(/Here is your order: \d+ rupees.*Shall I place it/);

  await speak(page, 'yes');
  await expect(page.getByText('Your order is placed.')).toBeVisible();
  await expect.poll(() => said(page)).toContain('Your order is placed.');
});

test('an unclear yes is not sent by itself, and speech can be cancelled', async ({ page }) => {
  await fakeSpeech(page);
  await signUp(page);
  await speak(page, 'pizza');
  await page.getByRole('button', { name: 'Cancel' }).click();
  await say(page, 'masala dosa');
  await expect(page.getByText('Shall I place it?')).toBeVisible();

  await speak(page, 'yes', 0.4);
  await expect(page.getByLabel('Message Genie')).toHaveValue('yes');
  await page.waitForTimeout(3000); // Longer than the delay before clear speech is sent.
  await expect(page.locator('.bubble.user')).toHaveText(['masala dosa']);
  await page.getByRole('button', { name: 'Send' }).click();
  await expect(page.getByText('Your order is placed.')).toBeVisible();
  expect(await said(page)).toBe(''); // Typed or tapped messages are answered silently.
});

test('typing works when the microphone is refused or speech is unsupported', async ({ page }) => {
  await fakeSpeech(page);
  await signUp(page);
  await page.getByRole('button', { name: 'Speak your message' }).click();
  await page.evaluate(() => (window as unknown as SpeechWindow).refuse('not-allowed'));
  await expect(page.getByText('The microphone is blocked.')).toBeVisible();

  await page.addInitScript(() =>
    Object.assign(window, { SpeechRecognition: undefined, webkitSpeechRecognition: undefined }),
  );
  await page.reload();
  const mic = page.getByRole('button', { name: 'Speak your message' });
  await expect(mic).toHaveAttribute('aria-disabled', 'true');
  await mic.click({ force: true });
  await expect(page.getByText('This browser cannot recognise speech.')).toBeVisible();
  await say(page, 'masala dosa');
  await expect(page.getByText('Shall I place it?')).toBeVisible();
});

test('"my usual" is offered after a first order', async ({ page }) => {
  await signUp(page);
  await expect(page.getByRole('button', { name: 'Surprise me with a dessert' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'My usual, please' })).toHaveCount(0);
  await say(page, 'masala dosa');
  await page.getByRole('button', { name: 'Confirm order' }).click();
  await expect(page.getByText('Your order is placed.')).toBeVisible();
  await page.getByRole('button', { name: 'New chat' }).click();
  // An update about the order must not hide the suggestions.
  await expect(page.getByText('Order update:').first()).toBeVisible();
  await page.getByRole('button', { name: 'My usual, please' }).click();
  await expect(page.getByRole('region', { name: 'Order preview' })).toContainText('Masala Dosa');
});

test('a friend joins by link, adds a dish, and their allergy blocks another', async ({
  page,
  browser,
}) => {
  await signUp(page);
  await say(page, 'masala dosa');
  await expect(page.getByText('Shall I place it?')).toBeVisible();
  const side = page.getByRole('complementary', { name: 'Cart and orders' });
  if (!(await side.isVisible())) await page.getByRole('button', { name: /^Cart/ }).click();
  await side.getByText('Order with friends').click();
  await side.getByLabel('Your name, as friends will see it').fill('Priya');
  await side.getByRole('button', { name: 'Start a group order' }).click();
  const link = await side.getByLabel('Link for your friends').inputValue();

  const friend = await (await browser.newContext()).newPage();
  await friend.goto(link);
  await expect(friend.getByRole('heading', { name: 'Priya’s group order' })).toBeVisible();
  await friend.getByLabel('Your name').fill('Ravi');
  await friend.getByRole('radio', { name: /^Non-vegetarian/ }).check();
  await friend.getByRole('button', { name: 'Join the order' }).click();
  await expect(friend.getByRole('list', { name: 'The order so far' })).toContainText('Masala Dosa');
  await friend.getByRole('button', { name: /^Add / }).last().click();
  await expect(friend.getByText('1 yours')).toBeVisible();
  await expect(side.getByText('1 added by Ravi')).toBeVisible({ timeout: 15_000 });

  // The masala dosa contains an allergen a second friend avoids.
  const dosa = side.locator('.cart-item').filter({ hasText: 'Masala Dosa' });
  await expect(dosa.locator('.conflict')).toHaveCount(0);
  const second = await (await browser.newContext()).newPage();
  await second.goto(link);
  await second.getByLabel('Your name').fill('Asha');
  await second.getByRole('radio', { name: /^Non-vegetarian/ }).check();
  await second.getByLabel('Anything else').fill('masala dosa');
  await second.getByRole('button', { name: 'Join the order' }).click();
  await expect(dosa.locator('.conflict')).toContainText('someone in this group order', {
    timeout: 15_000,
  });
  await side.getByRole('button', { name: 'End the group order' }).click();
  await expect(friend.getByText('This group order has ended.')).toBeVisible({ timeout: 15_000 });
});
