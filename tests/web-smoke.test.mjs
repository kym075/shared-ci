import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { test } from 'node:test';
import { checkPage } from '../checks/web-smoke.mjs';

async function withPage(status, html, check, headers = {}) {
  const server = createServer((_request, response) => {
    response.writeHead(status, { 'content-type': 'text/html; charset=utf-8', ...headers });
    response.end(html);
  });
  await new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(0, '127.0.0.1', resolve);
  });
  try {
    await check(`http://127.0.0.1:${server.address().port}/`);
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
}

test('accepts a visible initial screen rendered by JavaScript', async () => {
  await withPage(
    200,
    '<main></main><script>document.querySelector("main").textContent = "Ready"</script>',
    checkPage,
  );
});

test('rejects a blank screen even when HTTP succeeds', async () => {
  await withPage(200, '<main hidden>Not visible</main>', (url) =>
    assert.rejects(checkPage(url, { timeout: 700 }), /visible page content/),
  );
});

test('rejects HTTP errors even when the page renders content', async () => {
  await withPage(500, '<main>Server error</main>', (url) =>
    assert.rejects(checkPage(url), /HTTP 500/),
  );
});

test('rejects text inside a hidden body', async () => {
  await withPage(200, '<body hidden>Ready</body>', (url) =>
    assert.rejects(checkPage(url, { timeout: 700 }), /visible page content/),
  );
});

test('rejects navigation to a different local origin', async () => {
  await withPage(200, '<main>Wrong origin</main>', async (location) => {
    await withPage(302, '', (url) => assert.rejects(checkPage(url), /different origin/), {
      location,
    });
  });
});
