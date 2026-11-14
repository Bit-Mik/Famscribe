if (!window.famscribeDashboardAttached) {
    window.famscribeDashboardAttached = true;

    document.addEventListener('click', (e) => {
        // Theme Toggle
        const themeToggle = e.target.closest('#theme-toggle') || e.target.closest('#theme-toggle-mobile');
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
                dropdownMenu.classList.remove('hidden');
                setTimeout(() => {
                    dropdownMenu.classList.remove('opacity-0', 'scale-95');
                    dropdownMenu.classList.add('opacity-100', 'scale-100');
                }, 10);
            } else {
                dropdownMenu.classList.remove('opacity-100', 'scale-100');
                dropdownMenu.classList.add('opacity-0', 'scale-95');
                setTimeout(() => {
                    dropdownMenu.classList.add('hidden');
                }, 200);
            }
            return;
        }

        // Click outside dropdown
        if (dropdownMenu && !dropdownMenu.contains(e.target)) {
            if (!dropdownMenu.classList.contains('hidden')) {
                dropdownMenu.classList.remove('opacity-100', 'scale-100');
                dropdownMenu.classList.add('opacity-0', 'scale-95');
                setTimeout(() => {
                    dropdownMenu.classList.add('hidden');
                }, 200);
            }
        }
    });
}
