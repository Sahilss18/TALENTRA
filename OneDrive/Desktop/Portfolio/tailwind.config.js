/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        // Vibrant color palette inspired by the reference design
        primary: {
          DEFAULT: '#FF4757', // Bright Red
          light: '#FF6B7A',
          dark: '#E84044',
        },
        secondary: {
          DEFAULT: '#5FD3F3', // Sky Blue
          light: '#7EDCF7',
          dark: '#45B8D9',
        },
        accent: {
          DEFAULT: '#FFA502', // Orange
          yellow: '#FFD93D',
          pink: '#FF6AC2',
          purple: '#A864FD',
          green: '#6BCF7F',
        },
        cream: '#FFF5E1',
        'pixel-blue': '#4ECFFF',
        'pixel-red': '#FF5757',
        'pixel-yellow': '#FFE66D',
        'pixel-pink': '#FF85A2',
        'pixel-purple': '#9B72FF',
      },
      fontFamily: {
        'display': ['Space Grotesk', 'system-ui', 'sans-serif'],
        'pixel': ['Press Start 2P', 'monospace'],
        'body': ['Inter', 'system-ui', 'sans-serif'],
      },
      animation: {
        'float': 'float 3s ease-in-out infinite',
        'slide-up': 'slideUp 0.5s ease-out',
        'slide-in': 'slideIn 0.5s ease-out',
        'bounce-slow': 'bounce 3s ease-in-out infinite',
        'wiggle': 'wiggle 1s ease-in-out infinite',
        'pixel-pulse': 'pixelPulse 2s ease-in-out infinite',
        'rotate-slow': 'rotateSlow 20s linear infinite',
        'scale-up': 'scaleUp 0.3s ease-out',
      },
      keyframes: {
        float: {
          '0%, 100%': { transform: 'translateY(0px)' },
          '50%': { transform: 'translateY(-20px)' },
        },
        slideUp: {
          '0%': { transform: 'translateY(100px)', opacity: '0' },
          '100%': { transform: 'translateY(0)', opacity: '1' },
        },
        slideIn: {
          '0%': { transform: 'translateX(-100px)', opacity: '0' },
          '100%': { transform: 'translateX(0)', opacity: '1' },
        },
        wiggle: {
          '0%, 100%': { transform: 'rotate(-3deg)' },
          '50%': { transform: 'rotate(3deg)' },
        },
        pixelPulse: {
          '0%, 100%': { transform: 'scale(1)', filter: 'brightness(1)' },
          '50%': { transform: 'scale(1.05)', filter: 'brightness(1.2)' },
        },
        rotateSlow: {
          '0%': { transform: 'rotate(0deg)' },
          '100%': { transform: 'rotate(360deg)' },
        },
        scaleUp: {
          '0%': { transform: 'scale(0.9)', opacity: '0' },
          '100%': { transform: 'scale(1)', opacity: '1' },
        },
      },
      boxShadow: {
        'pixel': '4px 4px 0px 0px rgba(0, 0, 0, 0.25)',
        'pixel-lg': '8px 8px 0px 0px rgba(0, 0, 0, 0.25)',
        'neon-red': '0 0 20px rgba(255, 71, 87, 0.6)',
        'neon-blue': '0 0 20px rgba(95, 211, 243, 0.6)',
        'neon-yellow': '0 0 20px rgba(255, 217, 61, 0.6)',
      },
      backgroundImage: {
        'gradient-radial': 'radial-gradient(var(--tw-gradient-stops))',
        'dotted': 'radial-gradient(circle, #000 1px, transparent 1px)',
      },
      backgroundSize: {
        'dots': '20px 20px',
      },
    },
  },
  plugins: [],
}

