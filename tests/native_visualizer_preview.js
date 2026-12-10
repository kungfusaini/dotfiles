async page => {
  const check = (condition, message) => { if (!condition) throw new Error(message); };
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto('http://127.0.0.1:18764/native.html');
  const icon = page.locator('.topbar .native');
  await icon.evaluate(image => image.decode());
  check(await icon.evaluate(image => image.naturalWidth === 61 && image.naturalHeight === 30), 'Native capture dimensions must be preserved');
  check((await icon.boundingBox()).width === 31, 'Compact preview must be 31 px wide');
  check((await icon.boundingBox()).height === 30, 'Compact preview must preserve height');
  check((await page.locator('.enlarged').boundingBox()).width === 124, 'Detail must be exactly 4× compact width');
  const volumeX = (await page.locator('.volume').boundingBox()).x;
  await page.getByRole('button', { name: 'Current · 61 px', exact: true }).click();
  check((await icon.boundingBox()).width === 61, 'Current comparison must preserve native size');
  check((await page.locator('.enlarged').boundingBox()).width === 244, 'Detail must be exactly 4× current width');
  check((await page.locator('.volume').boundingBox()).x === volumeX, 'Size selection must not move volume');
  await page.getByRole('button', { name: 'Compact · 31 px', exact: true }).click();
  const first = await icon.screenshot();
  await page.waitForTimeout(480);
  check(!first.equals(await icon.screenshot()), 'Recorded native frames must move');
  for (const [label, state] of [['Bass', 'bass'], ['Treble', 'treble'], ['Silent', 'silent']]) {
    const button = page.getByRole('button', { name: label, exact: true });
    await button.click();
    await icon.evaluate(image => image.decode());
    check((await icon.getAttribute('src')).endsWith(`native-${state}.png`), `Expected real ${state} capture`);
    check(await button.getAttribute('aria-pressed') === 'true', `Expected accessible ${state} selection`);
    check((await icon.boundingBox()).width === 31, 'States must keep compact icon width fixed');
    check(await page.getByRole('button', { name: 'Compact · 31 px', exact: true }).getAttribute('aria-pressed') === 'true', 'State selection must preserve compact size');
  }
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.getByRole('button', { name: 'Recorded motion', exact: true }).click();
  check((await icon.getAttribute('src')).endsWith('native-bass.png'), 'Reduced motion must show a static native frame');
  await page.setViewportSize({ width: 390, height: 760 });
  check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Narrow viewport must not overflow');
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.getByRole('button', { name: 'Recorded motion', exact: true }).click();
  await page.setViewportSize({ width: 1100, height: 820 });
  check(errors.length === 0, `Page errors: ${errors.join(', ')}`);
  return { passed: ['native source capture unchanged', '31/61 px width comparison', 'unchanged height', '4× detail matches selection', 'volume stays fixed', 'recorded motion', 'bass/treble/silent states', 'accessible size selection', 'reduced motion', 'narrow viewport', 'no page errors'] };
}
