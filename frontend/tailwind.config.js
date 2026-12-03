/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        myntra: {
          pink: '#FF3F6C',
          pinkDark: '#E62E5C',
          blush: '#FFF0F4',
          ink: '#282C3F',
          muted: '#696E79',
          border: '#EAEAEC',
          surface: '#F5F5F6',
        },
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'Segoe UI', 'Roboto', 'sans-serif'],
      },
    },
  },
  plugins: [],
};
