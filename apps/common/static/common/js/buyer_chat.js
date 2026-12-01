(() => {
    const form = document.getElementById('buyer-chat-form');
    if (!form || form.dataset.attached) return;
    form.dataset.attached = 'true';
    const { session, rememberRequestKey, submission } = window.FamscribeState;
    const request = submission();
    const draftKey = 'famscribe-draft:' + location.pathname;
    const paymentKey = draftKey + ':payment-key';
    const body = form.elements.body;
    const requestKey = form.elements.request_key;
    const button = form.querySelector('button[type=submit]');
    const errorBox = document.getElementById('chat-error');

    if (requestKey) requestKey.value = rememberRequestKey(paymentKey);
    body.value = session.get(draftKey) || '';
    body.addEventListener('input', () => session.set(draftKey, body.value));

    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        if (!request.start()) return;
        button.disabled = true;
        errorBox.textContent = '';
        let submitted = false;
        try {
            const response = await window.FamscribeApi.request(form.action, {
                method: 'POST',
                body: new FormData(form),
                headers: { 'HX-Request': 'true' },
            });
            if (response.headers.get('content-type')?.includes('application/json')) {
                const data = await window.FamscribeApi.readJson(response);
                await window.FamscribePayments.pay(
                    data,
                    form.elements.csrfmiddlewaretoken.value,
                    form.dataset.email,
                );
                submitted = true;
                session.remove(draftKey);
                session.remove(paymentKey);
                location.reload();
                return;
            }
            if (!response.ok)
                throw new Error(
                    'Your message could not be sent. Sign in again if your session expired.',
                );
            document.getElementById('messages-container').innerHTML = await response.text();
            body.value = '';
            session.remove(draftKey);
            if (requestKey) {
                session.remove(paymentKey);
                requestKey.value = rememberRequestKey(paymentKey);
            }
            const area = document.getElementById('chat-scroll-area');
            area.scrollTop = area.scrollHeight;
        } catch (error) {
            submitted ||= !!error.paymentSubmitted;
            window.FamscribeFeedback.showStatus(errorBox, error.message, error.statusUrl);
        } finally {
            request.finish(submitted);
            button.disabled = request.submitted;
        }
    });
})();
