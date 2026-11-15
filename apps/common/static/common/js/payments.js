(() => {
    if (window.FamscribePayments) return;
    async function jsonRequest(url, payload, csrf) {
        const response = await fetch(url, {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
            body: JSON.stringify(payload),
        });
        let data;
        try {
            data = await response.json();
        } catch (_) {
            throw new Error(
                'The server could not complete this request. Please try again shortly.',
            );
        }
        if (!response.ok) {
            const error = new Error(data.error || 'This request could not be completed.');
            error.signinRequired = !!data.signin_required;
            throw error;
        }
        return data;
    }
    function pay(data, csrf, email = '') {
        if (data.is_free) return Promise.resolve(data);
        if (!window.Razorpay)
            return Promise.reject(
                new Error('The payment screen could not load. Refresh and try again.'),
            );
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
                        const verified = await jsonRequest('/payments/verify/', response, csrf);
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
    window.FamscribePayments = { jsonRequest, pay };
})();
