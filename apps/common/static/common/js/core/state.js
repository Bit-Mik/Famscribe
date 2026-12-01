(() => {
    if (window.FamscribeState) return;

    function browserStorage(name) {
        const memory = new Map();
        return {
            get(key) {
                if (memory.has(key)) return memory.get(key);
                try {
                    return window[name].getItem(key);
                } catch (_) {
                    return null;
                }
            },
            set(key, value) {
                memory.set(key, String(value));
                try {
                    window[name].setItem(key, value);
                } catch (_) {
                    // The current page can still reuse its draft or request key.
                }
            },
            remove(key) {
                memory.set(key, null);
                try {
                    window[name].removeItem(key);
                } catch (_) {
                    // Treat it as removed for the current page as well.
                }
            },
        };
    }

    const session = browserStorage('sessionStorage');

    function rememberRequestKey(key) {
        const requestKey = session.get(key) || crypto.randomUUID();
        session.set(key, requestKey);
        return requestKey;
    }

    function submission() {
        let phase = 'idle';
        return {
            get busy() {
                return phase === 'submitting';
            },
            get submitted() {
                return phase === 'submitted';
            },
            start() {
                if (phase !== 'idle') return false;
                phase = 'submitting';
                return true;
            },
            finish(submitted = false) {
                phase = submitted ? 'submitted' : 'idle';
            },
        };
    }

    window.FamscribeState = {
        local: browserStorage('localStorage'),
        session,
        rememberRequestKey,
        submission,
    };
})();
