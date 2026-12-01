const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
function setup(fetchResult = { success: true }, documentOptions = {}) {
    let options, listener, fetchOptions, fetchUrl;
    const context = {
        window: {},
        document: {
            currentScript: { dataset: { verificationUrl: '/api/v1/payments/verify/' } },
            ...documentOptions,
        },
        fetch: async (url, opts) => {
            fetchUrl = url;
            fetchOptions = opts;
            return { ok: true, json: async () => fetchResult };
        },
    };
    context.window.Razorpay = class {
        constructor(opts) {
            options = opts;
        }
        on(event, cb) {
            listener = cb;
        }
        open() {}
    };
    vm.createContext(context);
    vm.runInContext(fs.readFileSync('apps/common/static/common/js/core/api.js', 'utf8'), context);
    vm.runInContext(fs.readFileSync('apps/common/static/common/js/payments.js', 'utf8'), context);
    return {
        api: context.window.FamscribePayments,
        postJson: context.window.FamscribeApi.postJson,
        context,
        get options() {
            return options;
        },
        get listener() {
            return listener;
        },
        get fetchOptions() {
            return fetchOptions;
        },
        get fetchUrl() {
            return fetchUrl;
        },
    };
}
const order = { order_id: 'order_demo', razorpay_key_id: 'test', amount: 9900, currency: 'INR' };
test('free checkout does not open a payment screen', async () => {
    const s = setup();
    await s.api.pay({ is_free: true }, 'csrf');
    assert.equal(s.options, undefined);
});
test('captured payment is verified with CSRF before success', async () => {
    const s = setup();
    const result = s.api.pay(order, 'csrf', 'fan@example.com');
    await s.options.handler({
        razorpay_order_id: 'order_demo',
        razorpay_payment_id: 'pay_demo',
        razorpay_signature: 'sig',
    });
    assert.equal((await result).success, true);
    assert.equal(s.fetchUrl, '/api/v1/payments/verify/');
    assert.equal(s.fetchOptions.headers['X-CSRFToken'], 'csrf');
    assert.equal(s.options.prefill.email, 'fan@example.com');
});
test('pending capture is displayed and prevents a second charge', async () => {
    const s = setup({ success: false, pending: true, message: 'Capture is pending' });
    const result = s.api.pay(order, 'csrf');
    const rejected = assert.rejects(
        result,
        (e) => e.paymentSubmitted && e.message.includes('purchase history'),
    );
    await s.options.handler({ razorpay_order_id: 'order_demo' });
    await rejected;
});
test('uncertain callback carries the existing purchase recovery link', async () => {
    const s = setup({ success: false, pending: true, message: 'Capture is pending' });
    const result = s.api.pay({ ...order, status_url: '/payments/purchases/reference/' }, 'csrf');
    const rejected = assert.rejects(
        result,
        (e) => e.paymentSubmitted && e.statusUrl === '/payments/purchases/reference/',
    );
    await s.options.handler({});
    await rejected;
});
test('verification failure retains the payment-submitted state', async () => {
    const s = setup();
    s.context.fetch = async () => ({
        ok: false,
        json: async () => ({ error: 'Invalid signature' }),
    });
    const result = s.api.pay(order, 'csrf');
    const rejected = assert.rejects(
        result,
        (e) => e.paymentSubmitted && e.message.includes('Invalid signature'),
    );
    await s.options.handler({});
    await rejected;
});
test('checkout cancellation rejects without discarding draft', async () => {
    const s = setup();
    const result = s.api.pay(order, 'csrf');
    s.options.modal.ondismiss();
    await assert.rejects(result, /draft is saved/);
});
test('missing provider script reports a recoverable error', async () => {
    const s = setup();
    delete s.context.window.Razorpay;
    await assert.rejects(s.api.pay(order, 'csrf'), /could not load/);
});
test('a paid checkout waits for the deferred gateway to initialize', async () => {
    const events = new EventTarget();
    const s = setup(undefined, {
        readyState: 'loading',
        addEventListener: events.addEventListener.bind(events),
    });
    const gateway = s.context.window.Razorpay;
    delete s.context.window.Razorpay;
    const result = s.api.pay(order, 'csrf');
    assert.equal(s.options, undefined);

    s.context.window.Razorpay = gateway;
    events.dispatchEvent(new Event('DOMContentLoaded'));
    await new Promise(setImmediate);
    await s.options.handler({});
    assert.equal((await result).success, true);
});
test('failed checkout requires sign-in without authenticating submitted email', async () => {
    const s = setup();
    s.context.fetch = async () => ({
        ok: false,
        json: async () => ({ signin_required: true, error: 'Verify email' }),
    });
    await assert.rejects(
        s.postJson('/api/v1/payments/checkout/', { product_id: 1 }, 'csrf'),
        (e) => e.signinRequired,
    );
});
test('failed attempt can be retried inside provider checkout before dismissal', async () => {
    const s = setup();
    const result = s.api.pay(order, 'csrf');
    s.listener({ error: { description: 'Card declined' } });
    await s.options.handler({
        razorpay_order_id: 'order_demo',
        razorpay_payment_id: 'pay_retry',
        razorpay_signature: 'sig',
    });
    assert.equal((await result).success, true);
});
test('invalid server response reports an error instead of claiming success', async () => {
    const s = setup();
    s.context.fetch = async () => ({
        ok: true,
        json: async () => {
            throw Error('HTML response');
        },
    });
    await assert.rejects(
        s.postJson('/api/v1/payments/checkout/', {}, 'csrf'),
        /server could not complete/,
    );
});
