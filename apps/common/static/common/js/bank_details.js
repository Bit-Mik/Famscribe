(() => {
    const dialog = document.getElementById('bank-details-dialog');
    if (!dialog) return;
    const normalize = (field) => {
        const transform = field.hasAttribute('data-digits-only')
            ? (value) => value.replace(/[^0-9]/g, '')
            : (value) => value.toUpperCase();
        const value = field.value;
        const start = field.selectionStart;
        const end = field.selectionEnd;
        if (value === transform(value)) return;
        field.value = transform(value);
        if (start !== null && end !== null)
            field.setSelectionRange(
                transform(value.slice(0, start)).length,
                transform(value.slice(0, end)).length,
                field.selectionDirection,
            );
    };
    const fields = [...dialog.querySelectorAll('[data-uppercase], [data-digits-only]')];
    const normalizeFields = () => fields.forEach(normalize);
    normalizeFields();
    fields.forEach((field) => {
        field.addEventListener('input', (event) => {
            if (!event.isComposing) normalize(field);
        });
        field.addEventListener('change', () => normalize(field));
        field.addEventListener('compositionend', () => normalize(field));
        if (field.hasAttribute('data-digits-only'))
            field.addEventListener('beforeinput', (event) => {
                if (event.inputType === 'insertText' && event.data && /[^0-9]/.test(event.data))
                    event.preventDefault();
            });
    });
    dialog.querySelector('form').addEventListener('submit', normalizeFields);
    const open = () => {
        normalizeFields();
        if (!dialog.open) dialog.showModal();
        const invalid = dialog.querySelector('[aria-invalid="true"]');
        if (invalid) invalid.focus();
    };
    document
        .querySelectorAll('[data-open-bank]')
        .forEach((button) => button.addEventListener('click', open));
    dialog
        .querySelectorAll('[data-close-bank]')
        .forEach((button) => button.addEventListener('click', () => dialog.close()));
    dialog.addEventListener('click', (event) => {
        if (event.target !== dialog) return;
        const rect = dialog.getBoundingClientRect();
        if (
            event.clientX < rect.left ||
            event.clientX > rect.right ||
            event.clientY < rect.top ||
            event.clientY > rect.bottom
        )
            dialog.close();
    });
    if (dialog.hasAttribute('data-open-on-load')) open();
})();
