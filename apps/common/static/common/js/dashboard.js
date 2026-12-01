if (!window.famscribeDashboardAttached) {
    window.famscribeDashboardAttached = true;

    const setMenuExpanded = (button, menu, expanded) => {
        button.setAttribute('aria-expanded', String(expanded));
        button.setAttribute(
            'aria-label',
            expanded ? 'Close navigation menu' : 'Open navigation menu',
        );
        menu.toggleAttribute('inert', !expanded);
    };

    document.addEventListener('keydown', (event) => {
        if (event.key !== 'Escape') return;

        const button = document.getElementById('hamburger-btn');
        const menu = document.getElementById('dropdown-menu');
        if (menu && button?.getAttribute('aria-expanded') === 'true') {
            setMenuExpanded(button, menu, false);
            button.focus();
        }
    });

    document.addEventListener('click', (e) => {
        // Theme Toggle
        const themeToggle =
            e.target.closest('#theme-toggle') || e.target.closest('#theme-toggle-mobile');
        if (themeToggle) {
            const html = document.documentElement;
            if (html.classList.contains('dark')) {
                html.classList.remove('dark');
                window.FamscribeState.local.set('famscribe-theme', 'light');
            } else {
                html.classList.add('dark');
                window.FamscribeState.local.set('famscribe-theme', 'dark');
            }
            return;
        }

        // Dropdown Menu Toggle
        const hamburgerBtn = document.getElementById('hamburger-btn');
        const dropdownMenu = document.getElementById('dropdown-menu');
        if (!hamburgerBtn || !dropdownMenu) return;

        const expanded = hamburgerBtn.getAttribute('aria-expanded') === 'true';
        if (hamburgerBtn.contains(e.target)) {
            e.stopPropagation();
            setMenuExpanded(hamburgerBtn, dropdownMenu, !expanded);
        } else if (expanded && (!dropdownMenu.contains(e.target) || e.target.closest('a[href]'))) {
            setMenuExpanded(hamburgerBtn, dropdownMenu, false);
        }
    });
}
