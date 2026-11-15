(() => {
    const form = document.querySelector('[data-page-address-suggestion]');
    if (!form) return;
    const name = form.elements.name;
    const address = form.elements.page_address;
    const mode = form.elements.page_address_mode;
    let timer, controller;
    let resolvedName = name.value;

    async function suggest() {
        if (mode.value !== 'automatic') return;
        controller?.abort();
        controller = new AbortController();
        const sourceName = name.value;
        const url = new URL(form.dataset.pageAddressSuggestion, location.origin);
        url.searchParams.set('name', sourceName);
        try {
            const response = await fetch(url, { signal: controller.signal });
            if (!response.ok) return;
            const data = await response.json();
            if (mode.value === 'automatic' && name.value === sourceName && data.address) {
                address.value = data.address;
                address.dispatchEvent(new Event('change', { bubbles: true }));
                resolvedName = sourceName;
            }
        } catch (_) {
            // Submission can still allocate an address if this suggestion is unavailable.
        }
    }
    name.addEventListener('input', () => {
        clearTimeout(timer);
        controller?.abort();
        if (mode.value === 'automatic') timer = setTimeout(suggest, 300);
    });
    address.addEventListener('input', () => {
        mode.value = 'manual';
        clearTimeout(timer);
        controller?.abort();
    });
    form.querySelector('[data-suggest-address]').addEventListener('click', () => {
        mode.value = 'automatic';
        suggest();
    });
    form.addEventListener('submit', () => {
        if (mode.value === 'automatic' && resolvedName !== name.value) address.value = '';
    });
})();
