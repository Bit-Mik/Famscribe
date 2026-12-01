const { test, expect } = require('@playwright/test');
const fs = require('node:fs');
const path = require('node:path');
const fixtures = () => JSON.parse(fs.readFileSync('.local/e2e-fixture.json', 'utf8'));

test.beforeEach(async ({ page }, info) => {
    await page.setExtraHTTPHeaders({
        'X-Famscribe-Test-Actor': `${info.project.name}:${info.title}`,
    });
    await page.route('**/*', (route) =>
        route.request().url().startsWith('http://127.0.0.1:8091/')
            ? route.continue()
            : route.abort(),
    );
});
async function openMenu(page) {
    await page.waitForLoadState('load');
    await page.getByRole('button', { name: 'Open navigation menu' }).click();
    return page.getByRole('navigation', { name: 'Account navigation' });
}
async function memberLogin(page, email) {
    await page.goto('/creator/auth/sign-in/?next=/creator/dashboard/buyer-settings/');
    await page.getByText('Use an email link', { exact: true }).click();
    await page.getByLabel(/^Email:?$/).fill(email);
    await page.getByRole('button', { name: 'Send sign-in link' }).click();
    let link;
    await expect
        .poll(() => {
            const files = fs
                .readdirSync(fixtures().emails)
                .map((name) => path.join(fixtures().emails, name));
            for (const file of files.reverse()) {
                const body = fs.readFileSync(file, 'utf8');
                if (body.includes(`To: ${email}`)) {
                    link = body.match(
                        /http:\/\/127\.0\.0\.1:8091\/creator\/auth\/magic-link\/verify\/[^\s<>]+/,
                    )?.[0];
                    if (link) return true;
                }
            }
            return false;
        })
        .toBe(true);
    await page.goto(link);
    await expect(page.getByRole('heading', { name: 'My library', exact: true })).toBeVisible();
}

test('the navigation icon animates to a cross and back', async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    await page.goto('/creator/auth/sign-in/');
    const toggle = page.locator('#hamburger-btn');
    const menu = page.locator('#dropdown-menu');
    const lines = toggle.locator('path');
    const angles = () =>
        toggle.locator('path:first-child, path:last-child').evaluateAll((outerLines) =>
            outerLines.map((line) => {
                const matrix = new DOMMatrixReadOnly(getComputedStyle(line).transform);
                return Math.round((Math.atan2(matrix.b, matrix.a) * 180) / Math.PI);
            }),
        );

    await expect(menu).toBeHidden();
    await expect.poll(angles).toEqual([0, 0]);
    for (const animated of [lines.first(), menu]) {
        expect(
            await animated.evaluate((element) =>
                parseFloat(getComputedStyle(element).transitionDuration),
            ),
        ).toBeGreaterThan(0);
    }

    await toggle.click();
    await expect(toggle).toHaveAccessibleName('Close navigation menu');
    await expect(menu).toBeVisible();
    await expect.poll(angles).toEqual([45, -45]);
    await expect(lines.nth(1)).toHaveCSS('opacity', '0');

    await toggle.click();
    await expect(toggle).toHaveAccessibleName('Open navigation menu');
    await expect(menu).toBeHidden();
    await expect.poll(angles).toEqual([0, 0]);
    await expect(lines.nth(1)).toHaveCSS('opacity', '1');

    await page.emulateMedia({ reducedMotion: 'reduce' });
    await expect(lines.first()).toHaveCSS('transition-duration', '0s');
    await expect(menu).toHaveCSS('transition-duration', '0s');
});

test('creator switches to member, joins a creator, and returns to the studio', async ({
    page,
}, info) => {
    if (info.project.name === 'desktop') await page.setViewportSize({ width: 894, height: 876 });
    const login = fixtures().bank_creators[info.project.name];
    await page.goto('/creator/dashboard/login/');
    await page.getByText('Use a password', { exact: true }).click();
    await page.getByLabel(/^Email or username:?$/).fill(login.username);
    await page.getByLabel(/^Password:?$/).fill(login.password);
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await expect(page).toHaveURL(/\/creator\/dashboard\/buyer-settings\/(?:#.*)?$/);
    await page.goto('/creator/dashboard/');
    await page.goto('/creator/dashboard/buyer-settings/');
    let menu = await openMenu(page);
    await expect(menu.getByRole('button', { name: 'Member', exact: true })).toHaveAttribute(
        'aria-pressed',
        'true',
    );
    await menu.getByRole('button', { name: 'Creator', exact: true }).click();
    await expect(page).toHaveURL(/\/creator\/dashboard\/$/);
    menu = await openMenu(page);
    await expect(menu.getByRole('button', { name: 'Creator', exact: true })).toHaveAttribute(
        'aria-pressed',
        'true',
    );
    await menu.getByRole('button', { name: 'Member', exact: true }).click();
    await expect(page).toHaveURL('http://127.0.0.1:8091/');
    menu = await openMenu(page);
    await expect(menu.getByRole('button', { name: 'Member', exact: true })).toHaveAttribute(
        'aria-pressed',
        'true',
    );
    await expect(menu.getByRole('link', { name: 'Payouts', exact: true })).toHaveCount(0);
    await page.keyboard.press('Escape');
    await expect(menu).not.toBeVisible();
    await expect(page.getByRole('button', { name: 'Open navigation menu' })).toBeFocused();
    await page.goto(`/creator/demo-creator/memberships/${fixtures().tiers.Community}/`);
    await page.getByRole('button', { name: 'Join for free', exact: true }).click();
    await expect(
        page.getByRole('heading', { name: 'Your membership is active', exact: true }),
    ).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Community', exact: true })).toBeVisible();
    await page.goto('/creator/demo-creator/');
    await expect(page.getByText(/^Viewing as /)).toHaveCount(0);
    await page.goto('/creator/dashboard/buyer-settings/#memberships');
    await expect(page.locator('#tab-memberships')).toContainText('Community');
    await page.reload();
    menu = await openMenu(page);
    await expect(menu.getByRole('button', { name: 'Member', exact: true })).toHaveAttribute(
        'aria-pressed',
        'true',
    );
    if (info.project.name === 'desktop') {
        fs.mkdirSync('.local/visual-checks', { recursive: true });
        await page.screenshot({ path: '.local/visual-checks/member-mode-menu.png' });
    }
    await menu.getByRole('link', { name: 'Explore', exact: true }).click();
    await page.waitForURL('http://127.0.0.1:8091/');
    menu = await openMenu(page);
    await expect(menu.getByRole('link', { name: 'My library', exact: true })).toBeVisible();
    await menu.getByRole('button', { name: 'Creator', exact: true }).click();
    await expect(page).toHaveURL(/\/creator\/dashboard\/$/);
    menu = await openMenu(page);
    await expect(menu.getByRole('button', { name: 'Creator', exact: true })).toHaveAttribute(
        'aria-pressed',
        'true',
    );
    await menu.getByRole('link', { name: 'Posts', exact: true }).click();
    await expect(page).toHaveURL(/\/dashboard\/posts\/$/);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
        true,
    );
});

test('normal member gets a consumer menu and signs out without becoming a creator', async ({
    page,
}, info) => {
    await memberLogin(page, `reader-${info.project.name}@example.test`);
    let menu = await openMenu(page);
    await expect(menu.locator('[data-account-switcher]')).toHaveCount(0);
    await expect(menu.getByRole('link', { name: 'Start creating', exact: true })).toBeVisible();
    await expect(menu.getByRole('link', { name: 'Payouts', exact: true })).toHaveCount(0);
    await menu.getByRole('link', { name: 'My memberships', exact: true }).click();
    await expect(page.locator('#tab-memberships')).toBeVisible();
    menu = await openMenu(page);
    await menu.getByRole('link', { name: 'Payment history', exact: true }).click();
    await expect(page.locator('#tab-transactions')).toBeVisible();
    menu = await openMenu(page);
    await menu.getByRole('button', { name: 'Log out', exact: true }).click();
    await expect(page).toHaveURL('http://127.0.0.1:8091/');
    await page.goto('/creator/dashboard/buyer-settings/');
    await expect(page).toHaveURL(/\/creator\/auth\/sign-in\//);
});

test('Google connects an authoritative account without requesting another email', async ({
    page,
}, info) => {
    const email = `browser-authoritative-${info.project.name}@example.test`;
    await memberLogin(page, email);
    const before = fs.readdirSync(fixtures().emails).length;
    await page.context().clearCookies();
    await page.route('**/creator/auth/google/start/', async (route) => {
        const response = await route.fetch({ maxRedirects: 0 });
        const url = new URL(response.headers().location);
        expect(url.origin).toBe('https://accounts.google.com');
        const callback = new URL(url.searchParams.get('redirect_uri'));
        callback.searchParams.set('state', url.searchParams.get('state'));
        callback.searchParams.set('code', email);
        await route.fulfill({
            response,
            headers: { ...response.headers(), location: callback.href },
        });
    });
    await page.goto('/creator/auth/sign-in/');
    await page.getByRole('button', { name: 'Google' }).click();
    await expect(page.getByRole('heading', { name: 'My library', exact: true })).toBeVisible();
    expect(fs.readdirSync(fixtures().emails).length).toBe(before);
    const menu = await openMenu(page);
    await expect(menu.locator('[data-account-switcher]')).toHaveCount(0);
    await expect(menu.getByRole('link', { name: 'Start creating' })).toBeVisible();
});

test('public menu has one sign-in and never advertises admin even to staff', async ({
    page,
}, info) => {
    await page.goto('/');
    let menu = await openMenu(page);
    await expect(menu.getByRole('link', { name: 'Sign in', exact: true })).toHaveCount(1);
    for (const label of [
        'Member sign-in',
        'Creator sign-in',
        'Admin workspace',
        'Start creating',
    ]) {
        await expect(menu.getByRole('link', { name: label, exact: true })).toHaveCount(0);
    }
    await menu.getByRole('link', { name: 'Sign in', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'Sign in to Famscribe' })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
        true,
    );
    fs.mkdirSync('.local/visual-checks', { recursive: true });
    await page.screenshot({
        path: `.local/visual-checks/unified-signin-${info.project.name}.png`,
        fullPage: true,
    });
    await page.goto('/admin/');
    await page.getByLabel('Username:').fill(fixtures().bank_operator.username);
    await page.getByLabel('Password:').fill(fixtures().bank_operator.password);
    await page.getByRole('button', { name: 'Log in', exact: true }).click();
    await expect(page.getByText('Review queues', { exact: true })).toBeVisible();
    await page.goto('/');
    menu = await openMenu(page);
    await expect(menu.locator('a[href^="/admin/"]')).toHaveCount(0);
    await page.screenshot({ path: `.local/visual-checks/public-menu-${info.project.name}.png` });
    await page.context().clearCookies();
    await memberLogin(page, `admin-boundary-${info.project.name}@example.test`);
    expect((await page.request.get('/admin/', { maxRedirects: 0 })).status()).toBe(302);
});

test('verified member with an existing creator page switches without duplicate signup', async ({
    page,
}) => {
    await memberLogin(page, fixtures().credentials.creator.email);
    const menu = await openMenu(page);
    await expect(menu.getByRole('button', { name: 'Creator', exact: true })).toHaveAttribute(
        'aria-pressed',
        'false',
    );
    await menu.getByRole('button', { name: 'Creator', exact: true }).click();
    await expect(page).toHaveURL(/\/creator\/dashboard\/$/);
    const studioMenu = await openMenu(page);
    await expect(
        studioMenu.getByRole('link', { name: 'My Public Page', exact: true }),
    ).toHaveAttribute('href', '/creator/demo-creator/');
});
