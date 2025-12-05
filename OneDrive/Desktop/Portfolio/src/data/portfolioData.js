// Portfolio Data - Easy to update and maintain
export const personalInfo = {
  name: "Sahil Singh",
  title: "Computer Science Engineer",
  subtitle: "Developer & Solution Designer",
  location: "Chennai, Tamil Nadu",
  phone: "+8617888597",
  email: "sahilsingss18@gmail.com",
  linkedin: "sahilsingh18",
  github: "Sahilss18",
  bio: "Passionate developer and problem solver with expertise in full-stack development, AI/ML, and IoT solutions. Currently pursuing B.Tech in Computer Science with a CGPA of 9.3.",
  resumeLink: "/resume.pdf", // Add your resume PDF to the public folder
};

export const education = [
  {
    id: 1,
    institution: "SRM Institute of Science and Technology",
    degree: "B.Tech - Computer Science and Engineering",
    duration: "June 2023 - May 2027",
    grade: "CGPA - 9.3",
    location: "Chennai, India",
  },
  {
    id: 2,
    institution: "Purv International School",
    degree: "12th CBSE - Computer Science",
    duration: "June 2021 - July 2022",
    grade: "Percentage - 71%",
    location: "Durgapur, West Bengal, India",
  },
  {
    id: 3,
    institution: "Purv International School",
    degree: "10th CBSE - Science",
    duration: "June 2020 - July 2021",
    grade: "Percentage - 74%",
    location: "Durgapur, West Bengal, India",
  },
];

export const skills = {
  technical: [
    "Java", "Python", "C", "C++", "HTML & CSS", 
    "JavaScript", "React.js", "SQL", "Node.js"
  ],
  frameworks: [
    "Scrum", "Agile", "Linux", "GitHub", "MS Excel", 
    "MS PowerPoint", "MS Word", "Azure", "Power BI", "Figma", "MongoDB"
  ],
  soft: [
    "Leadership", "Team Management", "Communication", 
    "Problem Solving", "Analytical Thinking", "Adaptability", 
    "Presentation Skills", "Growth Mindset"
  ],
};

export const projects = [
  {
    id: 1,
    title: "Reportly",
    subtitle: "Smart Civic Issue Reporting Platform",
    date: "September 2025",
    description: "Led end-to-end development of a civic-tech platform enabling citizens to report municipal issues, aligning technical features with business goals.",
    role: "Project Lead & Product Manager",
    technologies: ["React", "Node.js", "MongoDB", "Express", "Google Maps API"],
    highlights: [
      "Managed cross-functional teams with strong leadership and communication",
      "Implemented real-time issue tracking and notification system",
      "Integrated geolocation for accurate issue reporting",
    ],
    githubLink: "https://github.com/Sahilss18/reportly", // Update with actual link
    liveLink: "", // Update with actual link
    image: "/projects/reportly.jpg", // Add project images to public/projects folder
  },
  {
    id: 2,
    title: "OnBoardX",
    subtitle: "IoT Vehicle Monitoring & Emergency Alert System",
    date: "March 2025",
    description: "Developed a real-time IoT system that alerts hospitals and ambulances during major accidents, providing proactive solutions.",
    role: "Project Lead & Technical Integrator",
    technologies: ["IoT", "Python", "Firebase", "React", "Arduino"],
    highlights: [
      "Integrated hardware-software components for real-time monitoring",
      "Applied cloud and real-time data processing for timely alerts",
      "Coordinated cross-functional development teams",
    ],
    githubLink: "https://github.com/Sahilss18/onboardx",
    liveLink: "",
    image: "/projects/onboardx.jpg",
  },
  {
    id: 3,
    title: "BrokenNews",
    subtitle: "Fake News Detection Platform",
    date: "January 2025",
    description: "Designed an AI/ML platform to verify news credibility using datasets and trusted sources, ensuring trustworthy output for users.",
    role: "Developer & Data Analyst",
    technologies: ["Python", "Machine Learning", "NLP", "Flask", "React"],
    highlights: [
      "Implemented ML models for news credibility verification",
      "Processed large datasets for accurate predictions",
      "Built user-friendly interface for news verification",
    ],
    githubLink: "https://github.com/Sahilss18/brokennews",
    liveLink: "",
    image: "/projects/brokennews.jpg",
  },
  {
    id: 4,
    title: "NumScan",
    subtitle: "Live Vehicle Number Plate Scanner",
    date: "April 2024",
    description: "Built a real-time vehicle number plate recognition system to fetch vehicle details, ensuring system reliability and usability.",
    role: "Developer & Solution Designer",
    technologies: ["Python", "OpenCV", "OCR", "Flask", "React"],
    highlights: [
      "Implemented real-time image processing and OCR",
      "Integrated with vehicle database for instant lookup",
      "Optimized for various lighting and angle conditions",
    ],
    githubLink: "https://github.com/Sahilss18/numscan",
    liveLink: "",
    image: "/projects/numscan.jpg",
  },
];

export const achievements = [
  {
    id: 1,
    title: "3rd Runner-Up at EnduraVerse'25",
    description: "Among 12,000+ candidates at Endurance Technology",
    date: "2025",
    icon: "trophy",
  },
  {
    id: 2,
    title: "Special Mention - Producting 101 Hackathon",
    description: "Recognized for innovative product development",
    date: "2025",
    icon: "award",
  },
  {
    id: 3,
    title: "Best Implementation Award",
    description: "Ecovation24 for sustainable technology solution",
    date: "2024",
    icon: "star",
  },
  {
    id: 4,
    title: "39th Rank Holder at SRMJEE",
    description: "Entrance examination achievement",
    date: "2023",
    icon: "medal",
  },
  {
    id: 5,
    title: "IEEE Club Member",
    description: "Technical and R&D team member for 1 year",
    date: "2024-2025",
    icon: "users",
  },
];

export const certificates = [
  {
    id: 1,
    title: "Programming in Java",
    issuer: "NPTEL",
    date: "2024",
    credentialLink: "",
  },
  {
    id: 2,
    title: "Python, C, C++ - Certificate of Completion",
    issuer: "Udemy",
    date: "2024",
    credentialLink: "",
  },
  {
    id: 3,
    title: "GenAI StudyJam",
    issuer: "Google",
    date: "2024",
    credentialLink: "",
  },
  {
    id: 4,
    title: "Certificate of Merit in UI/UX",
    issuer: "Industry Certification",
    date: "2024",
    skills: ["Figma", "MongoDB", "Node.js"],
    credentialLink: "",
  },
];

export const socialLinks = [
  {
    id: 1,
    name: "GitHub",
    url: "https://github.com/Sahilss18",
    icon: "github",
  },
  {
    id: 2,
    name: "LinkedIn",
    url: "https://linkedin.com/in/sahilsingh18",
    icon: "linkedin",
  },
  {
    id: 3,
    name: "Email",
    url: "mailto:sahilsingss18@gmail.com",
    icon: "mail",
  },
  {
    id: 4,
    name: "Phone",
    url: "tel:+8617888597",
    icon: "phone",
  },
];
