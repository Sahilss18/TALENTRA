import { motion } from 'framer-motion';
import { FaGithub, FaLinkedin, FaEnvelope, FaHeart } from 'react-icons/fa';
import { personalInfo } from '../data/portfolioData';

const Footer = () => {
  const currentYear = new Date().getFullYear();

  const quickLinks = [
    { name: 'Home', href: '#home' },
    { name: 'About', href: '#about' },
    { name: 'Projects', href: '#projects' },
    { name: 'Contact', href: '#contact' },
  ];

  return (
    <footer className="bg-gray-900 border-t-4 border-gray-900">
      <div className="section-container py-12">
        <div className="grid md:grid-cols-3 gap-8 mb-8">
          {/* Brand */}
          <div>
            <h3 className="text-2xl font-bold gradient-text mb-4">&lt;SS/&gt;</h3>
            <p className="text-white/80 mb-4">
              Building innovative solutions and creating meaningful impact through technology.
            </p>
            <div className="flex gap-4">
              <motion.a
                href={`https://github.com/${personalInfo.github}`}
                target="_blank"
                rel="noopener noreferrer"
                whileHover={{ scale: 1.2 }}
                className="p-3 bg-white border-4 border-white hover:bg-accent-yellow transition-colors"
              >
                <FaGithub size={24} className="text-gray-900" />
              </motion.a>
              <motion.a
                href={`https://linkedin.com/in/${personalInfo.linkedin}`}
                target="_blank"
                rel="noopener noreferrer"
                whileHover={{ scale: 1.2 }}
                className="p-3 bg-white border-4 border-white hover:bg-secondary transition-colors"
              >
                <FaLinkedin size={24} className="text-gray-900" />
              </motion.a>
              <motion.a
                href={`mailto:${personalInfo.email}`}
                whileHover={{ scale: 1.2 }}
                className="p-3 bg-white border-4 border-white hover:bg-primary transition-colors"
              >
                <FaEnvelope size={24} className="text-gray-900" />
              </motion.a>
            </div>
          </div>

          {/* Quick Links */}
          <div>
            <h4 className="text-lg font-bold mb-4 text-white">Quick Links</h4>
            <ul className="space-y-2">
              {quickLinks.map((link) => (
                <li key={link.name}>
                  <a
                    href={link.href}
                    className="text-white/80 hover:text-accent-yellow transition-colors inline-block font-medium"
                  >
                    → {link.name}
                  </a>
                </li>
              ))}
            </ul>
          </div>

          {/* Contact Info */}
          <div>
            <h4 className="text-lg font-bold mb-4 text-white">Get In Touch</h4>
            <ul className="space-y-2 text-white/80">
              <li>
                <a href={`mailto:${personalInfo.email}`} className="hover:text-accent-yellow transition-colors">
                  ✉ {personalInfo.email}
                </a>
              </li>
              <li>
                <a href={`tel:${personalInfo.phone}`} className="hover:text-accent-yellow transition-colors">
                  📞 {personalInfo.phone}
                </a>
              </li>
              <li>📍 {personalInfo.location}</li>
            </ul>
          </div>
        </div>

        {/* Copyright */}
        <div className="pt-8 border-t-4 border-white/20">
          <p className="text-center text-white/80 flex items-center justify-center gap-2 font-medium">
            © {currentYear} {personalInfo.name}. Made with{' '}
            <FaHeart className="text-primary animate-pulse" /> using React & Tailwind CSS
          </p>
        </div>
      </div>
    </footer>
  );
};

export default Footer;
