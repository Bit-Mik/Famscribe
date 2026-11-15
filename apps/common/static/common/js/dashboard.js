if (!window.famscribeDashboardAttached) {
    window.famscribeDashboardAttached = true;

    const closeMenu = (restoreFocus = false) => {
        const menu = document.getElementById('dropdown-menu');
        const button = document.getElementById('hamburger-btn');
        if (!menu || !button) return;
        menu.classList.remove('opacity-100', 'scale-100');
        menu.classList.add('hidden', 'opacity-0', 'scale-95');
        button.setAttribute('aria-expanded', 'false');
        if (restoreFocus) button.focus();
    };
    document.addEventListener('keydown', (event) => {
        if (
            event.key === 'Escape' &&
            document.getElementById('hamburger-btn')?.getAttribute('aria-expanded') === 'true'
        ) {
            closeMenu(true);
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
                localStorage.setItem('famscribe-theme', 'light');
            } else {
                html.classList.add('dark');
                localStorage.setItem('famscribe-theme', 'dark');
            }
            return;
        }

        // Dropdown Menu Toggle
        const hamburgerBtn = e.target.closest('#hamburger-btn');
        const dropdownMenu = document.getElementById('dropdown-menu');

        if (hamburgerBtn && dropdownMenu) {
            e.stopPropagation();
            const isHidden = dropdownMenu.classList.contains('hidden');
            if (isHidden) {
                hamburgerBtn.setAttribute('aria-expanded', 'true');
                dropdownMenu.classList.remove('hidden');
                dropdownMenu.classList.remove('opacity-0', 'scale-95');
                dropdownMenu.classList.add('opacity-100', 'scale-100');
            } else {
                closeMenu();
            }
            return;
        }

        if (dropdownMenu && dropdownMenu.contains(e.target) && e.target.closest('a[href]')) {
            closeMenu();
            return;
        }

        // Click outside dropdown
        if (dropdownMenu && !dropdownMenu.contains(e.target)) {
            if (!dropdownMenu.classList.contains('hidden')) {
                closeMenu();
            }
        }
    });
}
