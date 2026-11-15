(() => {
    const form = document.querySelector('[data-membership-checkout]');
    if (!form) return;
    const button = form.querySelector('button');
    const status = form.querySelector('[data-checkout-status]');
    const initial = button.textContent;
    let busy = false,
        pendingCheckout;
    let uncertain = false;
    const storageKey =
        'famscribe-wallet-membership:' +
        JSON.stringify([
            form.elements.tier_id.value,
            document.body.dataset.accountEmail || location.pathname,
        ]);
    let walletKey;
    try {
        walletKey = sessionStorage.getItem(storageKey);
    } catch (_) {}
    walletKey ||= crypto.randomUUID();
    try {
        sessionStorage.setItem(storageKey, walletKey);
    } catch (_) {}
    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        if (busy || button.disabled) return;
        busy = true;
        button.disabled = true;
        button.textContent = 'Checking your purchase…';
        form.querySelectorAll('button').forEach((item) => {
            item.disabled = true;
        });
        let data;
        try {
            const csrf = form.elements.csrfmiddlewaretoken.value;
            const payload = { tier_id: form.elements.tier_id.value };
            if (form.elements.auto_renew?.checked) {
                payload.auto_renew = 'yes';
                payload.renewal_price = form.dataset.renewalPrice;
            }
            if (event.submitter?.hasAttribute('data-wallet-pay')) {
                payload.payment_method = 'wallet';
                payload.request_key = walletKey;
                payload.expected_amount = event.submitter.dataset.price;
            }
            if (form.elements.return_post_id)
                payload.return_post_id = form.elements.return_post_id.value;
            data =
                payload.payment_method === 'wallet'
                    ? await window.FamscribePayments.jsonRequest(
                          '/payments/checkout/',
                          payload,
                          csrf,
                      )
                    : pendingCheckout ||
                      (await window.FamscribePayments.jsonRequest(
                          '/payments/checkout/',
                          payload,
                          csrf,
                      ));
            pendingCheckout = data;
            if (form.elements.auto_renew) {
                form.elements.auto_renew.checked = data.wallet_auto_renew;
                form.elements.auto_renew.disabled = true;
            }
            // Keep the existing reference visible even if the provider callback is lost.
            const link = document.createElement('a');
            link.href = data.status_url;
            link.className = 'underline';
            link.textContent = 'Check this purchase';
            status.replaceChildren(
                document.createTextNode('Your purchase has been started. '),
                link,
            );
            await window.FamscribePayments.pay(data, csrf, form.dataset.buyerEmail);
            if (data.paid_with_wallet) {
                try {
                    sessionStorage.removeItem(storageKey);
                } catch (_) {}
            }
            window.location.assign(data.access_url);
        } catch (error) {
            const text = document.createTextNode(error.message + ' ');
            if (data?.status_url) {
                const link = document.createElement('a');
                link.href = data.status_url;
                link.className = 'underline';
                link.textContent = 'Check this purchase';
                status.replaceChildren(text, link);
            } else status.textContent = error.message;
            // A dismissed payment screen reuses this order; uncertain captures require recovery.
            button.disabled = !!error.paymentSubmitted;
            uncertain = !!error.paymentSubmitted;
        } finally {
            busy = false;
            button.textContent = initial;
            form.querySelectorAll('button').forEach((item) => {
                item.disabled = uncertain;
            });
        }
    });
})();
