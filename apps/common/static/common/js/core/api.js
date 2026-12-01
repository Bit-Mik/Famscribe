(() => {
    if (window.FamscribeApi) return;

    async function request(url, options = {}) {
        try {
            return await fetch(url, { credentials: 'same-origin', ...options });
        } catch (error) {
            if (error.name === 'AbortError') throw error;
            throw new Error('The request could not reach Famscribe. Please try again shortly.');
        }
    }

    async function readJson(response) {
        let data;
        try {
            data = await response.json();
            if (!data || typeof data !== 'object' || Array.isArray(data)) throw new TypeError();
        } catch (_) {
            throw new Error(
                'The server could not complete this request. Please try again shortly.',
            );
        }
        if (!response.ok) {
            const error = new Error(data.error || 'This request could not be completed.');
            error.status = response.status;
            error.code = data.code;
            error.payload = data;
            error.signinRequired = !!data.signin_required;
            throw error;
        }
        return data;
    }

    async function requestJson(url, options) {
        return readJson(await request(url, options));
    }

    function postJson(url, payload, csrf, options = {}) {
        return requestJson(url, {
            ...options,
            method: 'POST',
            headers: {
                ...options.headers,
                'Content-Type': 'application/json',
                'X-CSRFToken': csrf,
            },
            body: JSON.stringify(payload),
        });
    }

    window.FamscribeApi = { request, readJson, requestJson, postJson };
})();
