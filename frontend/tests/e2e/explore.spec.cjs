const { test, expect } = require('@playwright/test');
const fs = require('node:fs');
const { execFileSync } = require('node:child_process');

// Add discovery fixtures only to the browser harness's disposable database.
test.beforeAll(() => {
    const fixture = JSON.parse(fs.readFileSync('.local/e2e-fixture.json', 'utf8'));
    execFileSync(
        process.env.E2E_PYTHON || '.venv/bin/python',
        [
            '-c',
            `
import django
django.setup()
from apps.accounts.models import Creator
from apps.content.models import Post
from apps.common.demo import demo_directory, sample_cover
assert demo_directory().name.startswith('run-')
creator = Creator.objects.get(slug='demo-creator')
for index in range(9):
    post, created = Post.objects.get_or_create(creator=creator, title=f'Explore photo {index}', defaults={'body': 'A quiet moment from the studio.\\nShared with everyone.'})
    if created:
        post.media_file.save(f'explore-{index}.webp', sample_cover(['#6b8176', '#927b6b', '#77718c'][index % 3]))
Post.objects.get_or_create(creator=creator, title='Explore notebook', defaults={'body': 'Small ideas become wonderful things. <script>window.exploreUnsafe = true</script>'})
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
});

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

test('explore opens public posts, navigates previews and restores keyboard focus', async ({
    page,
}) => {
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    await page.goto('/?q=demo-creator');
    const first = page.locator('[data-post-preview]').first();
    await first.focus();
    await page.keyboard.press('Enter');
    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible();
    await expect(dialog.getByRole('heading', { name: 'Explore notebook' })).toBeVisible();
    await expect(dialog.getByRole('button', { name: 'Previous post' })).toBeDisabled();
    expect(await page.evaluate(() => window.exploreUnsafe)).toBeUndefined();
    await dialog.getByRole('button', { name: 'Next post' }).click();
    await expect(
        dialog.getByRole('heading', { name: 'Explore photo 8', exact: true }),
    ).toBeVisible();
    await expect
        .poll(() =>
            dialog
                .locator('.explore-preview-media img')
                .evaluate((image) => image.complete && image.naturalWidth > 0),
        )
        .toBe(true);
    await page.keyboard.press('ArrowLeft');
    await expect(dialog.getByRole('heading', { name: 'Explore notebook' })).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(dialog).not.toBeVisible();
    await expect(first).toBeFocused();
    await first.click();
    await dialog.getByRole('button', { name: 'Close post preview' }).click();
    await expect(dialog).not.toBeVisible();
    expect(await page.evaluate(() => document.body.style.overflow)).toBe('');
    expect(errors).toEqual([]);
});

test('explore search, media filters, empty state and creator navigation work', async ({ page }) => {
    await page.goto('/');
    await page.getByRole('searchbox', { name: 'Search creators and posts' }).fill('Explore photo');
    await page.getByRole('button', { name: 'Search', exact: true }).click();
    await expect(page.locator('[data-post-preview]')).toHaveCount(9);
    await page
        .getByRole('navigation', { name: 'Explore filters' })
        .getByRole('link', { name: 'Photos', exact: true })
        .click();
    await expect(page.getByRole('searchbox')).toHaveValue('Explore photo');
    await expect(page.locator('[data-post-preview]')).toHaveCount(9);
    await page
        .getByRole('navigation', { name: 'Explore filters' })
        .getByRole('link', { name: 'Notes', exact: true })
        .click();
    await expect(page.getByText('Nothing here just yet')).toBeVisible();
    await page.getByRole('link', { name: 'Explore all posts' }).click();
    await expect(page.getByRole('searchbox')).toHaveValue('');
    await page
        .getByRole('navigation', { name: 'Explore filters' })
        .getByRole('link', { name: 'Creators', exact: true })
        .click();
    await page.locator('.explore-creator-card').filter({ hasText: 'Demo Creator' }).click();
    await expect(page).toHaveURL(/\/creator\/demo-creator\/$/);
});

test('explore grid fits light and dark screens and keeps three columns', async ({ page }, info) => {
    // Publishing flows create other public posts in the shared disposable database.
    await page.goto('/?q=demo-creator');
    await expect(page.locator('[data-post-preview]')).toHaveCount(11);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
        true,
    );
    const tiles = page.locator('.explore-tile');
    const first = await tiles.nth(0).boundingBox();
    const second = await tiles.nth(1).boundingBox();
    const tall = await tiles.nth(2).boundingBox();
    expect(Math.abs(first.width - first.height)).toBeLessThan(1);
    expect(second.x).toBeGreaterThan(first.x + first.width);
    expect(tall.height).toBeGreaterThan(first.height * 1.9);
    await page.screenshot({ path: info.outputPath('explore-light.png'), fullPage: true });
    await page.getByRole('button', { name: 'Toggle dark mode' }).click();
    await expect(page.locator('html')).toHaveClass(/dark/);
    await tiles.first().click();
    const dialog = page.getByRole('dialog');
    const rect = await dialog.boundingBox();
    expect(rect.x).toBeGreaterThanOrEqual(0);
    expect(rect.x + rect.width).toBeLessThanOrEqual(page.viewportSize().width);
    await page.screenshot({ path: info.outputPath('explore-preview-dark.png') });
    await page.keyboard.press('Escape');
    await page.screenshot({ path: info.outputPath('explore-dark.png'), fullPage: true });
    await expect(page.locator('body')).not.toContainText(
        'This sample post is available only to active Studio members.',
    );
});
