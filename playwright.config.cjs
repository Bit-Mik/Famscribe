const { defineConfig, devices } = require('@playwright/test');
module.exports = defineConfig({
    testDir:
        process.env.FAMSCRIBE_E2E_AUTH0 === '1' ? './frontend/tests/auth0' : './frontend/tests/e2e',
    fullyParallel: false,
    workers: 1,
    retries: 0,
    timeout: 30000,
    reporter: [['list'], ['html', { open: 'never' }]],
    use: {
        baseURL: 'http://127.0.0.1:8091',
        trace: 'retain-on-failure',
        screenshot: 'only-on-failure',
    },
    projects: [
        { name: 'desktop', use: { ...devices['Desktop Chrome'] } },
        { name: 'mobile', use: { ...devices['iPhone 13'], defaultBrowserType: 'chromium' } },
    ],
    webServer: {
        command: `${process.env.E2E_PYTHON || '.venv/bin/python'} scripts/e2e_server.py`,
        url: 'http://127.0.0.1:8091/health/ready/',
        reuseExistingServer: false,
        timeout: 60000,
    },
});
