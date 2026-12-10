async page => {
  const check = (condition, message) => { if (!condition) throw new Error(message); };
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto('http://127.0.0.1:18764/native.html');
  const icon = page.locator('.topbar .native');
  await icon.evaluate(image => image.decode());
  check(await icon.evaluate(image => image.naturalWidth === 61 && image.naturalHeight === 30), 'Native capture dimensions must be preserved');
  check((await icon.boundingBox()).width === 61, 'Top-bar native icon must not be rescaled');
  const first = await icon.screenshot();
  await page.waitForTimeout(480);
  check(!first.equals(await icon.screenshot()), 'Recorded native frames must move');
  for (const [label, state] of [['Bass', 'bass'], ['Treble', 'treble'], ['Silent', 'silent']]) {
    const button = page.getByRole('button', { name: label, exact: true });
    await button.click();
    await icon.evaluate(image => image.decode());
    check((await icon.getAttribute('src')).endsWith(`native-${state}.png`), `Expected real ${state} capture`);
    check(await button.getAttribute('aria-pressed') === 'true', `Expected accessible ${state} selection`);
    check((await icon.boundingBox()).width === 61, 'States must keep icon width fixed');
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
  return { passed: ['actual capture loaded at 1:1', 'recorded motion', 'bass/treble/silent native states', 'stable footprint', 'accessible state', 'reduced motion', 'narrow viewport', 'no page errors'] };
}
