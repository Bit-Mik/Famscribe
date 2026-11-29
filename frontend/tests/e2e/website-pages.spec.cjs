const { test, expect } = require('@playwright/test');
const fs = require('node:fs');
const fixtures = () => JSON.parse(fs.readFileSync('.local/e2e-fixture.json', 'utf8'));

test.beforeEach(async ({ page }, info) => {
    await page.setExtraHTTPHeaders({
        'X-Famscribe-Test-Actor': `${info.project.name}:${info.title}`,
    });
    await page.route('**/*', (route) =>
        route.request().url().startsWith('http://127.0.0.1:8091/') ||
        route.request().url().startsWith('data:')
            ? route.continue()
            : route.abort(),
    );
});

test('the footer reaches the viewport bottom and follows overflowing content', async ({ page }) => {
    await page.goto('/creator/auth/password-reset/done/');
    await expect(page.getByRole('heading', { name: 'Password recovery' })).toBeVisible();
    const footer = page.getByRole('contentinfo');
    const viewportGap = () =>
        footer.evaluate((element) => element.getBoundingClientRect().bottom - innerHeight);
    expect(Math.abs(await viewportGap())).toBeLessThan(1);

    const main = page.getByRole('main');
    await main.evaluate((element) => (element.style.minHeight = '150vh'));
    const mainBounds = await main.boundingBox();
    const footerBounds = await footer.boundingBox();
    expect(footerBounds.y).toBeGreaterThanOrEqual(mainBounds.y + mainBounds.height);
    expect(footerBounds.y).toBeGreaterThan(page.viewportSize().height);

    await main.evaluate((element) => element.style.removeProperty('min-height'));
    expect(Math.abs(await viewportGap())).toBeLessThan(1);
});

async function scanPages(page, paths, info) {
    const problems = new Set();
    let currentPath;
    page.on('pageerror', (error) => problems.add(`${currentPath}: ${error.message}`));
    page.on('response', (response) => {
        if (response.url().startsWith('http://127.0.0.1:8091/') && response.status() >= 400)
            problems.add(`${currentPath}: ${response.status()} ${response.url()}`);
    });
    for (const path of paths) {
        currentPath = path;
        const response = await page.goto(path);
        expect(response.status(), path).toBe(200);
        for (const theme of ['light', 'dark']) {
            await page.evaluate((value) => {
                localStorage.setItem('famscribe-theme', value);
                document.documentElement.classList.toggle('dark', value === 'dark');
            }, theme);
            const found = await page.evaluate(() => {
                const visible = (element) => element.getClientRects().length > 0;
                const errors = [];
                if (document.documentElement.scrollWidth > innerWidth + 1)
                    errors.push(
                        `horizontal overflow ${document.documentElement.scrollWidth}/${innerWidth}`,
                    );
                const ids = [...document.querySelectorAll('[id]')].map((element) => element.id);
                for (const id of new Set(ids.filter((id, index) => ids.indexOf(id) !== index)))
                    errors.push(`duplicate id ${id}`);
                for (const field of document.querySelectorAll('input, select, textarea')) {
                    if (
                        !visible(field) ||
                        ['hidden', 'submit', 'button', 'reset'].includes(field.type) ||
                        field.labels?.length ||
                        field.getAttribute('aria-label') ||
                        field.getAttribute('aria-labelledby')
                    )
                        continue;
                    errors.push(`unlabelled field ${field.name || field.id}`);
                }
                for (const control of document.querySelectorAll('button, a[href]')) {
                    if (
                        visible(control) &&
                        !control.textContent.trim() &&
                        !control.getAttribute('aria-label') &&
                        !control.getAttribute('aria-labelledby') &&
                        !control.getAttribute('title') &&
                        !control.querySelector('img[alt]:not([alt=""])')
                    )
                        errors.push(
                            `unlabelled ${control.tagName.toLowerCase()} ${control.id || control.getAttribute('href') || control.getAttribute('onclick')}`,
                        );
                }
                for (const image of document.querySelectorAll('img')) {
                    if (
                        visible(image) &&
                        image.getAttribute('src') &&
                        image.complete &&
                        !image.naturalWidth
                    )
                        errors.push(`broken image ${image.getAttribute('src')}`);
                }
                return errors;
            });
            found.forEach((error) => problems.add(`${path}: ${error}`));
            if (theme === 'light')
                await page.screenshot({
                    path: info.outputPath(path.replace(/[^a-z0-9]+/gi, '-') + '.png'),
                    fullPage: true,
                    animations: 'disabled',
                });
        }
    }
    await info.attach('page-audit', {
        body: JSON.stringify([...problems], null, 2),
        contentType: 'application/json',
    });
    expect([...problems]).toEqual([]);
}

test('public pages have working assets, labelled controls and no page overflow', async ({
    page,
}, info) => {
    const fixture = fixtures();
    await scanPages(
        page,
        [
            '/',
            '/help/',
            '/pricing/',
            '/creator/auth/sign-in/',
            '/creator/auth/password-reset/',
            '/creator/auth/password-reset/done/',
            '/creator/auth/creator-email/signup/',
            '/creator/demo-creator/',
            `/creator/demo-creator/posts/${fixture.posts['Welcome to the community']}/`,
            `/creator/demo-creator/posts/${fixture.posts['Inside the studio']}/`,
            `/creator/demo-creator/memberships/${fixture.tiers.Community}/`,
            `/creator/demo-creator/memberships/${fixture.tiers.Studio}/`,
            '/creator/demo-creator/chat/',
        ],
        info,
    );
});

test('creator and member pages have working assets, labelled controls and no page overflow', async ({
    page,
}, info) => {
    test.setTimeout(60000);
    const fixture = fixtures();
    const login = fixture.credentials.creator;
    await page.goto('/creator/dashboard/login/');
    await page.getByText('Use a password', { exact: true }).click();
    await page.getByLabel(/^Email or username:?$/).fill(login.username);
    await page.getByLabel(/^Password:?$/).fill(login.password);
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await expect(page).toHaveURL(/buyer-settings/);
    await scanPages(
        page,
        [
            '/creator/dashboard/',
            '/creator/dashboard/earnings/',
            '/creator/dashboard/payouts/',
            '/creator/dashboard/audience/',
            '/creator/dashboard/analytics/',
            '/creator/dashboard/settings/',
            '/creator/dashboard/kyc-onboarding/',
            '/dashboard/posts/',
            `/dashboard/posts/${fixture.posts['Welcome to the community']}/edit/`,
            '/dashboard/tiers/',
            `/dashboard/memberships/${fixture.tiers.Studio}/edit/`,
            '/dashboard/products/',
            `/dashboard/products/${fixture.products['Studio handbook'].id}/edit/`,
            '/dashboard/messages/',
            '/creator/dashboard/buyer-settings/',
            '/wallet/',
            '/support/',
            '/creator/demo-creator/chat/',
        ],
        info,
    );
});

test('staff review pages render and keep their controls labelled', async ({ page }, info) => {
    await page.goto('/admin/');
    await page.getByLabel('Username:').fill(fixtures().bank_operator.username);
    await page.getByLabel('Password:').fill(fixtures().bank_operator.password);
    await page.getByRole('button', { name: 'Log in', exact: true }).click();
    await expect(page.getByText('Review queues', { exact: true })).toBeVisible();
    await scanPages(
        page,
        [
            '/admin/',
            '/admin/accounts/creator/',
            '/admin/accounts/bankaccount/',
            '/admin/common/supportticket/',
            '/admin/payments/transaction/',
            '/admin/payments/wallet/',
            '/admin/analytics/payout/',
        ],
        info,
    );
});
