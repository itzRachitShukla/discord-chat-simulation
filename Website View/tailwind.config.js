/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        discord: {
          bg: '#313338',
          messageHover: '#2E3035',
          text: '#DBDEE1',
          timestamp: '#949BA4',
          brand: '#5865F2'
        }
      }
    },
  },
  plugins: [],
}
