(() => {
    const form = document.querySelector('[data-live-funding]');
    if (!form) return;
    let order;
    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        const button = form.querySelector('button');
        const status = form.querySelector('[data-funding-status]');
        button.disabled = true;
        try {
            order =
                order ||
                (await window.FamscribePayments.jsonRequest(
                    '/wallet/fund/',
                    {
                        amount: form.elements.amount.value,
                        request_key: form.elements.request_key.value,
                    },
                    form.elements.csrfmiddlewaretoken.value,
                ));
            form.elements.amount.readOnly = true;
            await window.FamscribePayments.pay(order, form.elements.csrfmiddlewaretoken.value);
            location.assign(order.access_url);
        } catch (error) {
            status.textContent = error.message;
            if (order?.status_url) {
                const link = document.createElement('a');
                link.href = order.status_url;
                link.textContent = 'Check this funding request';
                link.className = 'underline';
                status.append(' ', link);
            }
            button.disabled = !!error.paymentSubmitted;
        }
    });
})();
