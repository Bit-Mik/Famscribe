module.exports = {
  content: ['./apps/**/templates/**/*.html', './apps/**/static/**/*.js'],
  darkMode: 'class',
  theme: {extend: {
    fontFamily: {sans: ['Inter', 'system-ui', '-apple-system', 'Segoe UI', 'sans-serif'], mono: ['JetBrains Mono', 'Fira Code', 'monospace']},
    letterSpacing: {tight: '-0.02em', tighter: '-0.03em'},
    transitionTimingFunction: {'out-expo': 'cubic-bezier(0.16, 1, 0.3, 1)'},
  }},
  plugins: [],
};
