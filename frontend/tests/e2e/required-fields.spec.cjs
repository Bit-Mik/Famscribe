const { test, expect } = require('@playwright/test');
const fs = require('node:fs');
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

async function login(page) {
    const credentials = fixtures().credentials.creator;
    await page.goto('/creator/dashboard/login/');
    await page.getByText('Use a password', { exact: true }).click();
    await page.getByLabel(/^Email or username:?$/).fill(credentials.username);
    await page.getByLabel(/^Password:?$/).fill(credentials.password);
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await expect(page).toHaveURL(/buyer-settings/);
}

async function warningInside(field) {
    await expect(field).toHaveAttribute('aria-invalid', 'true');
    const icon = field.locator('xpath=..').locator('[data-field-warning] svg');
    await expect(icon).toBeVisible();
    await expect(icon).toHaveCSS('stroke', 'rgb(239, 68, 68)');
    const bounds = await icon.boundingBox();
    const inputBounds = await field.boundingBox();
    expect(bounds.width).toBe(16);
    expect(bounds.height).toBe(16);
    expect(bounds.x).toBeGreaterThan(inputBounds.x);
    expect(bounds.x + bounds.width).toBeLessThanOrEqual(inputBounds.x + inputBounds.width);
    expect(Math.abs(bounds.y + 8 - inputBounds.y - inputBounds.height / 2)).toBeLessThan(1);
}

test('required account fields and email errors use inline warnings before any request', async ({
    page,
}) => {
    await page.goto('/creator/dashboard/login/');
    await page.getByText('Use a password', { exact: true }).click();
    const username = page.getByLabel(/^Email or username:?$/);
    const password = page.getByLabel(/^Password:?$/);
    let submissions = 0;
    page.on('request', (request) => {
        if (request.method() === 'POST') submissions++;
    });
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await warningInside(username);
    await warningInside(password);
    await expect(username).toBeFocused();
    expect(submissions).toBe(0);
    await username.fill('   ');
    await expect(username).toHaveAttribute('aria-invalid', 'true');
    await username.fill('sample-account');
    await expect(username).toHaveAttribute('aria-invalid', 'false');
    await page.getByText('Use an email link', { exact: true }).click();
    const email = page.getByLabel(/^Email:?$/);
    await email.fill('not-an-email');
    await page.getByRole('button', { name: 'Send sign-in link' }).click();
    await warningInside(email);
    await expect(page.getByText('Enter a valid email address.', { exact: true })).toBeVisible();
    expect(submissions).toBe(0);
    await email.fill('member@example.test');
    await expect(email).toHaveAttribute('aria-invalid', 'false');
});

test('product files prices and post content share warnings while optional uploads stay optional', async ({
    page,
}, info) => {
    await login(page);
    for (const [url, opener, id, names] of [
        [
            '/dashboard/products/',
            'Add Product',
            'product-form',
            ['digital_file', 'title', 'price_in_inr'],
        ],
        ['/dashboard/posts/', 'Add Post', 'post-form', ['title', 'body']],
        ['/dashboard/tiers/', 'Add Membership', 'membership-form', ['title', 'price_in_inr']],
    ]) {
        await page.goto(url);
        await page.getByRole('button', { name: opener, exact: true }).click();
        const form = page.locator(`#${id}`);
        await expect(page.locator(`#${id.replace('-form', '-modal')}`)).toHaveCSS(
            'transform',
            'matrix(1, 0, 0, 1, 0, 0)',
        );
        // The post submit button is outside its form; requestSubmit uses the same browser path.
        await form.evaluate((element) => element.requestSubmit());
        for (const name of names) await warningInside(form.locator(`[name="${name}"]`));
        for (const name of ['description', 'cover_image', 'media_file', 'preview_image']) {
            const optional = page.locator(`[name="${name}"]`);
            if (await optional.count())
                await expect(optional.first()).not.toHaveAttribute('aria-invalid', 'true');
        }
        if (id === 'product-form') {
            const price = form.locator('[name=price_in_inr]');
            await price.fill('0');
            await expect(price).toHaveAttribute('aria-invalid', 'false');
            await form.locator('[name=digital_file]').setInputFiles({
                name: 'sample.zip',
                mimeType: 'application/zip',
                buffer: Buffer.from('PK\x03\x04sample'),
            });
            await expect(form.locator('[name=digital_file]')).toHaveAttribute(
                'aria-invalid',
                'false',
            );
            await page.screenshot({
                path: `.local/visual-checks/required-product-${info.project.name}.png`,
            });
        }
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
            true,
        );
    }
});

test('membership editing validates price and retains previously uploaded product files', async ({
    page,
}) => {
    await login(page);
    await page.goto(`/dashboard/products/${fixtures().products['Studio handbook'].id}/edit/`);
    await expect(page.locator('[name=digital_file]')).not.toHaveAttribute('required', '');
    await page.goto(`/dashboard/memberships/${fixtures().tiers.Studio}/edit/`);
    const price = page.getByLabel('Price (₹)', { exact: true });
    expect(Number(await price.inputValue())).toBe(99);
    await price.fill('');
    await page.getByRole('button', { name: 'Save Changes', exact: true }).click();
    await warningInside(price);
    await price.fill('99');
    await page.getByRole('button', { name: 'Save Changes', exact: true }).click();
    await expect(page).toHaveURL(/\/dashboard\/tiers\/$/);
});

test('bank settings and support use shared warnings and preserve valid submissions', async ({
    page,
}, info) => {
    await login(page);
    await page.goto('/creator/dashboard/payouts/');
    await page.locator('[data-open-bank]').first().click();
    const bank = page.locator('#bank-details-dialog');
    await bank.getByRole('button', { name: 'Submit for review' }).click();
    for (const name of ['account_holder_name', 'account_number', 'ifsc_code'])
        await warningInside(bank.locator(`[name="${name}"]`));
    await expect(bank.getByLabel('Branch name (optional)')).not.toHaveAttribute(
        'aria-invalid',
        'true',
    );
    await bank.getByLabel('Bank name').fill('sample bank');
    await expect(bank.getByLabel('Bank name')).toHaveValue('SAMPLE BANK');
    await page.goto('/creator/dashboard/settings/');
    const slug = page.locator('#id_slug');
    await expect(slug).toHaveAttribute('required', '');
    await slug.fill('');
    await page.getByRole('button', { name: 'Save All Changes', exact: true }).click();
    await warningInside(slug);
    await page.goto('/support/');
    const subject = page.getByLabel('What do you need help with?', { exact: true });
    const message = page.getByLabel(/^Tell us what happened:?$/);
    await page.getByRole('button', { name: 'Send request' }).click();
    await warningInside(subject);
    await warningInside(message);
    await expect(page.getByLabel(/^Purchase reference \(optional\):?$/)).not.toHaveAttribute(
        'aria-invalid',
        'true',
    );
    await subject.fill(`Required fields ${info.project.name}`);
    await message.fill('My request now has all required details.');
    await page.getByRole('button', { name: 'Send request' }).click();
    await expect(page).toHaveURL(/\/support\/[a-f0-9-]+\/$/);
    await expect(
        page.getByText('My request now has all required details.', { exact: true }),
    ).toBeVisible();
});

test('dynamic forms validate external fields and required choices without sending AJAX', async ({
    page,
}) => {
    await page.goto('/');
    await page.evaluate(() => {
        const region = document.createElement('section');
        region.innerHTML = `<form id="dynamic-form" onsubmit="event.preventDefault(); this.dataset.sent='yes'">
            <label>Select a category <select name="category" required><option value="">Choose</option><option value="art">Art</option></select></label>
            <label><input name="consent" type="checkbox" required> I agree</label>
            <label><input name="choice" type="radio" value="a" required> Option A</label>
            <label><input name="choice" type="radio" value="b"> Option B</label>
            <input name="disabled" required disabled><input name="readonly" required readonly>
            <button>Submit sample</button></form>
            <label>External field <input name="external" form="dynamic-form" required></label>`;
        document.querySelector('main').prepend(region);
    });
    const form = page.locator('#dynamic-form');
    await expect(form).toHaveAttribute('novalidate', '');
    await form.getByRole('button', { name: 'Submit sample' }).click();
    await warningInside(form.locator('select'));
    await warningInside(page.getByLabel('External field'));
    await expect(form.locator('[name=consent]')).toHaveAttribute('aria-invalid', 'true');
    await expect(form.locator('[name=choice]').first()).toHaveAttribute('aria-invalid', 'true');
    await expect(form).not.toHaveAttribute('data-sent', 'yes');
    await expect(form.locator('[name=disabled]')).not.toHaveAttribute('aria-invalid', 'true');
    await expect(form.locator('[name=readonly]')).not.toHaveAttribute('aria-invalid', 'true');
    await form.locator('select').selectOption('art');
    await form.getByLabel('I agree', { exact: true }).check();
    await form.getByLabel('Option B', { exact: true }).check();
    await expect(form.locator('[name=choice]').first()).toHaveAttribute('aria-invalid', 'false');
    await page.getByLabel('External field').fill('Complete');
    await form.getByRole('button', { name: 'Submit sample' }).click();
    await expect(form).toHaveAttribute('data-sent', 'yes');
    await form.evaluate((element) => element.reset());
    await expect(form.locator('[data-field-warning]:visible')).toHaveCount(0);
});
