import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { chromium } from 'playwright';

export async function checkPage(rawUrl, { timeout = 10_000 } = {}) {
  const url = new URL(rawUrl);
  if (!['http:', 'https:'].includes(url.protocol) || url.hostname !== '127.0.0.1') {
    throw new Error('Expected an HTTP(S) URL on 127.0.0.1');
  }
  const browser = await chromium.launch();
  try {
    const context = await browser.newContext({ serviceWorkers: 'block' });
    // This filter is not network isolation; redirects can still make requests.
    await context.route('**/*', (route) => {
      const target = new URL(route.request().url());
      return target.origin === url.origin ? route.continue() : route.abort();
    });
    const page = await context.newPage();
    const response = await page.goto(url.href, { waitUntil: 'domcontentloaded', timeout });
    if (response && new URL(response.url()).origin !== url.origin) {
      throw new Error('Navigation reached a different origin');
    }
    if (!response?.ok()) throw new Error(`HTTP ${response?.status() ?? 'no response'}`);
    try {
      await page.waitForFunction(
        (origin) => {
          if (location.origin !== origin || !document.body) return false;
          const texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
          const range = document.createRange();
          for (let node = texts.nextNode(); node; node = texts.nextNode()) {
            if (
              !node.data.trim() ||
              node.parentElement?.closest('script, style, template, noscript')
            ) {
              continue;
            }
            if (
              !node.parentElement?.checkVisibility({
                opacityProperty: true,
                visibilityProperty: true,
              })
            ) {
              continue;
            }
            range.selectNodeContents(node);
            if ([...range.getClientRects()].some((rect) => rect.width > 0 && rect.height > 0)) {
              return true;
            }
          }
          return false;
        },
        url.origin,
        { timeout },
      );
    } catch (error) {
      if (error.name !== 'TimeoutError') throw error;
      throw new Error('No visible page content', { cause: error });
    }
  } finally {
    await browser.close();
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  try {
    await checkPage(process.argv[2]);
    console.log('Initial page is visible');
  } catch (error) {
    console.error(error.message);
    process.exitCode = 1;
  }
}
