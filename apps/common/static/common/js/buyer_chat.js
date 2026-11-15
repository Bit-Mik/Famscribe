(() => {
    const form = document.getElementById('buyer-chat-form');
    if (!form || form.dataset.attached) return;
    form.dataset.attached = 'true';
    const draftKey = 'famscribe-draft:' + location.pathname;
    const body = form.elements.body;
    const keyName = draftKey + ':payment-key';
    if (form.elements.request_key) {
        try {
            form.elements.request_key.value =
                sessionStorage.getItem(keyName) || crypto.randomUUID();
            sessionStorage.setItem(keyName, form.elements.request_key.value);
        } catch (_) {
            form.elements.request_key.value = crypto.randomUUID();
        }
    }
    try {
        body.value = sessionStorage.getItem(draftKey) || '';
    } catch (_) {}
    body.addEventListener('input', () => {
        try {
            sessionStorage.setItem(draftKey, body.value);
        } catch (_) {}
    });
    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        const button = form.querySelector('button[type=submit]');
        const errorBox = document.getElementById('chat-error');
        button.disabled = true;
        errorBox.textContent = '';
        let submitted = false;
        try {
            const response = await fetch(form.action, {
                method: 'POST',
                body: new FormData(form),
                credentials: 'same-origin',
                headers: { 'HX-Request': 'true' },
            });
            if (response.headers.get('content-type')?.includes('application/json')) {
                const data = await response.json();
                if (!response.ok) throw new Error(data.error || 'Your message could not be sent.');
                await window.FamscribePayments.pay(
                    data,
                    form.elements.csrfmiddlewaretoken.value,
                    form.dataset.email,
                );
                try {
                    sessionStorage.removeItem(draftKey);
                    sessionStorage.removeItem(keyName);
                } catch (_) {}
                location.reload();
                return;
            }
            if (!response.ok)
                throw new Error(
                    'Your message could not be sent. Sign in again if your session expired.',
                );
            document.getElementById('messages-container').innerHTML = await response.text();
            body.value = '';
            if (form.elements.request_key) form.elements.request_key.value = crypto.randomUUID();
            try {
                sessionStorage.removeItem(draftKey);
            } catch (_) {}
            const area = document.getElementById('chat-scroll-area');
            area.scrollTop = area.scrollHeight;
        } catch (error) {
            submitted = !!error.paymentSubmitted;
            errorBox.textContent = error.message;
            if (error.statusUrl) {
                const link = document.createElement('a');
                link.href = error.statusUrl;
                link.textContent = 'Check this purchase';
                link.className = 'underline font-semibold';
                errorBox.append(document.createTextNode(' '), link);
            }
        } finally {
            button.disabled = submitted;
        }
    });
})();
