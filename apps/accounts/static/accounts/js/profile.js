(() => {
    const form = document.getElementById('checkout-form');
    if (!form) return;
    const api = window.FamscribeApi;
    const { session, rememberRequestKey, submission } = window.FamscribeState;
    const { showStatus } = window.FamscribeFeedback;
    const magicForm = document.getElementById('magic-link-form');
    const magicBackdrop = document.getElementById('magic-link-backdrop');
    const titles = {
        posts: 'Recent Updates',
        products: 'Digital Products',
        memberships: 'Support Membership',
    };
    const activeTabClasses = [
        'bg-white',
        'text-zinc-900',
        'shadow-sm',
        'dark:bg-zinc-800',
        'dark:text-zinc-100',
    ];
    const inactiveTabClasses = [
        'text-zinc-500',
        'hover:text-zinc-900',
        'dark:text-zinc-400',
        'dark:hover:text-zinc-200',
    ];

    function switchTab(name) {
        if (!Object.hasOwn(titles, name)) return;
        for (const tab of Object.keys(titles)) {
            const active = tab === name;
            const button = document.getElementById('tab-btn-' + tab);
            const section = document.getElementById('tab-content-' + tab);
            if (!button || !section) continue;
            activeTabClasses.forEach((className) => button.classList.toggle(className, active));
            inactiveTabClasses.forEach((className) => button.classList.toggle(className, !active));
            section.classList.toggle('block', active);
            section.classList.toggle('hidden', !active);
        }
        document.getElementById('section-title').textContent = titles[name];
        history.replaceState(null, null, '#' + name);
    }

    const selectedTab = location.hash.slice(1);
    switchTab(
        Object.hasOwn(titles, selectedTab)
            ? selectedTab
            : new URLSearchParams(location.search).get('tab'),
    );

    const backdrop = document.getElementById('checkout-backdrop');
    const modal = document.getElementById('checkout-modal');
    const itemLabel = document.getElementById('checkout-tier-label');
    const ctaText = document.getElementById('checkout-cta-text');
    const checkoutButton = form.querySelector('button[type="submit"]');
    const {
        tier_id: tier,
        product_id: product,
        buyer_email: email,
        csrfmiddlewaretoken: csrf,
    } = form.elements;
    const paymentMethod = document.getElementById('checkout-payment-method');
    const paymentChoice = document.getElementById('checkout-payment-choice');
    const renewalOptions = document.getElementById('checkout-renewal-options');
    const renew = document.getElementById('checkout-auto-renew');
    const recovery = document.getElementById('purchase-recovery');
    const notificationRegion = document.getElementById('notification-region');
    const notificationHome = notificationRegion?.parentElement;
    const auth0 = form.hasAttribute('data-auth0-signin');
    const checkoutStates = new Map();
    let amount = 0;
    let checkoutCta = ctaText.textContent;

    function signIn() {
        if (auth0) {
            const target = new URL(form.dataset.signInUrl, location.origin);
            target.searchParams.set('next', location.pathname + location.search);
            location.assign(target);
        } else if (magicBackdrop) {
            window.FamscribeDialogs.open(magicBackdrop);
        }
    }

    function checkoutState() {
        const key = tier.value ? 'tier:' + tier.value : 'product:' + product.value;
        if (!checkoutStates.has(key)) checkoutStates.set(key, { request: submission() });
        return checkoutStates.get(key);
    }

    function syncCheckout() {
        const { request, order, message, method } = checkoutState();
        form.dataset.paymentSubmitted = String(request.submitted);
        checkoutButton.disabled = request.busy || request.submitted;
        ctaText.textContent = request.busy ? 'Processing...' : checkoutCta;
        if (paymentMethod) {
            paymentMethod.disabled = request.busy || !!order;
            if (method) paymentMethod.value = method;
        }
        if (renew) {
            renew.disabled = request.busy || !!order;
            if (order) renew.checked = order.wallet_auto_renew;
        }
        recovery.classList.toggle('hidden', !order?.status_url);
        showStatus(recovery, message || 'Your purchase has been started.', order?.status_url);
    }

    function openCheckout(item) {
        if (auth0 && !email.value) {
            signIn();
            return;
        }
        const membership = item.checkoutKind === 'membership';
        tier.value = membership ? item.itemId : '';
        product.value = membership ? '' : item.itemId;
        amount = Number(item.priceInPaise);
        const free = amount === 0;
        itemLabel.textContent = item.title + (free ? ' · Free' : ' · ₹' + item.price);
        checkoutCta = free
            ? membership
                ? 'Join for free'
                : 'Download for Free'
            : 'Proceed to Pay ₹' + item.price;
        if (paymentChoice) paymentChoice.hidden = free;
        if (renewalOptions) {
            renewalOptions.classList.toggle('hidden', !membership);
            renew.checked = true;
            document.getElementById('checkout-renewal-price').textContent = free
                ? 'This membership renews for free. No wallet deduction.'
                : 'I agree to wallet deductions of up to ₹' +
                  (amount / 100).toFixed(2) +
                  ' each renewal.';
        }
        if (paymentMethod && !checkoutState().order)
            paymentMethod.value = paymentMethod.options[0].value;
        syncCheckout();
        if (notificationRegion) {
            document.getElementById('checkout-notifications').append(notificationRegion);
            notificationRegion.classList.add('notification-region-inline');
        }
        window.FamscribeDialogs.open(backdrop);
    }

    function closeCheckout() {
        window.FamscribeDialogs.close(backdrop);
    }

    backdrop.addEventListener('famscribe:dialog-close', () => {
        modal.classList.add('translate-y-full');
        if (notificationRegion) {
            notificationHome.append(notificationRegion);
            notificationRegion.classList.remove('notification-region-inline');
        }
    });

    function isOpen(state) {
        return checkoutState() === state && !backdrop.classList.contains('hidden');
    }

    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        const state = checkoutState();
        if (!state.request.start()) return;
        state.method = paymentMethod?.value;
        syncCheckout();
        let submitted = false;
        try {
            const payload = { buyer_email: email.value };
            if (tier.value) payload.tier_id = tier.value;
            if (product.value) payload.product_id = product.value;
            if (tier.value && renew?.checked) {
                payload.auto_renew = 'yes';
                payload.renewal_price = amount;
            }
            let walletStorageKey;
            if (amount > 0 && state.method === 'wallet') {
                payload.payment_method = 'wallet';
                payload.expected_amount = amount;
                walletStorageKey =
                    'famscribe-wallet-checkout:' +
                    JSON.stringify([email.value, tier.value, product.value, amount]);
                payload.request_key = rememberRequestKey(walletStorageKey);
            }
            const order = state.order || (await api.postJson(form.action, payload, csrf.value));
            state.order = order;
            if (!order.is_free) {
                if (!isOpen(state)) return;
                syncCheckout();
                await window.FamscribePayments.pay(order, csrf.value, email.value);
            }
            if (walletStorageKey && order.is_free) session.remove(walletStorageKey);
            submitted = true;
            state.message = 'Your purchase is complete.';
            if (isOpen(state)) {
                closeCheckout();
                location.reload();
            }
        } catch (error) {
            submitted ||= !!error.paymentSubmitted;
            state.message = error.message;
            if (!isOpen(state)) return;
            if (error.signinRequired) {
                closeCheckout();
                signIn();
            } else {
                window.FamscribeNotifications.show(error.message);
            }
        } finally {
            state.request.finish(submitted);
            syncCheckout();
        }
    });

    if (magicForm) {
        const button = document.getElementById('magic-link-submit-btn');
        const feedback = document.getElementById('magic-link-feedback');
        const feedbackBase = 'mb-4 p-3 rounded-lg text-[13px] border ';
        const request = submission();
        magicForm.addEventListener('submit', async (event) => {
            event.preventDefault();
            if (!request.start()) return;
            button.disabled = true;
            button.textContent = 'Sending...';
            feedback.classList.add('hidden');
            let sent = false;
            try {
                const result = await api.postJson(
                    magicForm.action,
                    { email: magicForm.elements.email.value, next: location.pathname },
                    magicForm.elements.csrfmiddlewaretoken.value,
                );
                if (!result.success) throw new Error(result.error || 'Failed to send magic link.');
                feedback.className =
                    feedbackBase +
                    'bg-emerald-50 text-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800';
                feedback.textContent = result.message;
                sent = true;
            } catch (error) {
                feedback.className =
                    feedbackBase +
                    'bg-red-50 text-red-800 dark:bg-red-950/40 dark:text-red-300 border-red-200 dark:border-red-800';
                feedback.textContent = error.message;
            } finally {
                request.finish(sent);
                button.textContent = sent ? 'Sent' : 'Send Magic Link';
                button.disabled = request.submitted;
            }
        });
    }

    const launchControls = '[data-profile-tab], [data-checkout-kind], [data-open-profile-signin]';
    document.addEventListener('click', (event) => {
        const control = event.target.closest(
            launchControls + ', [data-close-profile-checkout], [data-close-profile-signin]',
        );
        if (!control) return;
        if (control.dataset.profileTab) switchTab(control.dataset.profileTab);
        else if (control.dataset.checkoutKind) openCheckout(control.dataset);
        else if (control.hasAttribute('data-open-profile-signin')) signIn();
        else if (control.hasAttribute('data-close-profile-checkout')) closeCheckout();
        else if (magicBackdrop) window.FamscribeDialogs.close(magicBackdrop);
    });
    document.querySelectorAll(launchControls).forEach((control) => (control.disabled = false));
})();
