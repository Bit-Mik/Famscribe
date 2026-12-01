(() => {
    const form = document.querySelector('[data-membership-checkout]');
    if (!form) return;
    const { session, rememberRequestKey, submission } = window.FamscribeState;
    const status = form.querySelector('[data-checkout-status]');
    const buttons = form.querySelectorAll('button');
    const initial = buttons[0].textContent;
    const request = submission();
    const storageKey =
        'famscribe-wallet-membership:' +
        JSON.stringify([
            form.elements.tier_id.value,
            document.body.dataset.accountEmail || location.pathname,
        ]);
    const walletKey = rememberRequestKey(storageKey);
    let pendingCheckout;

    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        if (!request.start()) return;
        buttons[0].textContent = 'Checking your purchase…';
        buttons.forEach((button) => {
            button.disabled = true;
        });
        let data;
        let submitted = false;
        try {
            const csrf = form.elements.csrfmiddlewaretoken.value;
            const payload = { tier_id: form.elements.tier_id.value };
            if (form.elements.auto_renew?.checked) {
                payload.auto_renew = 'yes';
                payload.renewal_price = form.dataset.renewalPrice;
            }
            const payWithWallet = event.submitter?.hasAttribute('data-wallet-pay');
            if (payWithWallet) {
                payload.payment_method = 'wallet';
                payload.request_key = walletKey;
                payload.expected_amount = event.submitter.dataset.price;
            }
            if (form.elements.return_post_id)
                payload.return_post_id = form.elements.return_post_id.value;
            data = payWithWallet ? null : pendingCheckout;
            data ||= await window.FamscribeApi.postJson(form.dataset.checkoutUrl, payload, csrf);
            pendingCheckout = data;
            if (form.elements.auto_renew) {
                form.elements.auto_renew.checked = data.wallet_auto_renew;
                form.elements.auto_renew.disabled = true;
            }
            window.FamscribeFeedback.showStatus(
                status,
                'Your purchase has been started.',
                data.status_url,
            );
            await window.FamscribePayments.pay(data, csrf, form.dataset.buyerEmail);
            submitted = true;
            if (data.paid_with_wallet) session.remove(storageKey);
            window.location.assign(data.access_url);
        } catch (error) {
            submitted ||= !!error.paymentSubmitted;
            window.FamscribeFeedback.showStatus(status, error.message, data?.status_url);
        } finally {
            request.finish(submitted);
            buttons[0].textContent = initial;
            buttons.forEach((button) => {
                button.disabled = request.submitted;
            });
        }
    });
})();
