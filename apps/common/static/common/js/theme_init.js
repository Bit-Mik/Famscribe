// Initialize theme before render to prevent FOUC
(function () {
    const saved = window.FamscribeState.local.get('famscribe-theme');
    if (saved === 'dark' || (!saved && window.matchMedia('(prefers-color-scheme: dark)').matches)) {
        document.documentElement.classList.add('dark');
    }
})();
