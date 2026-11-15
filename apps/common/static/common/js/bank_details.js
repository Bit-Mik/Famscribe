(() => {
    const dialog = document.getElementById('bank-details-dialog');
    if (!dialog) return;
    const open = () => {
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
