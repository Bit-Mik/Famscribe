const { test, expect } = require('@playwright/test');
const fs = require('node:fs');
const path = require('node:path');
const fixtures = () => JSON.parse(fs.readFileSync('.local/e2e-fixture.json', 'utf8'));
async function isolate(page, actor) {
    await page.setExtraHTTPHeaders({ 'X-Famscribe-Test-Actor': actor });
    await page.route('**/*', (route) =>
        route.request().url().startsWith('http://127.0.0.1:8091/') ||
        route.request().url().startsWith('data:')
            ? route.continue()
            : route.abort(),
    );
    page.on('dialog', (dialog) => dialog.accept());
}
async function member(page, email) {
    await page.goto('/creator/auth/sign-in/?next=/wallet/');
    await page.getByText('Use an email link', { exact: true }).click();
    await page.getByLabel(/^Email:?$/).fill(email);
    await page.getByRole('button', { name: 'Send sign-in link' }).click();
    let link;
    await expect
        .poll(() => {
            for (const filename of fs.readdirSync(fixtures().emails).reverse()) {
                const text = fs.readFileSync(path.join(fixtures().emails, filename), 'utf8');
                if (text.includes(`To: ${email}`))
                    link = text.match(
                        /http:\/\/127\.0\.0\.1:8091\/[^\s<>]*magic-link\/verify\/[^\s<>]+/,
                    )?.[0];
                if (link) return true;
            }
            return false;
        })
        .toBe(true);
    await page.goto(link);
    await expect(page).toHaveURL(/\/wallet\/$/);
}
async function operatorPage(browser, actor) {
    const context = await browser.newContext();
    const page = await context.newPage();
    await isolate(page, actor);
    await page.goto('http://127.0.0.1:8091/admin/');
    await page.getByLabel('Username:').fill(fixtures().bank_operator.username);
    await page.getByLabel('Password:').fill(fixtures().bank_operator.password);
    await page.getByRole('button', { name: 'Log in', exact: true }).click();
    await expect(page.getByText('Review queues', { exact: true })).toBeVisible();
    return { context, page };
}
test.beforeEach(async ({ page }, info) => isolate(page, `${info.project.name}:${info.title}`));

test('wallet pays messages downloads and memberships with recovery and explicit renewal consent', async ({
    page,
}, info) => {
    await member(page, `wallet-member-${info.project.name}@example.test`);
    await expect(page.locator('[data-wallet-balance]')).toHaveText('₹0.00');
    await page.getByLabel(/^Amount in rupees:?$/).fill('500');
    await page.getByRole('button', { name: 'Add sample funds' }).click();
    await expect(page.locator('[data-wallet-balance]')).toHaveText('₹500.00');
    await page.goto('/creator/demo-creator/chat/');
    await page.locator('#chat-payment-method').selectOption('wallet');
    await page.locator('[name=body]').fill('A sample wallet question');
    await page.getByRole('button', { name: /Send \(₹99.00\)/ }).click();
    await expect(page.locator('#messages-container')).toContainText('A sample wallet question');
    const product = async () => {
        await page.goto('/creator/demo-creator/');
        await page.locator('#tab-btn-products').click();
        await page
            .locator('#tab-content-products div.group')
            .filter({ has: page.getByRole('heading', { name: 'Studio handbook', exact: true }) })
            .getByRole('button')
            .click();
        await page.locator('#checkout-payment-method').selectOption('wallet');
    };
    // Lose the HTTP response after a committed debit, then retry across refresh.
    let lost = false,
        originalPayload,
        originalCheckout;
    await page.route('**/payments/checkout/', async (route) => {
        if (!lost && route.request().postDataJSON().product_id) {
            lost = true;
            originalPayload = route.request().postDataJSON();
            originalCheckout = await (await route.fetch()).json();
            await route.abort();
        } else await route.continue();
    });
    await product();
    await page.locator('#checkout-form button[type=submit]').click();
    await expect.poll(() => !!originalCheckout).toBe(true);
    await expect(page.locator('#checkout-form button[type=submit]')).toBeEnabled();
    await page.reload();
    await expect(
        page
            .locator('#tab-content-products div.group')
            .filter({ has: page.getByRole('heading', { name: 'Studio handbook', exact: true }) })
            .getByRole('link', { name: 'Download File' }),
    ).toBeVisible();
    const csrf = await page.locator('#checkout-form [name=csrfmiddlewaretoken]').inputValue();
    const retry = await page.request.post('/payments/checkout/', {
        data: originalPayload,
        headers: { 'X-CSRFToken': csrf },
    });
    expect(retry.status()).toBe(200);
    expect((await retry.json()).status_url).toBe(originalCheckout.status_url);
    await page.goto('/wallet/');
    await expect(page.locator('[data-wallet-balance]')).toHaveText('₹252.00');
    await page.goto(`/creator/demo-creator/memberships/${fixtures().tiers.Studio}/`);
    await page.getByRole('button', { name: 'Pay ₹99.00 with wallet' }).click();
    await expect(page.getByRole('heading', { name: 'Your membership is active' })).toBeVisible();
    await page.getByRole('checkbox', { name: /I authorise wallet deductions/ }).check();
    await page.getByRole('button', { name: 'Enable wallet auto-renew' }).click();
    await expect(page.locator('[data-wallet-balance]')).toHaveText('₹153.00');
    await expect(page.getByText(/On · up to ₹99.00 from wallet every 30 days/)).toBeVisible();
    await page.getByRole('button', { name: 'Turn off auto-renew' }).click();
    await expect(
        page.getByText('Current access continues until expiry.', { exact: false }),
    ).toBeVisible();
    await page.evaluate(() => document.documentElement.classList.add('dark'));
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
        true,
    );
    fs.mkdirSync('.local/visual-checks', { recursive: true });
    await page.screenshot({
        path: `.local/visual-checks/wallet-${info.project.name}.png`,
        fullPage: true,
    });
    await page.goto('/creator/dashboard/buyer-settings/#transactions');
    await expect(page.getByRole('link', { name: 'Studio handbook', exact: true })).toHaveCount(1);
});

test('member and support team exchange private followups with preserved history', async ({
    page,
    browser,
}, info) => {
    await member(page, `support-conversation-${info.project.name}@example.test`);
    await page.goto('/support/');
    const subject = `Wallet help ${info.project.name}`;
    await page.getByLabel('What do you need help with?', { exact: true }).fill(subject);
    await page.getByLabel(/^Tell us what happened:?$/).fill('Please explain wallet renewals.');
    await page.getByRole('button', { name: 'Send request' }).click();
    const ticketUrl = page.url();
    const ops = await operatorPage(browser, `support-operator-${info.project.name}`);
    try {
        await ops.page.goto('http://127.0.0.1:8091/admin/common/supportticket/');
        await ops.page.getByRole('textbox', { name: 'Search' }).fill(subject);
        await ops.page.getByRole('button', { name: 'Search' }).click();
        await ops.page.locator('#result_list tbody th a').first().click();
        const reviewUrl = ops.page.url();
        await ops.page
            .locator('#id_team_reply')
            .fill('Renewals use credit only with your consent.');
        await ops.page.locator('#id_status').selectOption('resolved');
        await ops.page.locator('input[name=_save]').click();
        await page.reload();
        await expect(
            page.getByText('Renewals use credit only with your consent.', { exact: true }),
        ).toBeVisible();
        await page.getByLabel(/^Send a follow-up:?$/).fill('Thank you. How do I stop it?');
        await page.getByRole('button', { name: 'Send follow-up' }).click();
        await ops.page.goto(reviewUrl);
        await expect(ops.page.locator('body')).toContainText('Thank you. How do I stop it?');
        await ops.page
            .locator('#id_team_reply')
            .fill('Use Turn off auto-renew on the Wallet page.');
        await ops.page.locator('input[name=_save]').click();
        await page.reload();
        await expect(
            page.getByText('Renewals use credit only with your consent.', { exact: true }),
        ).toBeVisible();
        await expect(
            page.getByText('Use Turn off auto-renew on the Wallet page.', { exact: true }),
        ).toBeVisible();
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
            true,
        );
        await page.screenshot({
            path: `.local/visual-checks/support-${info.project.name}.png`,
            fullPage: true,
        });
        await page.context().clearCookies();
        await page.goto(ticketUrl);
        await expect(page).toHaveURL(/auth\/sign-in/);
    } finally {
        await ops.context.close();
    }
});

test('operator reviews identity and records creator suspension with visible feedback', async ({
    page,
    browser,
}, info) => {
    const credentials = fixtures().review_creators[info.project.name];
    const ops = await operatorPage(browser, `identity-operator-${info.project.name}`);
    try {
        await ops.page.goto('http://127.0.0.1:8091/admin/accounts/creator/');
        await ops.page.getByRole('link', { name: credentials.username, exact: true }).click();
        await ops.page.locator('#id_kyc_status').selectOption('rejected');
        await ops.page.locator('#id_kyc_review_reason').fill('Please submit a clearer document.');
        await ops.page.locator('#id_account_action').selectOption('suspend');
        await ops.page.locator('#id_action_reason').fill('Awaiting identity review.');
        await ops.page.locator('input[name=_save]').click();
        await page.goto('/creator/dashboard/login/');
        await page.getByText('Use a password', { exact: true }).click();
        await page.getByLabel(/^Email or username:?$/).fill(credentials.username);
        await page.getByLabel(/^Password:?$/).fill(credentials.password);
        await page.getByRole('button', { name: 'Sign in', exact: true }).click();
        await expect(page).toHaveURL(/\/creator\/dashboard\/buyer-settings\/(?:#.*)?$/);
        await page.goto('/creator/dashboard/');
        await expect(page.locator('body')).toContainText('Awaiting identity review.');
        await page.goto('/creator/dashboard/kyc-onboarding/');
        await expect(
            page.getByText('Message from our team: Please submit a clearer document.'),
        ).toBeVisible();
        await ops.page.goto('http://127.0.0.1:8091/admin/');
        await ops.page.screenshot({
            path: `.local/visual-checks/operations-${info.project.name}.png`,
            fullPage: true,
        });
    } finally {
        await ops.context.close();
    }
});
