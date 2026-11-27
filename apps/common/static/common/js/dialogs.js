(() => {
    const focus = new WeakMap();
    const controls = (backdrop) =>
        [
            ...backdrop.querySelectorAll(
                'a[href], button, input, select, textarea, [tabindex="0"]',
            ),
        ].filter((control) => !control.disabled && control.getClientRects().length);
    window.FamscribeDialogs = {
        open(backdrop) {
            focus.set(backdrop, document.activeElement);
            const dialog = backdrop.querySelector('[role="dialog"]');
            dialog.inert = false;
            backdrop.classList.remove('hidden', 'opacity-0');
            dialog.classList.remove('scale-95', 'opacity-0', 'translate-y-full');
            document.body.style.overflow = 'hidden';
            const invalid = backdrop.querySelector('[aria-invalid="true"]');
            (
                (invalid?.getClientRects().length ? invalid : invalid?.closest('.field-control')) ||
                backdrop.querySelector('input:not([type="hidden"]):not([type="file"])') ||
                controls(backdrop)[0]
            )?.focus();
        },
        close(backdrop) {
            if (backdrop.classList.contains('hidden')) return;
            const dialog = backdrop.querySelector('[role="dialog"]');
            backdrop.classList.add('hidden', 'opacity-0');
            dialog.inert = true;
            dialog.classList.add('scale-95', 'opacity-0');
            document.body.style.overflow = '';
            backdrop.dispatchEvent(new Event('famscribe:dialog-close'));
            focus.get(backdrop)?.focus();
        },
    };
    document.querySelectorAll('[data-modal-backdrop]').forEach((backdrop) => {
        backdrop.querySelector('[role="dialog"]').inert = backdrop.classList.contains('hidden');
        backdrop.addEventListener('click', (event) => {
            if (event.target === backdrop) window.FamscribeDialogs.close(backdrop);
        });
        backdrop.addEventListener('keydown', (event) => {
            if (event.key === 'Escape') window.FamscribeDialogs.close(backdrop);
            if (event.key !== 'Tab') return;
            const items = controls(backdrop);
            const first = items[0];
            const last = items.at(-1);
            if (event.shiftKey && document.activeElement === first) {
                event.preventDefault();
                last?.focus();
            } else if (!event.shiftKey && document.activeElement === last) {
                event.preventDefault();
                first?.focus();
            }
        });
        if (!backdrop.classList.contains('hidden')) window.FamscribeDialogs.open(backdrop);
    });
})();
