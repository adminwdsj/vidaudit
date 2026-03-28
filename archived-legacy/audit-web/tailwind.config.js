/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./*.html", "./*.js"],
  darkMode: ['class', '[data-theme="dark"]'],
  theme: {
    extend: {
      fontFamily: {
        sans: [
          'Inter',
          '-apple-system',
          'BlinkMacSystemFont',
          '"SF Pro Text"',
          '"PingFang SC"',
          '"Helvetica Neue"',
          'Arial',
          'sans-serif',
        ],
        display: [
          'Inter',
          '-apple-system',
          'BlinkMacSystemFont',
          '"SF Pro Display"',
          '"PingFang SC"',
          '"Helvetica Neue"',
          'Arial',
          'sans-serif',
        ],
        mono: ['ui-monospace', 'SFMono-Regular', 'Menlo', 'Consolas', 'monospace'],
      },
      colors: {
        background: 'rgb(var(--bg-rgb) / <alpha-value>)',
        foreground: 'rgb(var(--text-rgb) / <alpha-value>)',
        card: 'rgb(var(--surface-rgb) / <alpha-value>)',
        surface: 'rgb(var(--surface-rgb) / <alpha-value>)',
        'surface-2': 'rgb(var(--surface-2-rgb) / <alpha-value>)',
        muted: 'rgb(var(--muted-rgb) / <alpha-value>)',
        subtle: 'rgb(var(--subtle-rgb) / <alpha-value>)',
        border: 'rgb(var(--border-rgb) / <alpha-value>)',
        'border-strong': 'rgb(var(--border-strong-rgb) / <alpha-value>)',
        primary: {
          DEFAULT: 'rgb(var(--primary-rgb) / <alpha-value>)',
          2: 'rgb(var(--primary-2-rgb) / <alpha-value>)',
          weak: 'rgb(var(--primary-weak-rgb) / <alpha-value>)',
          foreground: '#ffffff',
        },
        success: {
          DEFAULT: 'rgb(var(--success-rgb) / <alpha-value>)',
          weak: 'rgb(var(--success-weak-rgb) / <alpha-value>)',
          foreground: '#ffffff',
        },
        warning: {
          DEFAULT: 'rgb(var(--warning-rgb) / <alpha-value>)',
          weak: 'rgb(var(--warning-weak-rgb) / <alpha-value>)',
          foreground: '#ffffff',
        },
        danger: {
          DEFAULT: 'rgb(var(--danger-rgb) / <alpha-value>)',
          weak: 'rgb(var(--danger-weak-rgb) / <alpha-value>)',
          foreground: '#ffffff',
        },
        secondary: {
          DEFAULT: 'rgb(var(--surface-2-rgb) / <alpha-value>)',
          foreground: 'rgb(var(--text-rgb) / <alpha-value>)',
        },
        accent: {
          DEFAULT: 'rgb(var(--surface-2-rgb) / <alpha-value>)',
          foreground: 'rgb(var(--text-rgb) / <alpha-value>)',
        },
        destructive: {
          DEFAULT: 'rgb(var(--danger-rgb) / <alpha-value>)',
          foreground: '#ffffff',
        },
        input: 'rgb(var(--border-rgb) / <alpha-value>)',
        ring: 'rgb(var(--primary-rgb) / <alpha-value>)',
      },
      borderRadius: {
        lg: '14px',
        md: '12px',
        sm: '10px',
      },
      boxShadow: {
        soft: '0 12px 30px rgba(15, 23, 42, 0.08)',
        panel: '0 22px 56px rgba(15, 23, 42, 0.10)',
        bento: '0 18px 48px rgba(15, 23, 42, 0.10)',
        'bento-dark': '0 24px 64px rgba(2, 6, 23, 0.45)',
      },
      backgroundImage: {
        'workbench-grid': 'radial-gradient(circle at center, rgb(var(--border-rgb) / 0.24) 1px, transparent 1px)',
      },
    },
  },
  plugins: [require('@tailwindcss/typography')],
};
