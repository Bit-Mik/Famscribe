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
    const credentials = fixtures().bank_creators[info.project.name];
    await page.goto('/creator/dashboard/login/');
    await page.getByText('Use a password', { exact: true }).click();
    await page.getByLabel(/^Email or username:?$/).fill(credentials.username);
    await page.getByLabel(/^Password:?$/).fill(credentials.password);
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await expect(page).toHaveURL(/buyer-settings/);
});

test('publishing modals contain keyboard focus, close with Escape and restore their launcher', async ({
    page,
}) => {
    for (const [url, launch, name, field] of [
        ['/dashboard/posts/', 'Add Post', 'Create New Post', 'Post Title'],
        ['/dashboard/tiers/', 'Add Membership', 'Create New Membership', 'Title'],
    ]) {
        await page.goto(url);
        const launcher = page.getByRole('button', { name: launch, exact: true });
        await launcher.click();
        const modal = page.getByRole('dialog', { name, exact: true });
        await expect(modal.getByLabel(field, { exact: true })).toBeFocused();
        const close = modal.getByRole('button', { name: /^Close / });
        await close.focus();
        await page.keyboard.press('Shift+Tab');
        await expect(modal.getByRole('button', { name: /^Publish / })).toBeFocused();
        await page.keyboard.press('Tab');
        await expect(close).toBeFocused();
        await page.keyboard.press('Escape');
        await expect(modal).toBeHidden();
        await expect(launcher).toBeFocused();
    }
});

test('rejected post saves keep the draft open and PDF attachments never render as images', async ({
    page,
}, info) => {
    await page.goto('/dashboard/posts/');
    await page.getByRole('button', { name: 'Add Post', exact: true }).click();
    const form = page.locator('#post-form');
    const title = `Audit PDF ${info.project.name}`;
    await form.getByLabel('Post Title').fill(title);
    await form.getByLabel('Body Content').fill('Keep this post draft.');
    const file = page.locator('#file-upload');
    await file.setInputFiles({
        name: 'bad.pdf',
        mimeType: 'application/pdf',
        buffer: Buffer.from('invalid'),
    });
    const response = page.waitForResponse(
        (r) => r.url().endsWith('/dashboard/posts/') && r.request().method() === 'POST',
    );
    // Exercise server rejection even when a client bypasses field checks.
    await form.evaluate((element) => HTMLFormElement.prototype.submit.call(element));
    await response;
    await expect(page.getByRole('dialog', { name: 'Create New Post' })).toBeVisible();
    await expect(form.getByLabel('Post Title')).toHaveValue(title);
    await expect(form.getByLabel('Body Content')).toHaveValue('Keep this post draft.');
    await expect(file).toHaveAttribute('aria-invalid', 'true');
    await file.setInputFiles({
        name: 'guide.pdf',
        mimeType: 'application/pdf',
        buffer: Buffer.from('%PDF-1.7\ncontent'),
    });
    await expect(page.locator('#attachment-preview')).toContainText('guide.pdf');
    await page.getByRole('button', { name: 'Publish Post', exact: true }).click();
    const card = page
        .locator('div.p-4.border')
        .filter({ has: page.getByRole('heading', { name: title, exact: true }) });
    await expect(card.getByRole('link', { name: 'View attachment' })).toBeVisible();
    await expect(card.locator('img')).toHaveCount(0);
    await card.getByRole('link', { name: 'Edit', exact: true }).click();
    await expect(page.getByRole('link', { name: 'View current attachment' })).toBeVisible();
});

test('rejected memberships retain price, description and benefits beside field warnings', async ({
    page,
}) => {
    await page.goto('/dashboard/tiers/');
    await page.getByRole('button', { name: 'Add Membership', exact: true }).click();
    const form = page.locator('#membership-form');
    await form.getByLabel('Title', { exact: true }).fill('Retained membership');
    await form.getByLabel('Price (₹)', { exact: true }).fill('9');
    await form.getByLabel('Description', { exact: true }).fill('Retain the description.');
    await form.getByLabel('Benefits (one per line)', { exact: true }).fill('Retain the benefits.');
    const response = page.waitForResponse(
        (r) => r.url().endsWith('/dashboard/tiers/') && r.request().method() === 'POST',
    );
    await form.evaluate((element) => HTMLFormElement.prototype.submit.call(element));
    await response;
    await expect(page.getByRole('dialog', { name: 'Create New Membership' })).toBeVisible();
    await expect(form.getByLabel('Title', { exact: true })).toHaveValue('Retained membership');
    await expect(form.getByLabel('Price (₹)', { exact: true })).toHaveValue('9');
    await expect(form.getByLabel('Price (₹)', { exact: true })).toHaveAttribute(
        'aria-invalid',
        'true',
    );
    await expect(form.getByLabel('Description')).toHaveValue('Retain the description.');
    await expect(form.getByLabel('Benefits (one per line)')).toHaveValue('Retain the benefits.');
});

async function sampleImage(page) {
    const encoded = await page.evaluate(() => {
        const canvas = document.createElement('canvas');
        canvas.width = 1000;
        canvas.height = 500;
        const context = canvas.getContext('2d');
        context.fillStyle = '#805ad5';
        context.fillRect(0, 0, 500, 500);
        context.fillStyle = '#152a41';
        context.fillRect(500, 0, 500, 500);
        return canvas.toDataURL('image/png').split(',')[1];
    });
    return { name: 'profile.png', mimeType: 'image/png', buffer: Buffer.from(encoded, 'base64') };
}

test('profile image tools support keyboard cropping, cancellation and narrow screens', async ({
    page,
}, info) => {
    await page.setViewportSize({ width: 320, height: 700 });
    await page.goto('/creator/dashboard/settings/');
    const image = await sampleImage(page);
    const picker = page.getByRole('button', { name: 'Upload new profile picture' });
    async function chooseWithKeyboard() {
        await picker.focus();
        const chooser = page.waitForEvent('filechooser');
        await page.keyboard.press('Enter');
        await (await chooser).setFiles(image);
    }
    await chooseWithKeyboard();
    const dialog = page.getByRole('dialog', { name: 'Crop Image' });
    const apply = dialog.getByRole('button', { name: 'Apply Crop' });
    await expect(apply).toBeEnabled();
    await dialog.getByRole('button', { name: 'Close image cropper' }).focus();
    await page.keyboard.press('Shift+Tab');
    await expect(apply).toBeFocused();
    await page.keyboard.press('Escape');
    await expect(dialog).toBeHidden();
    await expect(picker).toBeFocused();
    expect(await page.locator('#id_profile_picture').evaluate((input) => input.files.length)).toBe(
        0,
    );
    await chooseWithKeyboard();
    await expect(apply).toBeEnabled();
    const canvas = dialog.locator('.cropper-canvas');
    const before = await canvas.boundingBox();
    await dialog.getByRole('group', { name: 'Image crop preview' }).focus();
    await page.keyboard.press('+');
    await expect.poll(async () => (await canvas.boundingBox()).width).toBeGreaterThan(before.width);
    const zoomed = await canvas.boundingBox();
    await page.keyboard.press('ArrowRight');
    await expect.poll(async () => (await canvas.boundingBox()).x).toBeGreaterThan(zoomed.x);
    await page.screenshot({ path: info.outputPath('cropper-320.png'), animations: 'disabled' });
    await apply.click();
    await expect(dialog).toBeHidden();
    expect(await page.locator('#id_profile_picture').evaluate((input) => input.files[0].type)).toBe(
        'image/jpeg',
    );
    await page.locator('#id_banner_image').setInputFiles(image);
    await expect(apply).toBeEnabled();
    await apply.click();
    await page.getByRole('button', { name: 'Save All Changes' }).click();
    for (const name of ['Adjust profile picture', 'Adjust banner image']) {
        const adjust = page.getByRole('button', { name });
        await expect(adjust).toBeVisible();
        const box = await adjust.boundingBox();
        expect(box.x + box.width).toBeLessThanOrEqual(320);
        await adjust.click();
        await expect(apply).toBeEnabled();
        await page.keyboard.press('Escape');
        await expect(adjust).toBeFocused();
    }
    await page.screenshot({ path: info.outputPath('image-tools-320.png'), fullPage: true });
});

test('unreadable profile images and crop failures allow a valid replacement', async ({ page }) => {
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    await page.goto('/creator/dashboard/settings/');
    const input = page.locator('#id_profile_picture');
    await input.setInputFiles({
        name: 'bad.svg',
        mimeType: 'image/svg+xml',
        buffer: Buffer.from('<svg/>'),
    });
    await expect(input).toHaveAttribute('aria-invalid', 'true');
    await expect(page.getByText('Choose a supported file format.', { exact: true })).toBeVisible();
    await input.setInputFiles({
        name: 'bad.png',
        mimeType: 'image/png',
        buffer: Buffer.from('not an image'),
    });
    await expect(page.getByText(/This image could not be read/)).toBeVisible();
    const dialog = page.getByRole('dialog', { name: 'Crop Image' });
    await expect(dialog).toBeHidden();
    const image = await sampleImage(page);
    await input.setInputFiles(image);
    const apply = dialog.getByRole('button', { name: 'Apply Crop' });
    await expect(apply).toBeEnabled();
    await page.evaluate(() => {
        window.originalToBlob = HTMLCanvasElement.prototype.toBlob;
        HTMLCanvasElement.prototype.toBlob = function (callback) {
            callback(null);
        };
    });
    await apply.click();
    await expect(dialog).toBeHidden();
    await expect(page.getByText(/The crop could not be saved/)).toBeVisible();
    await page.evaluate(() => {
        HTMLCanvasElement.prototype.toBlob = window.originalToBlob;
    });
    await input.setInputFiles(image);
    await expect(apply).toBeEnabled();
    await apply.click();
    await expect(dialog).toBeHidden();
    await expect(input).toHaveAttribute('aria-invalid', 'false');
    await expect(page.locator('#preview-avatar')).toBeVisible();
    expect(errors).toEqual([]);
});
