const { test, expect } = require('@playwright/test');
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const fixturePath = path.resolve('.local/e2e-fixture.json');
const fixtures = () => JSON.parse(fs.readFileSync(fixturePath, 'utf8'));

const checkoutMock = `window.Razorpay = class {
    constructor(options) { this.options = options; }
    on() {}
    open() {
        window.lastCheckout = this.options;
        if (window.checkoutMode === 'dismiss') return this.options.modal.ondismiss();
        if (window.checkoutMode === 'lost') return;
        window.completeFixturePayment(this.options.order_id, window.checkoutMode === 'pending').then(result => this.options.handler(result));
    }
};`;

test.beforeEach(async ({ page }, info) => {
    await page.setExtraHTTPHeaders({
        'X-Famscribe-Test-Actor': `${info.project.name}:${info.title}`,
    });
    await page.exposeFunction('completeFixturePayment', (order, pending) => {
        const payment = (pending ? 'authorized_' : 'pay_') + order;
        return {
            razorpay_order_id: order,
            razorpay_payment_id: payment,
            razorpay_signature: crypto
                .createHmac('sha256', 'browser-only-no-provider-secret')
                .update(`${order}|${payment}`)
                .digest('hex'),
        };
    });
    await page.route('**/*', async (route) => {
        const url = route.request().url();
        if (url === 'https://checkout.razorpay.com/v1/checkout.js') {
            await route.fulfill({ contentType: 'application/javascript', body: checkoutMock });
        } else if (url.startsWith('http://127.0.0.1:8091/') || url.startsWith('data:')) {
            await route.continue();
        } else {
            await route.abort();
        }
    });
    page.on('dialog', (dialog) => dialog.accept());
});

async function emailedLink(email, pattern, previousLink) {
    let link;
    await expect
        .poll(() => {
            const folder = fixtures().emails;
            const files = fs
                .readdirSync(folder)
                .map((name) => path.join(folder, name))
                .sort((a, b) => fs.statSync(b).mtimeMs - fs.statSync(a).mtimeMs);
            for (const file of files) {
                const text = fs.readFileSync(file, 'utf8');
                if (text.includes(`To: ${email}`)) {
                    const matches = [...text.matchAll(/http:\/\/127\.0\.0\.1:8091\/[^\s<>]+/g)];
                    link = matches
                        .map((match) => match[0])
                        .find((url) => url.includes(pattern) && url !== previousLink);
                    if (link) return true;
                }
            }
            return false;
        })
        .toBe(true);
    return link;
}

async function buyerSignIn(page, email, next = '/creator/demo-creator/') {
    await page.goto(`/creator/auth/sign-in/?next=${encodeURIComponent(next)}`);
    await page.getByText('Use an email link', { exact: true }).click();
    await page.getByLabel(/^Email:?$/).fill(email);
    await page.getByRole('button', { name: 'Send sign-in link' }).click();
    await expect(page.getByText('Check your email for the sign-in link.')).toBeVisible();
    await page.goto(await emailedLink(email, 'magic-link/verify/'));
    await expect(page).toHaveURL(
        new RegExp(next.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '(?:#.*)?$'),
    );
}

async function buy(page, kind, title, mode = 'capture') {
    await page.goto('/creator/demo-creator/');
    await page.locator(`#tab-btn-${kind}`).click();
    const section = page.locator(`#tab-content-${kind}`);
    const card = section
        .locator('div.group')
        .filter({ has: page.getByRole('heading', { name: title, exact: true }) });
    await card.getByRole('button').click();
    await expect(page.locator('#checkout-email')).not.toHaveValue('');
    await expect(page.locator('#checkout-email')).toHaveAttribute('type', 'hidden');
    await page.evaluate((value) => {
        window.checkoutMode = value;
    }, mode);
    await page.locator('#checkout-form button[type=submit]').click();
}

test('public responses and protected media do not disclose gated content', async ({ page }) => {
    await page.goto('/creator/demo-creator/');
    await expect(
        page.getByText('Explore the sample profile, join the free community', { exact: false }),
    ).toBeVisible();
    await page.getByRole('button', { name: 'Memberships', exact: true }).click();
    const cover = page.locator('#tab-content-memberships img[alt="Studio Cover"]');
    await expect(cover).toHaveAttribute('loading', 'lazy');
    await cover.scrollIntoViewIfNeeded();
    await expect
        .poll(() => cover.evaluate((image) => image.complete && image.naturalWidth > 0))
        .toBe(true);
    await expect(page.locator('body')).not.toContainText(
        'This sample post is available only to active Studio members.',
    );
    const response = await page.request.get(
        '/media/' + fixtures().products['Studio handbook'].file,
    );
    expect(response.status()).toBe(404);
    const checkout = await page.request.post('/payments/checkout/', {
        data: { tier_id: fixtures().tiers.Studio },
    });
    expect([401, 403]).toContain(checkout.status());
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
        true,
    );
});

test('locked-post button stays inside its panel at the reported viewport and on mobile', async ({
    page,
}, info) => {
    for (const [width, height] of [
        [894, 876],
        [390, 844],
    ]) {
        await page.setViewportSize({ width, height });
        await page.goto('/creator/demo-creator/');
        const panel = page.locator('[data-locked-post]').first();
        const button = panel.getByRole('button', { name: 'Unlock for ₹99.00' });
        await button.scrollIntoViewIfNeeded();
        const panelBox = await panel.boundingBox();
        const buttonBox = await button.boundingBox();
        expect(buttonBox.height).toBeGreaterThanOrEqual(40);
        expect(buttonBox.y + buttonBox.height).toBeLessThanOrEqual(
            panelBox.y + panelBox.height - 20,
        );
        expect(
            await button.evaluate((element) => {
                const rect = element.getBoundingClientRect();
                return element.contains(
                    document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2),
                );
            }),
        ).toBe(true);
        if (info.project.name === 'desktop') {
            fs.mkdirSync('.local/visual-checks', { recursive: true });
            await page.screenshot({ path: `.local/visual-checks/unlock-${width}.png` });
        }
    }
});

test('member sets up creator page and publishes a download and post', async ({ page }, info) => {
    const username = `author-${info.project.name}`;
    const email = `${username}@example.test`;
    await buyerSignIn(page, email, '/creator/dashboard/buyer-settings/');
    await page.goto('/creator/account/start-creating/');
    await page.getByLabel('Your name', { exact: true }).fill('Browser Artist');
    await page.getByLabel('Your page address', { exact: true }).fill(username);
    await page
        .getByLabel('About your work', { exact: true })
        .fill('Free resources and behind-the-scenes posts.');
    await page.getByRole('checkbox', { name: 'I want to publish content on Famscribe' }).check();
    await page.getByRole('button', { name: 'Create my page' }).click();
    await expect(page).toHaveURL(/\/creator\/dashboard\/$/);
    await expect(page.getByRole('heading', { name: 'Set up your creator page' })).toBeVisible();
    await page.goto('/dashboard/products/');
    await page.getByRole('button', { name: 'Add Product' }).click();
    const form = page.locator('#product-form');
    await form.locator('[name=title]').fill('Browser starter download');
    await form.locator('[name=description]').fill('A free file published through the browser.');
    await form.locator('[name=price_in_inr]').fill('0');
    const archive = path.join(
        fixtures().root,
        'private',
        fixtures().products['Starter resources'].file,
    );
    await form.locator('[name=digital_file]').setInputFiles(archive);
    await page.getByRole('button', { name: 'Create Product', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'Browser starter download' })).toBeVisible();
    await page.goto('/dashboard/posts/');
    await page.getByRole('button', { name: 'Add Post' }).click();
    await page.locator('#post-form [name=title]').fill('Browser first post');
    await page
        .locator('#post-form [name=body]')
        .fill('Published from the browser regression flow.');
    await page.getByRole('button', { name: 'Publish Post' }).click();
    await expect(page.getByText('Browser first post', { exact: true })).toBeVisible();
    await page.goto(`/creator/${username}/`);
    await expect(
        page.getByText('Published from the browser regression flow.', { exact: true }),
    ).toBeVisible();
});

test('verified buyer downloads a free file and completes free membership checkout', async ({
    page,
}, info) => {
    await buyerSignIn(page, `free-${info.project.name}@example.test`);
    await page.locator('#tab-btn-products').click();
    const card = page
        .locator('#tab-content-products div.group')
        .filter({ has: page.getByRole('heading', { name: 'Starter resources', exact: true }) });
    const downloaded = page.waitForEvent('download');
    await card.getByRole('link', { name: /Download/ }).click();
    expect(await (await downloaded).failure()).toBeNull();
    await buy(page, 'memberships', 'Community');
    await expect(page.locator('#checkout-modal')).toHaveClass(/translate-y-full/);
    await page.goto('/creator/dashboard/buyer-settings/');
    await page.locator('[data-target=memberships]').click();
    await expect(page.getByRole('heading', { name: 'Community' })).toBeVisible();
    await expect(page.locator('#tab-memberships')).toContainText('Active');
});

test('paid capture grants gated posts, renewal queues access and end-access revokes it', async ({
    page,
}, info) => {
    await buyerSignIn(page, `paid-${info.project.name}@example.test`);
    await buy(page, 'memberships', 'Studio');
    await expect(page.locator('#checkout-modal')).toHaveClass(/translate-y-full/);
    await page.goto('/creator/demo-creator/');
    await expect(
        page.getByText('This sample post is available only to active Studio members.'),
    ).toBeVisible();
    await buy(page, 'memberships', 'Studio');
    await expect(page.locator('#checkout-modal')).toHaveClass(/translate-y-full/);
    await page.goto('/creator/dashboard/buyer-settings/');
    await page.locator('[data-target=memberships]').click();
    await expect(page.locator('#tab-memberships')).toContainText('Upcoming');
    await page.getByRole('button', { name: 'End access' }).first().click();
    await page.goto('/creator/demo-creator/');
    await expect(page.locator('body')).not.toContainText(
        'This sample post is available only to active Studio members.',
    );
});

test('paid chat preserves a dismissed draft and delivers once after capture', async ({
    page,
}, info) => {
    await buyerSignIn(
        page,
        `chat-${info.project.name}@example.test`,
        '/creator/demo-creator/chat/',
    );
    const body = page.locator('#buyer-chat-form [name=body]');
    await body.fill(`Hello from ${info.project.name}`);
    await page.evaluate(() => {
        window.checkoutMode = 'dismiss';
    });
    await page.locator('#buyer-chat-form button').click();
    await expect(page.locator('#chat-error')).toContainText('Your draft is saved');
    await page.reload();
    await expect(body).toHaveValue(`Hello from ${info.project.name}`);
    await page.evaluate(() => {
        window.checkoutMode = 'capture';
    });
    await page.locator('#buyer-chat-form button').click();
    await expect(page.locator('#messages-container')).toContainText(
        `Hello from ${info.project.name}`,
    );
    await expect(body).toHaveValue('');
    await page.reload();
    await expect(
        page
            .locator('#messages-container')
            .getByText(`Hello from ${info.project.name}`, { exact: true }),
    ).toHaveCount(1);
});

test('checkout cancellation uses a notification without blocking the saved checkout', async ({
    page,
}, info) => {
    await buyerSignIn(page, `notice-${info.project.name}@example.test`);
    let dialogs = 0;
    page.on('dialog', () => dialogs++);
    await buy(page, 'products', 'Studio handbook', 'dismiss');
    const notice = page.locator('#notification-region [role=alert]');
    await expect(notice).toContainText('Payment cancelled. Your draft is saved.');
    await expect(page.locator('#checkout-form button[type=submit]')).toBeEnabled();
    expect(dialogs).toBe(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
        true,
    );
    const bounds = await notice.boundingBox();
    expect(bounds.x + bounds.width).toBeLessThanOrEqual(await page.evaluate(() => innerWidth));
    await page.screenshot({
        path: `.local/visual-checks/checkout-notification-${info.project.name}.png`,
    });
    await notice.getByRole('button', { name: 'Dismiss notification' }).click();
    await expect(notice).toHaveCount(0);
    await page.evaluate(() => {
        window.checkoutMode = 'capture';
    });
    await page.locator('#checkout-form button[type=submit]').click();
    await expect(page.locator('#checkout-modal')).toHaveClass(/translate-y-full/);
});

test('notifications render errors as text and can be dismissed in both themes', async ({
    page,
}) => {
    await page.goto('/');
    for (const theme of ['light', 'dark']) {
        await page.evaluate((theme) => {
            document.documentElement.classList.toggle('dark', theme === 'dark');
            window.FamscribeNotifications.show('<img src=x onerror=alert(1)> Upload failed.');
        }, theme);
        const notice = page.locator('#notification-region [role=alert]');
        await expect(notice).toHaveText('<img src=x onerror=alert(1)> Upload failed.');
        await expect(notice.locator('img')).toHaveCount(0);
        await expect(notice).toHaveCSS(
            'background-color',
            theme === 'dark' ? 'rgb(24, 24, 27)' : 'rgb(255, 255, 255)',
        );
        await notice.getByRole('button', { name: 'Dismiss notification' }).click();
        await expect(notice).toHaveCount(0);
    }
    await page.evaluate(() => {
        for (const message of ['First', 'Second', 'Third', 'Fourth'])
            window.FamscribeNotifications.show(message);
    });
    await expect(page.locator('#notification-region .notification')).toHaveCount(3);
    await expect(page.locator('#notification-region')).not.toContainText('First');
});

test('buyer recovers a lost checkout callback through the existing purchase', async ({
    page,
}, info) => {
    await buyerSignIn(page, `recovery-${info.project.name}@example.test`);
    const initiated = page.waitForResponse(
        (response) =>
            response.url().endsWith('/payments/checkout/') &&
            response.request().method() === 'POST',
    );
    await buy(page, 'products', 'Studio handbook', 'lost');
    const checkout = await (await initiated).json();
    await page.goto(checkout.status_url);
    await expect(page.getByRole('heading', { name: 'Awaiting confirmation' })).toBeVisible();
    await page.getByRole('button', { name: 'Check payment status' }).click();
    await expect(page.getByRole('heading', { name: 'Confirmed', exact: true })).toBeVisible();
    await expect(page.getByRole('link', { name: 'Download your purchase' })).toBeVisible();
    await page.getByRole('button', { name: 'Check payment status' }).click();
    await page.goto('/creator/dashboard/buyer-settings/#transactions');
    await expect(page.getByRole('link', { name: 'Studio handbook', exact: true })).toHaveCount(1);
});

test('pending capture links to purchase status and signed capture unlocks it', async ({
    page,
}, info) => {
    await buyerSignIn(page, `pending-${info.project.name}@example.test`);
    const initiated = page.waitForResponse(
        (response) =>
            response.url().endsWith('/payments/checkout/') &&
            response.request().method() === 'POST',
    );
    await buy(page, 'memberships', 'Studio', 'pending');
    const checkout = await (await initiated).json();
    await page.getByRole('link', { name: 'Check this purchase' }).click();
    await expect(page.getByRole('heading', { name: 'Awaiting confirmation' })).toBeVisible();
    await page.getByRole('button', { name: 'Check payment status' }).click();
    await expect(page.getByRole('status')).toContainText('Capture is still unconfirmed');
    const event = JSON.stringify({
        event: 'payment.captured',
        payload: {
            payment: {
                entity: {
                    id: 'pay_' + checkout.order_id,
                    order_id: checkout.order_id,
                    amount: checkout.amount,
                    currency: 'INR',
                    status: 'captured',
                    amount_refunded: 0,
                    created_at: Math.floor(Date.now() / 1000),
                },
            },
        },
    });
    const headers = {
        'Content-Type': 'application/json',
        'X-Razorpay-Event-Id': `browser-${checkout.order_id}`,
        'X-Razorpay-Signature': crypto
            .createHmac('sha256', 'browser-only-no-provider-webhook')
            .update(event)
            .digest('hex'),
    };
    for (let duplicate = 0; duplicate < 2; duplicate++) {
        expect(
            (
                await page.request.post('/payments/webhook/razorpay/', { data: event, headers })
            ).status(),
        ).toBe(200);
    }
    await page.reload();
    await expect(page.getByRole('heading', { name: 'Confirmed', exact: true })).toBeVisible();
    await page.getByRole('link', { name: 'Open the creator page' }).click();
    await expect(
        page.getByText('This sample post is available only to active Studio members.'),
    ).toBeVisible();
});

test('creator setup requires extra details and ordinary sign-in remains member first', async ({
    page,
}, info) => {
    await buyerSignIn(
        page,
        `setup-check-${info.project.name}@example.test`,
        '/creator/dashboard/buyer-settings/',
    );
    await page.goto('/creator/account/start-creating/');
    await page.getByLabel('Your name', { exact: true }).fill('Setup Artist');
    await page.getByLabel('Your page address', { exact: true }).fill('admin');
    await page.getByLabel('About your work', { exact: true }).fill('My sample creative work.');
    await page.getByRole('checkbox', { name: 'I want to publish content on Famscribe' }).check();
    await page.getByRole('button', { name: 'Create my page' }).click();
    await expect(page.getByText('This page address is reserved.')).toBeVisible();
    await expect(page.getByLabel('Your name', { exact: true })).toHaveValue('Setup Artist');
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
        true,
    );
});

test('email account becomes creator only after setup and signs in again as member', async ({
    page,
}, info) => {
    const email = `email-author-${info.project.name}@example.test`;
    await page.goto('/creator/auth/sign-in/');
    await page.getByText('Use an email link', { exact: true }).click();
    await page.getByLabel(/^Email:?$/).fill(email);
    await page.getByRole('button', { name: 'Send sign-in link' }).click();
    await expect(page.getByText('Check your email for the sign-in link.')).toBeVisible();
    const firstLink = await emailedLink(email, 'magic-link/verify/');
    await page.goto(firstLink);
    await expect(page).toHaveURL(/\/creator\/dashboard\/buyer-settings\/(?:#.*)?$/);
    await page.goto('/creator/account/start-creating/');
    await page.getByLabel('Your name', { exact: true }).fill('Email Artist');
    await page
        .getByLabel('Your page address', { exact: true })
        .fill(`email-artist-${info.project.name}`);
    await page.getByLabel('About your work', { exact: true }).fill('I share my art.');
    await page.getByRole('checkbox', { name: 'I want to publish content on Famscribe' }).check();
    await page.getByRole('button', { name: 'Create my page' }).click();
    await expect(page).toHaveURL(/\/creator\/dashboard\/$/);
    await page.context().clearCookies();
    await page.goto('/creator/dashboard/login/');
    await page.getByText('Use an email link', { exact: true }).click();
    await page.getByLabel(/^Email:?$/).fill(email);
    await page.getByRole('button', { name: 'Send sign-in link' }).click();
    await page.goto(await emailedLink(email, 'magic-link/verify/', firstLink));
    await expect(page).toHaveURL(/\/creator\/dashboard\/buyer-settings\/(?:#.*)?$/);
    await page.getByRole('button', { name: 'Open navigation menu' }).click();
    await page.getByRole('button', { name: 'Creator', exact: true }).click();
    await expect(page).toHaveURL(/\/creator\/dashboard\/$/);
});

test('Google member adds creator details and closes only its creator account', async ({
    page,
}, info) => {
    const email = `browser-google-${info.project.name}@example.test`;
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
    await expect(page).toHaveURL(/\/creator\/dashboard\/buyer-settings\/(?:#.*)?$/);
    await page.goto('/creator/account/start-creating/');
    await page.getByLabel('Your name', { exact: true }).fill('Google Artist');
    await page
        .getByLabel('Your page address', { exact: true })
        .fill(`google-artist-${info.project.name}`);
    await page.getByLabel('About your work', { exact: true }).fill('I share my process.');
    await page.getByRole('checkbox', { name: 'I want to publish content on Famscribe' }).check();
    await page.getByRole('button', { name: 'Create my page' }).click();
    await page.goto('/creator/dashboard/settings/');
    await expect(page.getByLabel('Confirm your email', { exact: false })).toBeVisible();
    await page.getByLabel('Confirm your email', { exact: false }).fill(email);
    await page.getByRole('button', { name: 'Close account', exact: true }).click();
    await expect(page.getByText(/Your creator account is closed/)).toBeVisible();
});

test('shareable post leads through membership checkout back to protected content', async ({
    page,
}, info) => {
    const postId = fixtures().posts['Inside the studio'];
    const postUrl = `/creator/demo-creator/posts/${postId}/`;
    await page.goto(postUrl);
    await expect(
        page.getByRole('heading', { name: 'Inside the studio', exact: true }),
    ).toBeVisible();
    await expect(
        page.getByText('A look at the process behind the next studio release.'),
    ).toBeVisible();
    await expect(page.locator('body')).not.toContainText(
        'This sample post is available only to active Studio members.',
    );
    await page.getByRole('link', { name: /View membership/ }).click();
    await expect(page).toHaveURL(
        new RegExp(`/memberships/${fixtures().tiers.Studio}/\\?post=${postId}$`),
    );
    await expect(page.getByText('for 30 days · wallet auto-renew is optional')).toBeVisible();
    await page.getByRole('link', { name: 'Sign in to join' }).click();
    const email = `offer-member-${info.project.name}@example.test`;
    await page.getByText('Use an email link', { exact: true }).click();
    await page.getByLabel(/^Email:?$/).fill(email);
    await page.getByRole('button', { name: 'Send sign-in link' }).click();
    await page.goto(await emailedLink(email, 'magic-link/verify/'));
    await expect(page.getByRole('button', { name: 'Join for ₹99.00' })).toBeVisible();
    await page.getByRole('button', { name: 'Join for ₹99.00' }).click();
    await expect(page).toHaveURL(new RegExp(`/posts/${postId}/$`));
    await expect(
        page.getByText('This sample post is available only to active Studio members.', {
            exact: true,
        }),
    ).toBeVisible();
    await page.reload();
    await expect(
        page.getByText('This sample post is available only to active Studio members.', {
            exact: true,
        }),
    ).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
        true,
    );
    if (info.project.name === 'desktop')
        await page.screenshot({ path: '.local/visual-checks/post-unlocked.png', fullPage: true });
});

test('dismissed membership checkout retries the original order and supports private help', async ({
    page,
}, info) => {
    await buyerSignIn(
        page,
        `offer-support-${info.project.name}@example.test`,
        `/creator/demo-creator/memberships/${fixtures().tiers.Studio}/`,
    );
    const orders = [];
    page.on('response', async (response) => {
        if (response.url().endsWith('/payments/checkout/') && response.status() === 200)
            orders.push((await response.json()).order_id);
    });
    await page.evaluate(() => {
        window.checkoutMode = 'dismiss';
    });
    await page.getByRole('button', { name: 'Join for ₹99.00' }).click();
    await expect(page.getByRole('status').last()).toContainText('Payment cancelled');
    await expect(page.getByRole('button', { name: 'Join for ₹99.00' })).toBeEnabled();
    await expect.poll(() => orders.length).toBe(1);
    await page.evaluate(() => {
        window.checkoutMode = 'lost';
    });
    await page.getByRole('button', { name: 'Join for ₹99.00' }).click();
    await expect(page.getByRole('button', { name: 'Checking your purchase…' })).toBeDisabled();
    await page.getByRole('link', { name: 'Check this purchase' }).click();
    expect(orders.length).toBe(1);
    await expect(page.getByRole('heading', { name: 'Awaiting confirmation' })).toBeVisible();
    await page.getByRole('link', { name: 'Get help with this purchase' }).click();
    await expect(page.getByLabel(/^Purchase reference \(optional\):?$/)).not.toHaveValue('');
    await page
        .getByLabel('What do you need help with?', { exact: true })
        .fill('Please check my membership');
    await page
        .getByLabel(/^Tell us what happened:?$/)
        .fill('My browser closed before confirmation.');
    await page.getByRole('button', { name: 'Send request' }).click();
    await expect(page.getByRole('heading', { name: 'Please check my membership' })).toBeVisible();
    await expect(
        page.getByText('My browser closed before confirmation.', { exact: true }),
    ).toBeVisible();
    await expect(page.getByRole('link', { name: 'Open linked purchase' })).toBeVisible();
    await page.context().clearCookies();
    await page.reload();
    await expect(page).toHaveURL(/auth\/sign-in/);
});
