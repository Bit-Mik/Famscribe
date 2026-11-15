(() => {
    const input = document.getElementById('id_chat_price_in_inr');
    const buttons = document.querySelectorAll('[data-message-price]');
    if (!input || !buttons.length) return;
    const update = () =>
        buttons.forEach((button) => {
            button.setAttribute(
                'aria-pressed',
                Number(button.dataset.messagePrice) === Number(input.value) ? 'true' : 'false',
            );
        });
    buttons.forEach((button) =>
        button.addEventListener('click', () => {
            input.value = button.dataset.messagePrice;
            input.dispatchEvent(new Event('input', { bubbles: true }));
        }),
    );
    input.addEventListener('input', update);
    update();
})();
