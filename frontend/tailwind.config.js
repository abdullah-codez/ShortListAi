/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        chess: {
          bg: '#1b1a17',
          dark: '#21201d',
          board: '#262522',
          surface: '#302e2b',
          elevated: '#3b3834',
          border: '#45423d',
          text: '#ffffff',
          dim: '#c3c1be',
          muted: '#8b8985',
          green: {
            DEFAULT: '#81b64c',
            hover: '#95c75f',
            active: '#6da03b',
            shadow: '#537b2b',
            dark: '#456624',
          },
          orange: {
            DEFAULT: '#e6912c',
            hover: '#f59e38',
            shadow: '#9d5c10',
          },
          red: {
            DEFAULT: '#ca3431',
            hover: '#dc4542',
            shadow: '#8f201d',
          },
          blue: {
            DEFAULT: '#4575b5',
            hover: '#5b8cc9',
            shadow: '#2a4e7e',
          }
        }
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'monospace'],
      },
      boxShadow: {
        'chess-btn': '0 4px 0 var(--btn-shadow, #537b2b)',
        'chess-btn-active': '0 2px 0 var(--btn-shadow, #537b2b)',
        'chess-panel': '0 4px 12px rgba(0, 0, 0, 0.4), inset 0 1px 0 rgba(255, 255, 255, 0.05)',
      }
    },
  },
  plugins: [],
}

