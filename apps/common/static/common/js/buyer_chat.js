(() => {
    const form = document.getElementById('buyer-chat-form');
    if (!form || form.dataset.attached) return;
    form.dataset.attached = 'true';
    const draftKey = 'famscribe-draft:' + location.pathname;
    const body = form.elements.body;
    try { body.value = sessionStorage.getItem(draftKey) || ''; } catch (_) {}
    body.addEventListener('input', () => { try { sessionStorage.setItem(draftKey, body.value); } catch (_) {} });
    form.addEventListener('submit', async event => {
        event.preventDefault();
        const button = form.querySelector('button[type=submit]');
        const errorBox = document.getElementById('chat-error');
        button.disabled = true;
        errorBox.textContent = '';
        let submitted = false;
        try {
            const response = await fetch(form.action, {method: 'POST', body: new FormData(form), credentials: 'same-origin', headers: {'HX-Request': 'true'}});
            if (response.headers.get('content-type')?.includes('application/json')) {
                const data = await response.json();
                if (!response.ok) throw new Error(data.error || 'Your message could not be sent.');
                await window.FamscribePayments.pay(data, form.elements.csrfmiddlewaretoken.value, form.dataset.email);
                try { sessionStorage.removeItem(draftKey); } catch (_) {}
                location.reload();
                return;
            }
            if (!response.ok) throw new Error('Your message could not be sent. Sign in again if your session expired.');
            document.getElementById('messages-container').innerHTML = await response.text();
            body.value = '';
            try { sessionStorage.removeItem(draftKey); } catch (_) {}
            const area = document.getElementById('chat-scroll-area');
            area.scrollTop = area.scrollHeight;
        } catch (error) {
            submitted = !!error.paymentSubmitted;
            errorBox.textContent = error.message;
        } finally { button.disabled = submitted; }
    });
})();
