(() => {
    if (window.FamscribePayments) return;
    const { postJson } = window.FamscribeApi;
    const verificationUrl = document.currentScript.dataset.verificationUrl;
    const gatewayReady =
        document.readyState === 'loading'
            ? new Promise((resolve) => {
                  document.addEventListener('DOMContentLoaded', resolve, { once: true });
              })
            : Promise.resolve();

    async function pay(data, csrf, email = '') {
        if (data.is_free) return data;
        if (!window.Razorpay) await gatewayReady;
        if (!window.Razorpay)
            throw new Error('The payment screen could not load. Refresh and try again.');
        return new Promise((resolve, reject) => {
            let submitted = false;
            let lastFailure = 'Payment cancelled. Your draft is saved.';
            const checkout = new window.Razorpay({
                key: data.razorpay_key_id,
                amount: data.amount,
                currency: data.currency,
                order_id: data.order_id,
                name: data.name,
                description: data.description,
                prefill: { email },
                theme: { color: '#18181b' },
                modal: {
                    ondismiss: () => {
                        if (!submitted) reject(new Error(lastFailure));
                    },
                },
                handler: async (response) => {
                    submitted = true;
                    try {
                        const verified = await postJson(verificationUrl, response, csrf);
                        if (!verified.success)
                            throw new Error(verified.message || 'Payment confirmation is pending.');
                        resolve(verified);
                    } catch (error) {
                        error.paymentSubmitted = true;
                        error.statusUrl = data.status_url;
                        error.message += ' Check your purchase history before paying again.';
                        reject(error);
                    }
                },
            });
            checkout.on('payment.failed', (response) => {
                lastFailure =
                    (response.error?.description || 'Payment failed.') + ' Your draft is saved.';
            });
            checkout.open();
        });
    }
    window.FamscribePayments = { pay };
})();
