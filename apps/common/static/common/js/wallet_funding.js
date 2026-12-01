(() => {
    const form = document.querySelector('[data-live-funding]');
    if (!form) return;
    const button = form.querySelector('button');
    const status = form.querySelector('[data-funding-status]');
    const request = window.FamscribeState.submission();
    let order;

    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        if (!request.start()) return;
        button.disabled = true;
        let submitted = false;
        try {
            const csrf = form.elements.csrfmiddlewaretoken.value;
            order ||= await window.FamscribeApi.postJson(
                form.dataset.fundingUrl,
                {
                    amount: form.elements.amount.value,
                    request_key: form.elements.request_key.value,
                },
                csrf,
            );
            form.elements.amount.readOnly = true;
            await window.FamscribePayments.pay(order, csrf);
            submitted = true;
            location.assign(order.access_url);
        } catch (error) {
            submitted ||= !!error.paymentSubmitted;
            window.FamscribeFeedback.showStatus(
                status,
                error.message,
                order?.status_url,
                'Check this funding request',
            );
        } finally {
            request.finish(submitted);
            button.disabled = request.submitted;
        }
    });
})();
