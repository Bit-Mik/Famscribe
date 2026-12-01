const assert = require('node:assert/strict');
const fs = require('node:fs');
const test = require('node:test');
const vm = require('node:vm');

function loadState(window, crypto = {}) {
    const context = vm.createContext({ window, crypto });
    vm.runInContext(fs.readFileSync('apps/common/static/common/js/core/state.js', 'utf8'), context);
    return window.FamscribeState;
}

test('drafts and idempotency keys survive blocked storage for the current page', () => {
    const window = {
        get sessionStorage() {
            throw new Error('Storage disabled');
        },
    };
    let sequence = 0;
    const { session, rememberRequestKey } = loadState(window, {
        randomUUID: () => 'request-' + ++sequence,
    });
    session.set('draft', 'A saved message');
    assert.equal(session.get('draft'), 'A saved message');
    assert.equal(rememberRequestKey('payment'), 'request-1');
    assert.equal(rememberRequestKey('payment'), 'request-1');
    session.remove('draft');
    session.remove('payment');
    assert.equal(session.get('draft'), null);
    assert.equal(rememberRequestKey('payment'), 'request-2');
});

test('only a recoverable request may be sent again', () => {
    const request = loadState({}).submission();
    assert.equal(request.start(), true);
    assert.equal(request.busy, true);
    assert.equal(request.start(), false);
    request.finish();
    assert.equal(request.start(), true);
    request.finish(true);
    assert.equal(request.submitted, true);
    assert.equal(request.busy, false);
    assert.equal(request.start(), false);
});
