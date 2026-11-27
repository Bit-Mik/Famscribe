(() => {
    const region = document.getElementById('notification-region');
    const template = document.getElementById('notification-template');
    if (!region || !template) return;
    window.FamscribeNotifications = {
        show(message, type = 'error') {
            const notice = template.content.firstElementChild.cloneNode(true);
            notice.dataset.type = type;
            notice.querySelector('[data-notification-message]').textContent = message;
            if (type === 'error') {
                notice.setAttribute('role', 'alert');
                notice.setAttribute('aria-live', 'assertive');
            } else if (type === 'success') {
                notice.querySelector('[data-notification-icon]').setAttribute('d', 'm8 12 3 3 5-6');
            }
            notice.querySelector('button').addEventListener('click', () => notice.remove());
            while (region.children.length >= 3) region.firstElementChild.remove();
            region.append(notice);
            // Errors stay visible until dismissed so payment recovery advice is not missed.
            if (type !== 'error') setTimeout(() => notice.remove(), 6000);
            return notice;
        },
    };
})();
