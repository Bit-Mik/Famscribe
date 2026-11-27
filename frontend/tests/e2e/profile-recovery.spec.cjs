const { test, expect } = require('@playwright/test');
const fs = require('node:fs');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const fixtures = () => JSON.parse(fs.readFileSync('.local/e2e-fixture.json', 'utf8'));

test.beforeEach(async ({ page }, info) => {
    await page.setExtraHTTPHeaders({
        'X-Famscribe-Test-Actor': `${info.project.name}:${info.title}`,
    });
    await page.route('**/*', (route) => {
        const url = route.request().url();
        if (url === 'https://checkout.razorpay.com/v1/checkout.js')
            return route.fulfill({
                contentType: 'application/javascript',
                body: `window.Razorpay = class {
                    constructor(options) { this.options = options; }
                    on() {}
                    open() {
                        if (window.failConfirmation) this.options.handler({});
                        else this.options.modal.ondismiss();
                    }
                };`,
            });
        return url.startsWith('http://127.0.0.1:8091/') || url.startsWith('data:')
            ? route.continue()
            : route.abort();
    });
});

async function signin(page, email) {
    await page.goto('/creator/auth/sign-in/');
    await page.getByText('Use an email link', { exact: true }).click();
    await page.getByLabel(/^Email:?$/).fill(email);
    await page.getByRole('button', { name: 'Send sign-in link' }).click();
    let link;
    await expect
        .poll(() => {
            for (const name of fs.readdirSync(fixtures().emails)) {
                const text = fs.readFileSync(path.join(fixtures().emails, name), 'utf8');
                if (text.includes(`To: ${email}`))
                    link = text.match(
                        /http:\/\/127\.0\.0\.1:8091\/[^\s<>]*magic-link\/verify\/[^\s<>]+/,
                    )?.[0];
            }
            return !!link;
        })
        .toBe(true);
    await page.goto(link);
}

async function openPaidMembership(page) {
    await page.goto('/creator/demo-creator/#memberships');
    await page
        .locator('#tab-content-memberships button[onclick^="openCheckout"]')
        .filter({ hasText: '99.00' })
        .click();
}

test('dismissed profile checkout reuses its original order and recovery link', async ({
    page,
}, info) => {
    await signin(page, `profile-retry-${info.project.name}@example.test`);
    const orders = [];
    page.on('response', async (response) => {
        if (response.url().endsWith('/payments/checkout/') && response.status() === 200)
            orders.push((await response.json()).order_id);
    });
    await openPaidMembership(page);
    const submit = page.locator('#checkout-form button[type="submit"]');
    await submit.click();
    await expect(submit).toBeEnabled();
    await expect.poll(() => orders.length).toBe(1);
    await submit.click();
    await expect(submit).toBeEnabled();
    expect(orders).toHaveLength(1);
    await expect(page.locator('#purchase-recovery a')).toBeVisible();
});

test('uncertain payment state stays with its item when a buyer opens another checkout', async ({
    page,
}, info) => {
    await signin(page, `profile-switch-${info.project.name}@example.test`);
    await page.route('**/payments/verify/', (route) =>
        route.fulfill({
            status: 503,
            contentType: 'application/json',
            body: JSON.stringify({ error: 'Confirmation unavailable.' }),
        }),
    );
    await openPaidMembership(page);
    await page.evaluate(() => {
        window.failConfirmation = true;
    });
    await page.locator('#checkout-form button[type="submit"]').click();
    await expect(page.locator('#purchase-recovery a')).toBeVisible();
    const original = await page.locator('#purchase-recovery a').getAttribute('href');
    await page.getByRole('button', { name: 'Close checkout' }).click();
    await page.locator('#tab-btn-products').click();
    const productId = fixtures().products['Studio handbook'].id;
    await page
        .locator(`#tab-content-products button[onclick^="openProductCheckout(${productId},"]`)
        .click();
    await expect(page.locator('#checkout-form button[type="submit"]')).toBeEnabled();
    await expect(page.locator('#purchase-recovery')).toBeHidden();
    await page.getByRole('button', { name: 'Close checkout' }).click();
    await page.locator('#tab-btn-memberships').click();
    await page
        .locator('#tab-content-memberships button[onclick^="openCheckout"]')
        .filter({ hasText: '99.00' })
        .click();
    await expect(page.locator('#checkout-form button[type="submit"]')).toBeDisabled();
    await expect(page.locator('#purchase-recovery a')).toHaveAttribute('href', original);
});

test('profile checkout and sign-in dialogs contain focus and restore it on Escape', async ({
    page,
}) => {
    await page.goto('/creator/demo-creator/#memberships');
    const launcher = page
        .locator('#tab-content-memberships button[onclick^="openCheckout"]')
        .filter({ hasText: '99.00' });
    await launcher.click();
    const dialog = page.getByRole('dialog', { name: 'Checkout', exact: true });
    await expect(dialog).toBeVisible();
    const close = dialog.getByRole('button', { name: 'Close checkout' });
    await close.focus();
    await page.keyboard.press('Shift+Tab');
    await expect(dialog.locator('button[type="submit"]')).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(launcher).toBeFocused();
    await expect(page.locator('#checkout-modal')).toHaveAttribute('inert', '');
    await page
        .getByRole('button', { name: 'Verify your email for purchased memberships and files' })
        .click();
    const signinDialog = page.getByRole('dialog', { name: 'Sign In to Famscribe' });
    await expect(signinDialog).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(signinDialog).toBeHidden();
});

test('a delayed order stays with the checkout that started it', async ({ page }, info) => {
    await signin(page, `profile-delayed-${info.project.name}@example.test`);
    let release;
    const pending = new Promise((resolve) => {
        release = resolve;
    });
    const orders = [];
    await page.route('**/payments/checkout/', async (route) => {
        const response = await route.fetch();
        orders.push((await response.json()).order_id);
        await pending;
        await route.fulfill({ response });
    });
    await openPaidMembership(page);
    await page.evaluate(() => {
        window.paymentOpens = 0;
        const Original = window.Razorpay;
        window.Razorpay = class extends Original {
            open() {
                window.paymentOpens++;
                super.open();
            }
        };
    });
    await page.locator('#checkout-auto-renew').uncheck();
    await page.locator('#checkout-form button[type="submit"]').click();
    await expect.poll(() => orders.length).toBe(1);
    await page.getByRole('button', { name: 'Close checkout' }).click();
    await page
        .locator('#tab-content-memberships button')
        .filter({ hasText: 'Join for Free' })
        .click();
    const response = page.waitForResponse('**/payments/checkout/');
    release();
    await (await response).finished();
    await page.evaluate(() => new Promise(requestAnimationFrame));
    await expect(page.locator('#checkout-auto-renew')).toBeChecked();
    await expect(page.locator('#purchase-recovery')).toBeHidden();
    expect(await page.evaluate(() => window.paymentOpens)).toBe(0);
    await page.getByRole('button', { name: 'Close checkout' }).click();
    await page.locator('#tab-content-memberships button').filter({ hasText: '99.00' }).click();
    await expect(page.locator('#checkout-form button[type="submit"]')).toBeEnabled();
    await expect(page.locator('#checkout-auto-renew')).not.toBeChecked();
    await page.locator('#checkout-form button[type="submit"]').click();
    await expect.poll(() => page.evaluate(() => window.paymentOpens)).toBe(1);
    expect(orders).toHaveLength(1);
});

test('product pagination preserves the selected profile tab', async ({ page }, info) => {
    const fixture = fixtures();
    const username = fixture.bank_creators[info.project.name].username;
    execFileSync(
        process.env.E2E_PYTHON || '.venv/bin/python',
        [
            '-c',
            `
import django
django.setup()
from apps.accounts.models import Creator
from apps.common.demo import demo_directory
from apps.products.models import DigitalProduct
assert demo_directory().name.startswith('run-')
creator = Creator.objects.get(user__username='${username}')
for index in range(13):
    DigitalProduct.objects.get_or_create(creator=creator, title=f'Paging product {index}', defaults={'price_in_paise': 0, 'digital_file': 'sample/paging.pdf'})
`,
        ],
        {
            env: {
                ...process.env,
                DJANGO_SETTINGS_MODULE: 'famscribe_project.settings_demo',
                FAMSCRIBE_DEMO_ROOT: fixture.root,
            },
            stdio: 'pipe',
        },
    );
    await page.goto(`/creator/${username}/?products_page=2&tab=products`);
    await expect(page.locator('#tab-content-products')).toBeVisible();
    await expect(page.getByRole('navigation', { name: 'Profile pages' })).toHaveCount(0);
    await page
        .locator('#tab-content-products')
        .getByRole('link', { name: 'Previous', exact: true })
        .click();
    await expect(page.locator('#tab-content-products')).toBeVisible();
    await expect(page).toHaveURL(/products_page=1.*#products/);
});
