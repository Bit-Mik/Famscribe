(() => {
    function showStatus(container, message, url, label = 'Check this purchase') {
        container.textContent = message;
        if (!url) return;
        const link = document.createElement('a');
        link.href = url;
        link.className = 'underline';
        link.textContent = label;
        container.append(' ', link);
    }

    window.FamscribeFeedback = { showStatus };
})();
