(() => {
    const container = document.getElementById('messages-container');
    const scrollArea = document.getElementById('chat-scroll-area');
    if (!container || !scrollArea) return;

    function scrollToLatest() {
        scrollArea.scrollTop = scrollArea.scrollHeight;
    }

    scrollToLatest();
    document.body.addEventListener('htmx:afterSwap', (event) => {
        if (event.detail.target === container) scrollToLatest();
    });

    const endpoint = container.dataset.chatUpdatesUrl;
    if (!endpoint) return;
    const delay = 4000;
    let timer;
    let request;
    let stopped = false;

    function latestId(items) {
        return items.lastElementChild?.dataset.messageId || '0';
    }

    function appendUpdates(html) {
        const items = container.querySelector('[data-chat-items]');
        const newest = BigInt(latestId(items));
        const fragment = document.createElement('template');
        fragment.innerHTML = html;
        const rows = [...fragment.content.querySelectorAll('[data-message-id]')].filter(
            (row) => BigInt(row.dataset.messageId) > newest,
        );
        if (!rows.length) return;
        const atBottom =
            scrollArea.scrollHeight - scrollArea.scrollTop - scrollArea.clientHeight < 32;
        items.querySelector('[data-chat-empty]')?.remove();
        items.append(...rows);
        if (atBottom) scrollToLatest();
    }

    function schedule(wait = delay) {
        clearTimeout(timer);
        if (!document.hidden && !request && !stopped) timer = setTimeout(poll, wait);
    }

    async function poll() {
        if (document.hidden) return;
        const url = new URL(endpoint, location.origin);
        url.searchParams.set('after', latestId(container.querySelector('[data-chat-items]')));
        request = new AbortController();
        try {
            const response = await window.FamscribeApi.request(url, { signal: request.signal });
            if (response.status === 403 || response.status === 404) stopped = true;
            if (response.status === 200) {
                const html = await response.text();
                if (!document.hidden && !request.signal.aborted) appendUpdates(html);
            }
        } catch (_) {
            // Leave the current messages visible through network failures.
        } finally {
            request = null;
            schedule();
        }
    }

    document.addEventListener('visibilitychange', () => {
        if (document.hidden) {
            clearTimeout(timer);
            request?.abort();
        } else {
            schedule(0);
        }
    });
    schedule();
})();
