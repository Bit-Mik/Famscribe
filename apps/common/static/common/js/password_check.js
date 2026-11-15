(() => {
    const form = document.querySelector('[data-password-check]');
    if (!form) return;
    const status = document.getElementById('password-status');
    const fields = ['password1', 'password2', 'username', 'email'].map(
        (name) => form.elements[name],
    );
    const boxes = [...form.querySelectorAll('[data-password-rule]')];
    let timer,
        controller,
        revision = 0;
    const setRule = (id, checked) => {
        const box = boxes.find((item) => item.dataset.passwordRule === id);
        if (box) box.checked = checked;
    };
    const matching = () =>
        setRule('confirmation', !!fields[0].value && fields[0].value === fields[1].value);
    const changed = () => {
        revision++;
        const current = revision;
        clearTimeout(timer);
        if (controller) controller.abort();
        boxes.forEach((box) => {
            box.checked = false;
        });
        matching();
        status.textContent = fields[0].value
            ? 'Checking your password…'
            : 'Checks update as you type.';
        if (!fields[0].value) return;
        timer = setTimeout(async () => {
            controller = new AbortController();
            try {
                const response = await fetch(form.dataset.passwordCheck, {
                    method: 'POST',
                    credentials: 'same-origin',
                    cache: 'no-store',
                    signal: controller.signal,
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': form.elements.csrfmiddlewaretoken.value,
                    },
                    body: JSON.stringify({
                        password: fields[0].value,
                        username: fields[2].value,
                        email: fields[3].value,
                    }),
                });
                if (!response.ok) throw new Error('Check unavailable');
                const data = await response.json();
                if (current !== revision) return;
                data.rules.forEach((rule) => setRule(rule.id, rule.satisfied === true));
                matching();
                const complete = boxes.filter((box) => box.checked).length;
                status.textContent =
                    complete === boxes.length
                        ? 'All password requirements met.'
                        : `${complete} of ${boxes.length} requirements met.`;
            } catch (error) {
                if (current === revision && error.name !== 'AbortError')
                    status.textContent =
                        'Live checks are unavailable. Your password will be checked when you create your account.';
            }
        }, 300);
    };
    fields.forEach((field) => field.addEventListener('input', changed));
    changed();
})();
