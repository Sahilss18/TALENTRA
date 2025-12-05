# 🚀 Modern Portfolio Website

A stunning, fully responsive portfolio website built with React, Tailwind CSS, and Framer Motion. Features smooth animations, dynamic content management, and mobile-first design.

![Portfolio Preview](./preview.png)

## ✨ Features

- 🎨 **Modern Design** - Clean, professional UI with gradient effects and smooth animations
- 📱 **Fully Responsive** - Optimized for all devices (mobile, tablet, desktop)
- ⚡ **Fast Performance** - Built with Vite for lightning-fast load times
- 🎭 **Smooth Animations** - Powered by Framer Motion for engaging user experience
- 🔧 **Easy to Update** - Centralized data management for quick content updates
- 🎯 **SEO Optimized** - Meta tags and semantic HTML for better search visibility

## 🛠️ Tech Stack

- **React 19** - Modern UI library
- **Tailwind CSS** - Utility-first CSS framework
- **Framer Motion** - Animation library
- **Vite** - Next-generation build tool
- **Lucide Icons & React Icons** - Beautiful icon sets

## 📋 Prerequisites

- Node.js (v18 or higher)
- npm or yarn

## 🚀 Getting Started

1. **Clone the repository**
   \`\`\`bash
   git clone https://github.com/Sahilss18/portfolio.git
   cd portfolio
   \`\`\`

2. **Install dependencies**
   \`\`\`bash
   npm install
   \`\`\`

3. **Start the development server**
   \`\`\`bash
   npm run dev
   \`\`\`

4. **Open your browser**
   Navigate to \`http://localhost:5173\`

## 📝 How to Update Your Portfolio

### 1. Personal Information
Edit \`src/data/portfolioData.js\` and update the \`personalInfo\` object:

\`\`\`javascript
export const personalInfo = {
  name: "Your Name",
  title: "Your Title",
  email: "your.email@example.com",
  // ... update other fields
};
\`\`\`

### 2. Add New Projects
In \`src/data/portfolioData.js\`, add a new project to the \`projects\` array:

\`\`\`javascript
{
  id: 5, // Increment the ID
  title: "New Project",
  subtitle: "Project Subtitle",
  date: "Month Year",
  description: "Project description...",
  role: "Your Role",
  technologies: ["Tech1", "Tech2"],
  highlights: [
    "Achievement 1",
    "Achievement 2",
  ],
  githubLink: "https://github.com/username/repo",
  liveLink: "https://project-demo.com",
  image: "/projects/project-name.jpg",
}
\`\`\`

### 3. Update Skills
Modify the \`skills\` object in \`portfolioData.js\`:

\`\`\`javascript
export const skills = {
  technical: ["Skill1", "Skill2", ...],
  frameworks: ["Tool1", "Tool2", ...],
  soft: ["Skill1", "Skill2", ...],
};
\`\`\`

### 4. Add Achievements
Add to the \`achievements\` array:

\`\`\`javascript
{
  id: 6,
  title: "Achievement Title",
  description: "Description of achievement",
  date: "2025",
  icon: "trophy", // Options: trophy, award, star, medal, users
}
\`\`\`

### 5. Add Certificates
Add to the \`certificates\` array:

\`\`\`javascript
{
  id: 5,
  title: "Certificate Name",
  issuer: "Issuing Organization",
  date: "2025",
  skills: ["Skill1", "Skill2"],
  credentialLink: "https://credential-url.com",
}
\`\`\`

### 6. Update Education
Modify the \`education\` array with your educational background.

### 7. Add Your Resume
Place your resume PDF in the \`public\` folder and update the link in \`personalInfo.resumeLink\`.

## 🎨 Customization

### Colors
Update colors in \`tailwind.config.js\`:

\`\`\`javascript
theme: {
  extend: {
    colors: {
      primary: '#FF6B6B',    // Change this
      secondary: '#4ECDC4',  // Change this
      accent: '#FFE66D',     // Change this
      // ...
    },
  },
},
\`\`\`

### Animations
Customize animations in \`tailwind.config.js\` or create new ones.

## 📦 Building for Production

\`\`\`bash
npm run build
\`\`\`

The optimized production build will be in the \`dist\` folder.

## 🚀 Deployment

### Vercel (Recommended)
1. Push your code to GitHub
2. Import project to Vercel
3. Deploy automatically

### Netlify
1. Push to GitHub
2. Connect to Netlify
3. Deploy

### GitHub Pages
\`\`\`bash
npm run build
# Deploy the dist folder to gh-pages branch
\`\`\`

## 📁 Project Structure

\`\`\`
portfolio/
├── public/
│   ├── projects/          # Project images
│   └── resume.pdf         # Your resume
├── src/
│   ├── components/
│   │   ├── Navbar.jsx
│   │   ├── Hero.jsx
│   │   ├── About.jsx
│   │   ├── Skills.jsx
│   │   ├── Projects.jsx
│   │   ├── Achievements.jsx
│   │   ├── Contact.jsx
│   │   └── Footer.jsx
│   ├── data/
│   │   └── portfolioData.js  # 📝 Update your content here!
│   ├── App.jsx
│   ├── main.jsx
│   └── index.css
├── index.html
├── tailwind.config.js
└── package.json
\`\`\`

## 🎯 Key Features Explained

### Dynamic Content Management
All content is managed through \`portfolioData.js\`, making it easy to update without touching component code.

### Responsive Design
- Mobile-first approach
- Breakpoints: sm (640px), md (768px), lg (1024px), xl (1280px)
- Tested on multiple devices

### Animations
- Scroll-triggered animations using Framer Motion
- Hover effects on interactive elements
- Smooth page transitions

### Contact Form
Currently configured with client-side validation. To make it functional:
1. Set up a backend API (Node.js, Firebase, etc.)
2. Update the \`handleSubmit\` function in \`Contact.jsx\`
3. Or use services like Formspree, EmailJS, or Netlify Forms

## 🐛 Troubleshooting

### Port already in use
\`\`\`bash
# Kill process on port 5173
npx kill-port 5173
# Then run dev server again
npm run dev
\`\`\`

### Styling issues
\`\`\`bash
# Clear cache and rebuild
rm -rf node_modules
npm install
npm run dev
\`\`\`

## 📄 License

MIT License - feel free to use this template for your own portfolio!

## 👤 Author

**Sahil Singh**
- GitHub: [@Sahilss18](https://github.com/Sahilss18)
- LinkedIn: [sahilsingh18](https://linkedin.com/in/sahilsingh18)
- Email: sahilsingss18@gmail.com

## 🙏 Acknowledgments

- Design inspiration from modern portfolio trends
- Icons from Lucide and React Icons
- Animations powered by Framer Motion

---

⭐ If you found this helpful, please give it a star!

**Happy coding! 🚀**
