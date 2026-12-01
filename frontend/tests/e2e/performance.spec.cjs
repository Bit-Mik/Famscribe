const { test, expect } = require('@playwright/test');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs');

// One second of silent 64×36 VP8 video, so the browser fixture needs no encoder.
const clip =
    'GkXfo59ChoEBQveBAULygQRC84EIQoKEd2VibUKHgQJChYECGFOAZwH/////////EU2bdKtNu4tTq4QVSalmU6yBoU27i1OrhBZUrmtTrIHYTbuMU6uEElTDZ1OsggEl7AEAAAAAAABoAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAVSalmsirXsYMPQkBNgI1MYXZmNjMuMTYuMTAwV0GNTGF2ZjYzLjE2LjEwMESJiECPQAAAAAAAFlSua8iuAQAAAAAAAD/XgQFzxYiS5xHelhb9R5yBACK1nIN1bmSIgQCGhVZfVlA4g4EBI+ODhAvrwgDgkLCBQLqBJJqBAlWwhFW5gQESVMNn2HNzoGPAgGfImkWjh0VOQ09ERVJEh41MYXZmNjMuMTYuMTAwc3OyY8CLY8WIkucR3pYW/UdnyKFFo4dFTkNPREVSRIeUTGF2YzYzLjI0LjEwMCBsaWJ2cHgfQ7Z1QKbngQCjwYEAAIBQAwCdASpAACQAAEcIhYWIhYSIAgICdaoD+AIHCNVnmY830gD+/00S//xYV/FhX8WFf/FhX/z8zu3F/OYAo5aBAMgA0QEABRCsABgAGFgv9AAIjAAAo5aBAZAA0QEABRCsABgAGFgv9AAIjAAAo5aBAlgA0QEABRCsABgAGFgv9AAIjAAAo5aBAyAA0QEABRCsABgAGFgv9AAIjAAA';

const fixtures = () => JSON.parse(fs.readFileSync('.local/e2e-fixture.json', 'utf8'));

function inFixture(code, ...args) {
    return JSON.parse(
        execFileSync(
            process.env.E2E_PYTHON || '.venv/bin/python',
            [
                '-c',
                `import django, json, sys\ndjango.setup()\nfrom apps.common.demo import demo_directory, sample_cover\nassert demo_directory().name.startswith('run-')\n${code}`,
                ...args,
            ],
            {
                env: {
                    ...process.env,
                    DJANGO_SETTINGS_MODULE: 'famscribe_project.settings_demo',
                    FAMSCRIBE_DEMO_ROOT: fixtures().root,
                },
                encoding: 'utf8',
            },
        ),
    );
}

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

test('Explore and profile transfer video bytes only after Play', async ({ page }, info) => {
    const slug = `performance-video-${info.project.name}`;
    const mediaPath = inFixture(
        `
import base64
from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from apps.accounts.models import Creator
from apps.content.models import Post
creator = Creator.objects.create(user=User.objects.create_user(username=sys.argv[1]), slug=sys.argv[1])
post = Post.objects.create(creator=creator, title='Playback fixture', body='Performance test clip.')
post.video_poster.save('poster.webp', sample_cover('#625999'), save=False)
post.media_file.save('performance.webm', ContentFile(base64.b64decode(sys.argv[2])))
print(json.dumps(post.media_file.url))
`,
        slug,
        clip,
    );
    const session = await page.context().newCDPSession(page);
    await session.send('Network.enable');
    await session.send('Network.setCacheDisabled', { cacheDisabled: true });
    if (info.project.name === 'mobile') {
        await session.send('Emulation.setCPUThrottlingRate', { rate: 4 });
        await session.send('Network.emulateNetworkConditions', {
            offline: false,
            latency: 150,
            downloadThroughput: 200 * 1024,
            uploadThroughput: 96 * 1024,
        });
    }
    const isVideo = (url) => new URL(url).pathname === mediaPath;
    const requests = [];
    page.on('request', (request) => {
        if (isVideo(request.url())) requests.push(request);
    });

    await page.goto(`/?q=${slug}`);
    await page.getByRole('link', { name: /Open Playback fixture/ }).click();
    await expect(
        page.getByRole('dialog').getByRole('link', { name: 'Play video for Playback fixture' }),
    ).toBeVisible();
    await page.waitForLoadState('networkidle');
    expect(requests).toHaveLength(0);

    await page.goto(`/creator/${slug}/`);
    await expect(page.getByRole('link', { name: 'Play video for Playback fixture' })).toBeVisible();
    await page.waitForLoadState('networkidle');
    expect(requests).toHaveLength(0);

    const baseline = page.waitForResponse((response) => isVideo(response.url()));
    await page.evaluate(() => {
        const video = document.createElement('video');
        video.dataset.preloadControl = '';
        return new Promise((resolve, reject) => {
            video.addEventListener('loadedmetadata', resolve, { once: true });
            video.addEventListener('error', () => reject(new Error('Preload control failed.')), {
                once: true,
            });
            video.preload = 'metadata';
            video.src = document.querySelector('[data-play-video]').href;
            document.body.append(video);
        });
    });
    const baselineResponse = await baseline;
    expect(await baselineResponse.finished()).toBeNull();
    const { responseBodySize: baselineBytes } = await baselineResponse.request().sizes();
    await page.locator('video[data-preload-control]').evaluate((video) => video.remove());
    expect(baselineBytes).toBeGreaterThan(0);
    console.log(
        `${info.project.name} video bytes before Play: ${baselineBytes} with metadata preload, 0 with deferred loading`,
    );

    await page.getByRole('link', { name: 'Play video for Playback fixture' }).click();
    await expect
        .poll(() =>
            page.locator('[data-deferred-video] video').evaluate((video) => video.readyState),
        )
        .toBeGreaterThanOrEqual(3);
    await expect(page.locator('[data-deferred-video] video')).toBeVisible();

    await page.goto(`/?q=${slug}`);
    await page.getByRole('link', { name: /Open Playback fixture/ }).click();
    const player = page.getByRole('dialog').locator('[data-deferred-video]');
    await player.getByRole('link', { name: 'Play video for Playback fixture' }).click();
    await expect
        .poll(() => player.locator('video').evaluate((video) => video.readyState))
        .toBeGreaterThanOrEqual(3);
});

test('chat appends only new messages and pauses polling while hidden', async ({ page }, info) => {
    const login = fixtures().bank_creators[info.project.name];
    const threadId = inFixture(
        `
from apps.accounts.models import Creator
from apps.chat.models import ChatThread, ChatMessage
creator = Creator.objects.get(user__username=sys.argv[1])
thread = ChatThread.objects.create(creator=creator, buyer_email='performance-chat@example.test')
ChatMessage.objects.create(thread=thread, sender_type='buyer', body='Existing chat fixture')
print(json.dumps(thread.pk))
`,
        login.username,
    );
    await page.addInitScript(() => {
        Object.defineProperty(document, 'hidden', { get: () => Boolean(window.testChatHidden) });
    });
    await page.clock.install();
    await page.goto('/creator/dashboard/login/');
    await page.getByText('Use a password', { exact: true }).click();
    await page.getByLabel(/^Email or username:?$/).fill(login.username);
    await page.getByLabel(/^Password:?$/).fill(login.password);
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await expect(page).toHaveURL(/buyer-settings/);

    const requests = [];
    const isPoll = (url) => new URL(url).pathname === `/chat/thread/${threadId}/messages/`;
    page.on('request', (request) => {
        if (isPoll(request.url())) requests.push(new URL(request.url()));
    });
    await page.goto(`/dashboard/messages/${threadId}/`);
    await page.locator('[data-message-id]').evaluate((row) => {
        window.existingChatRow = row;
    });
    const idle = page.waitForResponse((response) => isPoll(response.url()));
    await page.clock.fastForward(4100);
    expect((await idle).status()).toBe(204);

    await page.evaluate(() => {
        window.testChatHidden = true;
        document.dispatchEvent(new Event('visibilitychange'));
    });
    await page.clock.fastForward(12000);
    expect(requests).toHaveLength(1);
    expect(requests[0].searchParams.get('after')).toMatch(/^[1-9]\d*$/);
    inFixture(
        `
from apps.chat.models import ChatMessage
ChatMessage.objects.create(thread_id=int(sys.argv[1]), sender_type='buyer', body='New chat fixture')
print(json.dumps(True))
`,
        String(threadId),
    );
    await page.evaluate(() => {
        window.testChatHidden = false;
        document.dispatchEvent(new Event('visibilitychange'));
    });
    await expect(page.getByText('New chat fixture', { exact: true })).toBeVisible();
    expect(
        await page
            .locator('[data-message-id]')
            .first()
            .evaluate((row) => row === window.existingChatRow),
    ).toBe(true);
});
