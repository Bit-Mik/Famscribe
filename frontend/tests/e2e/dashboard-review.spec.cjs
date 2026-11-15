const { test, expect } = require('@playwright/test');
const fs = require('node:fs');
const path = require('node:path');
const fixtures = () => JSON.parse(fs.readFileSync('.local/e2e-fixture.json', 'utf8'));

async function isolate(page, actor) {
    await page.setExtraHTTPHeaders({ 'X-Famscribe-Test-Actor': actor });
    await page.route('**/*', (route) => {
        const url = route.request().url();
        return url.startsWith('http://127.0.0.1:8091/') || url.startsWith('data:')
            ? route.continue()
            : route.abort();
    });
}
async function loginCreator(page, credentials) {
    await page.goto('/creator/dashboard/login/');
    await page.getByText('Use a password', { exact: true }).click();
    await page.getByLabel(/^Email or username:?$/).fill(credentials.username);
    await page.getByLabel(/^Password:?$/).fill(credentials.password);
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await expect(page).toHaveURL(/\/creator\/dashboard\/buyer-settings\/(?:#.*)?$/);
    await page.goto('/creator/dashboard/');
    await expect(page).toHaveURL(/\/creator\/dashboard\/$/);
}
async function screenshot(page, name, info) {
    if (info.project.name !== 'desktop') return;
    fs.mkdirSync('.local/visual-checks', { recursive: true });
    await page.screenshot({
        path: path.join('.local/visual-checks', `${name}.png`),
        animations: 'disabled',
    });
}

test.beforeEach(async ({ page }, info) => {
    await isolate(page, `${info.project.name}:${info.title}`);
});

test('bank popup submits pending details and operator review messages reach the creator', async ({
    page,
    browser,
}, info) => {
    await loginCreator(page, fixtures().bank_creators[info.project.name]);
    const dialog = page.getByRole('dialog', { name: 'Add bank details' });
    for (const name of ['Review bank details', '+ Link bank account →']) {
        await page.getByRole('button', { name, exact: true }).click();
        await expect(dialog).toBeVisible();
        await dialog.getByRole('button', { name: 'Cancel', exact: true }).click();
        await expect(dialog).not.toBeVisible();
    }
    await page.goto('/creator/dashboard/payouts/');
    const opener = page.getByRole('button', { name: 'Add Bank Account', exact: true });
    await opener.click();
    await expect(dialog).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(dialog).not.toBeVisible();
    await expect(opener).toBeFocused();
    await opener.click();
    await dialog.getByLabel('Account holder name').fill('Browser Review Creator');
    await dialog.getByLabel('Account number', { exact: true }).fill('invalid');
    await dialog.getByLabel('IFSC code').fill('HDFC0001234');
    await dialog.getByLabel('Bank name').fill('HDFC Bank');
    await dialog.getByLabel('Branch name').fill('Salt Lake');
    await dialog.getByLabel('Account type').selectOption('savings');
    const accountType = dialog.getByLabel('Account type');
    await expect(accountType).toHaveCSS('appearance', 'none');
    await expect(accountType).toHaveCSS('background-position', 'calc(100% - 14px) 50%');
    expect(
        await accountType.evaluate((element) => parseInt(getComputedStyle(element).paddingRight)),
    ).toBeGreaterThanOrEqual(40);
    // Disable browser constraints so the server's failed submission is exercised.
    await dialog.locator('form').evaluate((form) => {
        form.noValidate = true;
    });
    await dialog.getByRole('button', { name: 'Submit for review' }).click();
    await expect(dialog).toBeVisible();
    await expect(dialog.getByText('Enter a valid bank account number.')).toBeVisible();
    await expect(dialog.getByLabel('Account holder name')).toHaveValue('Browser Review Creator');
    await expect(dialog.getByLabel('Account number', { exact: true })).toHaveValue('invalid');
    await expect(dialog.getByLabel('Bank name')).toHaveValue('HDFC Bank');
    await expect(dialog.getByLabel('Account number', { exact: true })).toBeFocused();
    await dialog.getByLabel('Account number', { exact: true }).fill('123456789012');
    await dialog.getByRole('button', { name: 'Submit for review' }).click();
    const state = page.locator('[data-bank-review-state]');
    await expect(state).toContainText('Awaiting our review');
    await expect(page.getByRole('button', { name: /^Request Payout/ })).toBeDisabled();
    await expect(page.locator('body')).not.toContainText('123456789012');

    const context = await browser.newContext();
    const operator = await context.newPage();
    try {
        await isolate(operator, `reviewer-${info.project.name}`);
        await operator.goto('http://127.0.0.1:8091/admin/login/?next=/admin/accounts/bankaccount/');
        await operator.getByLabel('Username:').fill(fixtures().bank_operator.username);
        await operator.getByLabel('Password:').fill(fixtures().bank_operator.password);
        await operator.getByRole('button', { name: 'Log in', exact: true }).click();
        await operator
            .getByRole('link', {
                name: `${fixtures().bank_creators[info.project.name].username} (@${fixtures().bank_creators[info.project.name].username})`,
                exact: true,
            })
            .click();
        const reviewUrl = operator.url();
        await operator.locator('#id_review_status').selectOption('rejected');
        await operator
            .locator('#id_review_reason')
            .fill('Please correct the account holder name to match your bank records.');
        await operator.locator('input[name=_save]').click();
        await page.reload();
        await expect(state).toContainText('Bank details need changes');
        await expect(state).toContainText(
            'Please correct the account holder name to match your bank records.',
        );
        await page.getByRole('button', { name: 'Update Bank Details', exact: true }).click();
        const update = page.getByRole('dialog', { name: 'Update bank details' });
        await expect(update.getByLabel('Bank name')).toHaveValue('HDFC Bank');
        await expect(update.getByLabel('Branch name')).toHaveValue('Salt Lake');
        await expect(update.getByLabel('Account type')).toHaveValue('savings');
        await expect(update.getByLabel('Account number', { exact: true })).toHaveValue('');
        await update.getByLabel('Account holder name').fill('Corrected Browser Creator');
        await update.getByLabel('Account number', { exact: true }).fill('123456789012');
        await update.getByRole('button', { name: 'Submit for review' }).click();
        await expect(state).toContainText('Awaiting our review');
        await page.getByText('Previous review messages', { exact: true }).click();
        await expect(page.locator('details')).toContainText(
            'Please correct the account holder name',
        );
        await operator.goto(reviewUrl);
        await operator.locator('#id_review_status').selectOption('approved');
        await operator
            .locator('#id_review_reason')
            .fill('Your corrected bank details passed our review.');
        await operator.locator('input[name=_save]').click();
        await page.reload();
        await expect(state).toContainText('Bank details approved');
        await expect(state).toContainText('The separate bank check must finish');
        await expect(page.getByRole('button', { name: /^Request Payout/ })).toBeDisabled();
        await page.getByRole('button', { name: 'Update Bank Details', exact: true }).click();
        await screenshot(page, 'bank-review-dialog', info);
    } finally {
        await context.close();
    }
});

test('dark settings fields and Messaging card match the page appearance', async ({
    page,
}, info) => {
    await loginCreator(page, fixtures().credentials.creator);
    await page.goto('/creator/dashboard/settings/');
    await page.evaluate(() => {
        localStorage.setItem('famscribe-theme', 'dark');
        document.documentElement.classList.add('dark');
    });
    for (const selector of ['#id_chat_price_in_inr', '#close-account-password']) {
        const field = page.locator(selector);
        await expect(field).toHaveCSS('background-color', 'rgb(24, 24, 27)');
        await expect(field).toHaveCSS('color', 'rgb(244, 244, 245)');
        await expect(field).toHaveCSS('color-scheme', 'dark');
    }
    const basic = page.locator('#settings-form > div').first();
    const messaging = page.locator('[data-settings-messaging]');
    const originalPrice = await page.locator('#id_chat_price_in_inr').inputValue();
    try {
        for (const value of [10, 20, 30, 50, 100, 200, 500, 1000]) {
            await expect(messaging.locator(`[data-message-price="${value}"]`)).toBeVisible();
        }
        await messaging.locator('[data-message-price="100"]').click();
        await expect(page.locator('#id_chat_price_in_inr')).toHaveValue('100');
        await expect(messaging.locator('[data-message-price="100"]')).toHaveAttribute(
            'aria-pressed',
            'true',
        );
        await messaging.locator('[data-message-price="500"]').click();
        await expect(page.locator('#id_chat_price_in_inr')).toHaveValue(/^500(?:\.0+)?$/);
        await expect(messaging.locator('[data-message-price="100"]')).toHaveAttribute(
            'aria-pressed',
            'false',
        );
        await page.getByRole('button', { name: 'Save All Changes', exact: true }).click();
        await page.reload();
        await expect(page.locator('#id_chat_price_in_inr')).toHaveValue(/^500(?:\.0+)?$/);
        await expect(messaging.locator('[data-message-price="500"]')).toHaveAttribute(
            'aria-pressed',
            'true',
        );
        for (const property of ['backgroundColor', 'borderColor', 'borderRadius']) {
            const expected = await basic.evaluate(
                (element, prop) => getComputedStyle(element)[prop],
                property,
            );
            expect(
                await messaging.evaluate(
                    (element, prop) => getComputedStyle(element)[prop],
                    property,
                ),
            ).toBe(expected);
        }
        await messaging.scrollIntoViewIfNeeded();
        await screenshot(page, 'settings-dark-messaging', info);
        await page.locator('#close-account-password').scrollIntoViewIfNeeded();
        await screenshot(page, 'settings-dark-closure', info);
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
            true,
        );
    } finally {
        await page.locator('#id_chat_price_in_inr').fill(originalPrice);
        await page.getByRole('button', { name: 'Save All Changes', exact: true }).click();
    }
});

test('active member information fits its card on desktop and mobile', async ({ page }, info) => {
    await loginCreator(page, fixtures().credentials.creator);
    for (const width of [1390, 894, 390]) {
        await page.setViewportSize({ width, height: 876 });
        const card = page.locator('[data-active-member-card]');
        await expect(card.getByText('Active membership value', { exact: true })).toBeVisible();
        await expect(card.getByRole('link', { name: 'Memberships →', exact: true })).toBeVisible();
        expect(await card.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBe(
            true,
        );
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
            true,
        );
        await card.scrollIntoViewIfNeeded();
        await screenshot(page, `active-members-${width}`, info);
    }
});

test('identity arrow has right padding and dashboard breadcrumb follows the current page', async ({
    page,
}, info) => {
    await loginCreator(page, fixtures().credentials.creator);
    for (const [url, label] of [
        ['/dashboard/posts/', 'Posts & content'],
        ['/creator/dashboard/settings/', 'Settings'],
        ['/creator/dashboard/payouts/', 'Payouts'],
        ['/creator/dashboard/kyc-onboarding/', 'Identity verification'],
    ]) {
        await page.goto(url);
        await expect(page.locator('[data-dashboard-context]')).toHaveText(label);
    }
    for (const [width, height] of [
        [894, 876],
        [390, 844],
    ]) {
        await page.setViewportSize({ width, height });
        const select = page.getByLabel('Document Type');
        const arrow = page.locator('[data-select-arrow]');
        const fieldBox = await select.boundingBox();
        const arrowBox = await arrow.boundingBox();
        expect(fieldBox.x + fieldBox.width - arrowBox.x - arrowBox.width).toBeGreaterThanOrEqual(
            15,
        );
        expect(
            Math.abs(fieldBox.y + fieldBox.height / 2 - arrowBox.y - arrowBox.height / 2),
        ).toBeLessThan(1);
        expect(
            await select.evaluate((element) => parseInt(getComputedStyle(element).paddingRight)),
        ).toBeGreaterThanOrEqual(48);
        await select.selectOption('passport');
        await expect(select).toHaveValue('passport');
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
            true,
        );
        await screenshot(page, `identity-arrow-${width}`, info);
    }
});
