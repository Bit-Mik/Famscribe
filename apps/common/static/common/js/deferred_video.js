(() => {
    document.addEventListener('click', (event) => {
        const link = event.target.closest('[data-play-video]');
        if (
            !link ||
            event.button !== 0 ||
            event.ctrlKey ||
            event.metaKey ||
            event.shiftKey ||
            event.altKey
        )
            return;

        const player = link.closest('[data-deferred-video]');
        const video = player.querySelector('video');
        const status = player.querySelector('[data-video-error]');
        event.preventDefault();
        status.hidden = true;
        video.hidden = false;
        link.hidden = true;
        video.src = link.href;
        video.focus({ preventScroll: true });
        video.play().catch((error) => {
            if (error.name === 'AbortError' || !player.isConnected) return;
            video.removeAttribute('src');
            video.load();
            video.hidden = true;
            link.hidden = false;
            status.hidden = false;
            link.focus({ preventScroll: true });
        });
    });
})();
