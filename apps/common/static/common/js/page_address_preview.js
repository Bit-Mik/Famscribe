document.querySelectorAll('[data-page-address-preview]').forEach((preview) => {
    const input = document.getElementById(preview.dataset.inputId);
    if (!input) return;
    const update = () => {
        const address =
            input.value
                .normalize('NFKD')
                .replace(/[\u0300-\u036f]/g, '')
                .toLowerCase()
                .replace(/[^\w\s-]/g, '')
                .replace(/[-\s]+/g, '-')
                .replace(/^[-_]+|[-_]+$/g, '') || 'your-page';
        preview.textContent = preview.dataset.prefix + address + '/';
    };
    input.addEventListener('input', update);
    input.addEventListener('change', update);
    update();
});
