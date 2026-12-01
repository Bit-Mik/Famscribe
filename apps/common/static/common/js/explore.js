(() => {
    const dialog = document.querySelector('.explore-dialog');
    if (!dialog || typeof dialog.showModal !== 'function') return;
    const tiles = [...document.querySelectorAll('[data-post-preview]')];
    const content = dialog.querySelector('[data-preview-content]');
    const previous = dialog.querySelector('[data-preview-previous]');
    const next = dialog.querySelector('[data-preview-next]');
    let current = 0;
    let opener;

    function releaseVideos() {
        content.querySelectorAll('video[src]').forEach((video) => {
            video.pause();
            video.removeAttribute('src');
            video.load();
        });
    }

    function show(index) {
        const template = document.getElementById(tiles[index]?.dataset.postPreview);
        if (!template) return false;
        releaseVideos();
        current = index;
        content.replaceChildren(template.content.cloneNode(true));
        previous.disabled = index === 0;
        next.disabled = index === tiles.length - 1;
        return true;
    }
    tiles.forEach((tile, index) =>
        tile.addEventListener('click', (event) => {
            if (
                event.button !== 0 ||
                event.metaKey ||
                event.ctrlKey ||
                event.shiftKey ||
                event.altKey
            )
                return;
            if (!show(index)) return;
            event.preventDefault();
            opener = tile;
            dialog.showModal();
            dialog.querySelector('[data-preview-close]').focus();
        }),
    );
    previous.addEventListener('click', () => {
        if (current > 0) show(current - 1);
    });
    next.addEventListener('click', () => {
        if (current < tiles.length - 1) show(current + 1);
    });
    dialog.querySelector('[data-preview-close]').addEventListener('click', () => dialog.close());
    dialog.addEventListener('click', (event) => {
        const rect = dialog.getBoundingClientRect();
        if (
            event.target === dialog &&
            (event.clientX < rect.left ||
                event.clientX > rect.right ||
                event.clientY < rect.top ||
                event.clientY > rect.bottom)
        )
            dialog.close();
    });
    dialog.addEventListener('keydown', (event) => {
        // Preserve the native arrow-key controls for video playback.
        if (event.target.closest('video')) return;
        if (event.key === 'ArrowLeft' && current > 0) {
            event.preventDefault();
            show(current - 1);
        }
        if (event.key === 'ArrowRight' && current < tiles.length - 1) {
            event.preventDefault();
            show(current + 1);
        }
    });
    dialog.addEventListener('close', () => {
        if (dialog.open) return;
        releaseVideos();
        content.replaceChildren();
        opener?.focus({ preventScroll: true });
    });
})();
