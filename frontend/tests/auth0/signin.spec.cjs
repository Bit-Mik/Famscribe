const { test, expect } = require('@playwright/test');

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

async function useAuth0Fixture(page, email) {
    await page.route('**/creator/auth/auth0/start/', async (route) => {
        const response = await route.fetch({ maxRedirects: 0 });
        const location = new URL(response.headers().location);
        expect(location.hostname).toBe('browser-fixture.auth0.com');
        expect(location.searchParams.get('connection')).toBe('google-oauth2');
        await route.fulfill({
            status: 302,
            headers: {
                location:
                    '/creator/auth/auth0/callback/?' +
                    new URLSearchParams({ state: location.searchParams.get('state'), code: email }),
            },
            body: '',
        });
    });
}

test('Auth0 Google creates a member without a Famscribe email and member switch opens Explore', async ({
    page,
}, info) => {
    const email = `browser-auth0-${info.project.name}@example.test`;
    await useAuth0Fixture(page, email);
    await page.goto('/creator/auth/sign-in/');
    await expect(
        page.getByRole('button', { name: 'Sign in or create an account', exact: true }),
    ).toBeVisible();
    await expect(page.getByText('Use a password', { exact: true })).toHaveCount(0);
    await expect(page.getByText('Use an email link', { exact: true })).toHaveCount(0);
    await expect(page.locator('input[name="password"], input[name="email"]')).toHaveCount(0);
    await page.screenshot({
        path: `test-results/auth0-signin-${info.project.name}.png`,
        fullPage: true,
    });
    await page.getByRole('button', { name: 'Continue with Google', exact: true }).click();
    await expect(page).toHaveURL(/dashboard\/buyer-settings/);
    await page.goto('/creator/account/start-creating/');
    const address = page.getByLabel('Your page address', { exact: true });
    await expect(address).not.toHaveValue('');
    await page.getByLabel('Your name', { exact: true }).fill(`Auth0 Artist ${info.project.name}`);
    await expect(address).toHaveValue(`auth0-artist-${info.project.name}`);
    await expect(page.locator('[data-page-address-preview]')).toHaveText(
        `http://127.0.0.1:8091/creator/auth0-artist-${info.project.name}/`,
    );
    await page.screenshot({
        path: `test-results/creator-address-${info.project.name}.png`,
        fullPage: true,
    });
    await page
        .getByLabel('Your page address', { exact: true })
        .fill(`my-custom-studio-${info.project.name}`);
    await page.getByLabel('Your name', { exact: true }).fill('My updated display name');
    await page
        .getByLabel('About your work', { exact: true })
        .fill('I share paintings and tutorials.');
    await page.getByRole('checkbox').check();
    await expect(address).toHaveValue(`my-custom-studio-${info.project.name}`);
    await expect(page.locator('[data-page-address-preview]')).toHaveText(
        `http://127.0.0.1:8091/creator/my-custom-studio-${info.project.name}/`,
    );
    await page.getByRole('button', { name: 'Create my page', exact: true }).click();
    await expect(page).toHaveURL(/\/dashboard\/$/);
    await page.locator('#hamburger-btn').click();
    await page.getByRole('button', { name: 'Member', exact: true }).click();
    await expect(page).toHaveURL('http://127.0.0.1:8091/');
});

test('Auth0 checkout uses the signed-in account and library membership details stay readable', async ({
    page,
}, info) => {
    const email = `browser-auth0-checkout-${info.project.name}@example.test`;
    await useAuth0Fixture(page, email);
    let emailRequests = 0;
    page.on('request', (request) => {
        if (request.url().includes('/magic-link/request/')) emailRequests += 1;
    });
    await page.goto('/creator/demo-creator/');
    await page.locator('#tab-btn-memberships').click();
    const community = page
        .locator('#tab-content-memberships div.group')
        .filter({ has: page.getByRole('heading', { name: 'Community', exact: true }) });
    await community.getByRole('button').click();
    await expect(page).toHaveURL(/auth\/sign-in/);
    await page.getByRole('button', { name: 'Continue with Google', exact: true }).click();
    await expect(page).toHaveURL(/creator\/demo-creator\/$/);
    await page.locator('#tab-btn-memberships').click();
    await community.getByRole('button').click();
    await expect(page.locator('#checkout-email')).toHaveAttribute('type', 'hidden');
    await expect(page.locator('#checkout-auto-renew')).toBeChecked();
    await expect(page.locator('#checkout-email')).toHaveValue(email);
    await expect(page.locator('#magic-link-form')).toHaveCount(0);
    await expect(page.getByText('Your purchase will be saved to your account.')).toBeVisible();
    await expect(
        page.getByText('You don’t need identity verification or bank details to buy.'),
    ).toBeVisible();
    const finished = page.waitForResponse(
        (response) => response.url().endsWith('/payments/checkout/') && response.status() === 200,
    );
    await page.locator('#checkout-form button[type="submit"]').click();
    await finished;
    await page.goto('/creator/dashboard/buyer-settings/#memberships');
    const row = page
        .locator('[data-membership-card]')
        .filter({ has: page.getByRole('heading', { name: 'Community', exact: true }) });
    await expect(row).toBeVisible();
    await expect(row.getByText('Free membership', { exact: true })).toBeVisible();
    await expect(row.getByRole('link', { name: 'View or renew' })).toBeVisible();
    await expect(row.getByRole('link', { name: 'Auto-renew on · Manage' })).toBeVisible();
    expect(emailRequests).toBe(0);
    if (info.project.name === 'desktop') await page.setViewportSize({ width: 1008, height: 876 });
    for (const theme of ['light', 'dark']) {
        await page.evaluate((theme) => {
            localStorage.setItem('famscribe-theme', theme);
            document.documentElement.classList.toggle('dark', theme === 'dark');
        }, theme);
        await page.screenshot({
            path: `test-results/membership-row-${info.project.name}-${theme}.png`,
            fullPage: true,
            animations: 'disabled',
        });
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
            true,
        );
    }
    await row.getByRole('link', { name: 'View or renew' }).click();
    await expect(
        page.getByRole('heading', { name: 'Your membership is active', exact: true }),
    ).toBeVisible();
    await page.goto('/wallet/');
    await page.getByRole('button', { name: 'Turn off auto-renew', exact: true }).click();
    await page.goto('/creator/dashboard/buyer-settings/#memberships');
    await expect(row.getByRole('link', { name: 'Auto-renew off · Manage' })).toBeVisible();
    await expect(row.getByText('Active', { exact: true })).toBeVisible();
    await page.goto('/creator/demo-creator/');
    await page.locator('#tab-btn-memberships').click();
    const studio = page
        .locator('#tab-content-memberships div.group')
        .filter({ has: page.getByRole('heading', { name: 'Studio', exact: true }) });
    await studio.getByRole('button').click();
    await expect(page.locator('#checkout-auto-renew')).toBeChecked();
    const paymentMethod = page.locator('#checkout-payment-method');
    await expect(paymentMethod).toHaveCSS('appearance', 'none');
    await expect(paymentMethod).toHaveCSS('background-position', 'calc(100% - 14px) 50%');
    expect(
        await paymentMethod.evaluate((element) => parseInt(getComputedStyle(element).paddingRight)),
    ).toBeGreaterThanOrEqual(40);
    await expect(
        page.locator(
            '#checkout-form input[name="account_number"], #checkout-form input[name="ifsc_code"]',
        ),
    ).toHaveCount(0);
    await page.screenshot({
        path: `test-results/membership-checkout-${info.project.name}.png`,
        fullPage: true,
        animations: 'disabled',
    });
});

test('Auth0 login cancellation returns to the simplified sign-in choices', async ({ page }) => {
    await page.route('**/creator/auth/auth0/start/', async (route) => {
        const response = await route.fetch({ maxRedirects: 0 });
        const location = new URL(response.headers().location);
        expect(location.searchParams.has('connection')).toBe(false);
        await route.fulfill({
            status: 302,
            headers: {
                location:
                    '/creator/auth/auth0/callback/?' +
                    new URLSearchParams({
                        state: location.searchParams.get('state'),
                        error: 'access_denied',
                    }),
            },
            body: '',
        });
    });
    await page.goto('/creator/auth/sign-in/');
    await page.getByRole('button', { name: 'Sign in or create an account', exact: true }).click();
    await expect(page).toHaveURL(/auth\/sign-in/);
    await expect(page.getByText(/Sign-in could not be completed/)).toBeVisible();
    await expect(
        page.getByRole('button', { name: 'Continue with Google', exact: true }),
    ).toBeVisible();
    await expect(
        page.getByRole('button', { name: 'Sign in or create an account', exact: true }),
    ).toBeVisible();
    await expect(page.getByText('Use a password', { exact: true })).toHaveCount(0);
    await expect(page.getByText('Use an email link', { exact: true })).toHaveCount(0);
});
