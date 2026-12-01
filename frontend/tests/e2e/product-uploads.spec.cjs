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

async function login(page, credentials) {
    await page.goto('/creator/dashboard/login/');
    await page.getByText('Use a password', { exact: true }).click();
    await page.getByLabel(/^Email or username:?$/).fill(credentials.username);
    await page.getByLabel(/^Password:?$/).fill(credentials.password);
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await expect(page).toHaveURL(/buyer-settings/);
    await page.goto('/dashboard/products/');
}

async function drop(page, zone, file) {
    const transfer = await page.evaluateHandle(
        ({ name, mimeType, bytes }) => {
            const transfer = new DataTransfer();
            transfer.items.add(new File([new Uint8Array(bytes)], name, { type: mimeType }));
            return transfer;
        },
        { name: file.name, mimeType: file.mimeType, bytes: [...file.buffer] },
    );
    await zone.dispatchEvent('dragover', { dataTransfer: transfer });
    await expect(zone).toHaveClass(/is-dragging/);
    await zone.dispatchEvent('drop', { dataTransfer: transfer });
    await expect(zone).not.toHaveClass(/is-dragging/);
    await transfer.dispose();
}

async function warning(field) {
    await expect(field).toHaveAttribute('aria-invalid', 'true');
    const icon = field.locator('xpath=..').locator('[data-field-warning] svg');
    await expect(icon).toBeVisible();
    // Layout measurements must wait for the containing modal's scale animation.
    await expect.poll(async () => (await icon.boundingBox()).width).toBeCloseTo(16, 1);
    const box = await icon.boundingBox();
    const input = await field.boundingBox();
    expect(box.width).toBeCloseTo(16, 1);
    expect(box.height).toBeCloseTo(16, 1);
    expect(box.x).toBeGreaterThan(input.x);
    expect(box.x + box.width).toBeLessThanOrEqual(input.x + input.width);
}

function samples() {
    const wav = Buffer.alloc(48);
    wav.write('RIFF');
    wav.writeUInt32LE(40, 4);
    wav.write('WAVEfmt ', 8);
    wav.writeUInt32LE(16, 16);
    wav.writeUInt16LE(1, 20);
    wav.writeUInt16LE(1, 22);
    wav.writeUInt32LE(8000, 24);
    wav.writeUInt32LE(16000, 28);
    wav.writeUInt16LE(2, 32);
    wav.writeUInt16LE(16, 34);
    wav.write('data', 36);
    wav.writeUInt32LE(4, 40);
    return [
        {
            name: 'image.PNG',
            mimeType: 'image/png',
            buffer: Buffer.from(
                'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=',
                'base64',
            ),
        },
        {
            name: 'guide.pdf',
            mimeType: 'application/pdf',
            buffer: Buffer.from('%PDF-1.7\ncreator guide'),
        },
        {
            name: 'bundle.zip',
            mimeType: 'application/zip',
            buffer: fs.readFileSync(
                path.join(
                    fixtures().root,
                    'private',
                    fixtures().products['Starter resources'].file,
                ),
            ),
        },
        {
            name: 'video.mp4',
            mimeType: 'video/mp4',
            buffer: Buffer.from('000000186674797069736f6d0000000069736f6d6d703432', 'hex'),
        },
        { name: 'sound.wav', mimeType: 'audio/wav', buffer: wav },
        {
            name: 'logo.svg',
            mimeType: 'image/svg+xml',
            buffer: Buffer.from(
                '<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0L10 10"/></svg>',
            ),
        },
    ];
}

test('product uploads support real empty-state drop and block invalid fields before requests', async ({
    page,
}, info) => {
    await login(page, fixtures().bank_creators[info.project.name]);
    let submissions = 0;
    page.on('request', (request) => {
        if (request.method() === 'POST' && request.url().includes('/dashboard/products/'))
            submissions++;
    });
    await drop(page, page.locator('[data-upload-launch]'), samples()[2]);
    const form = page.locator('#product-form');
    await expect(page.getByRole('dialog')).toBeVisible();
    const file = form.locator('[name=digital_file]');
    await expect(file).toHaveAttribute('aria-invalid', 'false');
    await expect(form.locator('[data-upload-selection]').first()).toContainText('bundle.zip');
    await form.getByLabel('Product Title').fill(`Drop product ${info.project.name}`);
    const price = form.getByLabel('Price (₹)', { exact: true });
    await expect(price).toHaveAttribute('type', 'text');
    await expect(price).toHaveAttribute('inputmode', 'decimal');
    for (const value of ['9', '-1', '10.001', '1000000', 'abc', '']) {
        await price.fill(value);
        await warning(price);
        await expect(form.getByRole('button', { name: 'Create Product' })).toBeDisabled();
    }
    await price.fill('10');
    await expect(form.getByRole('button', { name: 'Create Product' })).toBeEnabled();
    for (const invalid of [
        { name: 'bad.wav', mimeType: 'audio/wav', buffer: Buffer.from('not audio') },
        { name: 'app.exe', mimeType: 'application/octet-stream', buffer: Buffer.from('MZ') },
        { name: 'bad.svg', mimeType: 'image/svg+xml', buffer: Buffer.from('<html/>') },
        { name: 'empty.zip', mimeType: 'application/zip', buffer: Buffer.alloc(0) },
    ]) {
        await drop(page, file.locator('xpath=ancestor::*[@data-upload-control]'), invalid);
        await warning(file);
        await expect(form.getByRole('button', { name: 'Create Product' })).toBeDisabled();
    }
    fs.mkdirSync('.local/visual-checks', { recursive: true });
    await page.screenshot({
        path: `.local/visual-checks/product-upload-errors-${info.project.name}.png`,
    });
    await drop(page, file.locator('xpath=ancestor::*[@data-upload-control]'), samples()[4]);
    await expect(file).toHaveAttribute('aria-invalid', 'false');
    await expect(form.getByRole('button', { name: 'Create Product' })).toBeEnabled();
    expect(submissions).toBe(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
        true,
    );
    const zone = form.locator('[data-upload-control]').first();
    const box = await zone.boundingBox();
    expect(box.x + box.width).toBeLessThanOrEqual(await page.evaluate(() => innerWidth));
    await page.screenshot({
        path: `.local/visual-checks/product-upload-ready-${info.project.name}.png`,
    });
    await page.getByRole('button', { name: 'Close product form' }).click();
    const chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: 'Upload your first digital product' }).click();
    await (await chooser).setFiles(samples()[1]);
    await expect(file).toHaveAttribute('aria-invalid', 'false');
});

test('Add Product waits for upload setup after navigation', async ({ page }, info) => {
    await login(page, fixtures().bank_creators[info.project.name]);
    let releaseScript;
    const scriptReady = new Promise((resolve) => {
        releaseScript = resolve;
    });
    await page.route(
        '**/static/common/js/product_uploads.js',
        async (route) => {
            await scriptReady;
            await route.continue();
        },
        { times: 1 },
    );

    const add = page.getByRole('button', { name: 'Add Product', exact: true });
    try {
        await page.reload({ waitUntil: 'commit' });
        await expect(add).toBeDisabled();
    } finally {
        releaseScript();
    }
    await add.click();
    await expect(page.getByRole('dialog', { name: 'New Digital Product' })).toBeVisible();
});

test('product uploads create each supported media category and edit without replacing saved files', async ({
    page,
}, info) => {
    test.setTimeout(60000);
    await login(page, fixtures().bank_creators[info.project.name]);
    for (const sample of samples()) {
        await page.getByRole('button', { name: 'Add Product', exact: true }).click();
        const form = page.locator('#product-form');
        const title = `${sample.name} product ${info.project.name}`;
        await form.getByLabel('Product Title').fill(title);
        await form.getByLabel('Price (₹)', { exact: true }).fill('10');
        await form.locator('[name=digital_file]').setInputFiles(sample);
        await expect(form.locator('[name=digital_file]')).toHaveAttribute('aria-invalid', 'false');
        await expect(form.getByRole('button', { name: 'Create Product' })).toBeEnabled();
        await form.getByRole('button', { name: 'Create Product' }).click();
        await expect(page.getByRole('dialog')).not.toBeVisible();
        const card = page
            .locator('div.group')
            .filter({ has: page.getByRole('heading', { name: title, exact: true }) });
        await expect(card).toBeVisible();
        if (sample.name === 'logo.svg') {
            await card.getByRole('link', { name: 'Edit', exact: true }).click();
            await page.waitForURL(/\/dashboard\/products\/\d+\/edit\/$/);
            await expect(page.locator('[data-product-form]')).toHaveAttribute(
                'data-validation-form',
                '',
            );
            await expect(page.locator('[name=digital_file]')).not.toHaveAttribute('required', '');
            await page.getByLabel('Price (₹)', { exact: true }).fill('0');
            await expect(page.getByLabel('Price (₹)', { exact: true })).toHaveValue('0');
            await page.getByRole('button', { name: 'Save Changes', exact: true }).click();
            await expect(page).toHaveURL(/\/dashboard\/products\/$/);
            await expect(card).toContainText('FREE');
        }
    }
});

test('product upload server validation stays at the field and preserves the draft file', async ({
    page,
}, info) => {
    await login(page, fixtures().credentials.creator);
    await page.getByRole('button', { name: 'Add Product', exact: true }).click();
    const form = page.locator('#product-form');
    const title = form.getByLabel('Product Title');
    const file = form.locator('[name=digital_file]');
    await title.fill('Studio handbook');
    await form.getByLabel('Description').fill('Keep this draft description.');
    await form.getByLabel('Price (₹)', { exact: true }).fill('49');
    await file.setInputFiles(samples()[2]);
    await expect(file).toHaveAttribute('aria-invalid', 'false');
    // The server remains authoritative even after client validation succeeds.
    await page.route('**/dashboard/products/', async (route) => {
        if (route.request().method() !== 'POST') return route.continue();
        await route.fulfill({
            status: 400,
            contentType: 'application/json',
            body: JSON.stringify({
                success: false,
                errors: { title: ['Please choose another product title.'] },
            }),
        });
        await page.unroute('**/dashboard/products/');
    });
    await form.getByRole('button', { name: 'Create Product' }).click();
    await warning(title);
    await expect(form.getByText('Please choose another product title.')).toBeVisible();
    await expect(form.getByRole('button', { name: 'Create Product' })).toBeDisabled();
    await expect(form.getByLabel('Description')).toHaveValue('Keep this draft description.');
    expect(await file.evaluate((field) => field.files[0].name)).toBe('bundle.zip');
    await title.fill(`Retained draft ${info.project.name}`);
    await expect(form.getByRole('button', { name: 'Create Product' })).toBeEnabled();
    await form.getByRole('button', { name: 'Create Product' }).click();
    await expect(page.getByRole('dialog')).not.toBeVisible();
    await expect(
        page.getByRole('heading', { name: `Retained draft ${info.project.name}`, exact: true }),
    ).toBeVisible();
});
