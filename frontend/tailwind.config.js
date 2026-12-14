/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        forest: '#172B24',
        emerald: {
          DEFAULT: '#10B981',
          deep: '#166534',
        },
        cream: '#F8FAF9',
        amber: '#D97706',
        muted: '#64748B',
        secondary: '#64748B',
        line: '#E2E8F0',
        danger: '#DC2626',
      },
      fontFamily: {
        sans: ['Inter', '"Noto Sans Devanagari"', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        display: ['"Plus Jakarta Sans"', 'Inter', '"Noto Sans Devanagari"', 'ui-sans-serif', 'sans-serif'],
      },
      boxShadow: {
        card: '0 1px 2px rgba(20, 41, 35, 0.04), 0 18px 40px -24px rgba(20, 41, 35, 0.22)',
        float: '0 24px 60px -32px rgba(20, 41, 35, 0.38)',
      },
    },
  },
  plugins: [],
}
