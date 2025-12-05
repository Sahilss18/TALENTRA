import { motion } from 'framer-motion';
import { Download, MapPin, Mail, Phone, Sparkles } from 'lucide-react';
import { FaGithub, FaLinkedin } from 'react-icons/fa';
import { personalInfo } from '../data/portfolioData';

const Hero = () => {
  return (
    <section id="home" className="min-h-screen flex items-center justify-center relative overflow-hidden pt-20 bg-[#FFF5E1]">
      {/* Decorative Background Elements */}
      <div className="absolute inset-0 deco-dots opacity-30" />
      
      {/* Floating Graphic Elements */}
      <motion.div
        className="absolute top-20 left-10 w-32 h-32 color-block-red rounded-full opacity-20"
        animate={{
          y: [0, -30, 0],
          rotate: [0, 180, 360],
        }}
        transition={{
          duration: 8,
          repeat: Infinity,
          ease: "easeInOut",
        }}
      />
      
      <motion.div
        className="absolute bottom-20 right-20 w-40 h-40 color-block-blue opacity-20"
        style={{ clipPath: 'polygon(50% 0%, 100% 50%, 50% 100%, 0% 50%)' }}
        animate={{
          y: [0, 30, 0],
          rotate: [0, -180, -360],
        }}
        transition={{
          duration: 10,
          repeat: Infinity,
          ease: "easeInOut",
        }}
      />

      <motion.div
        className="absolute top-40 right-40 w-24 h-24 color-block-yellow opacity-20"
        style={{ clipPath: 'polygon(50% 0%, 0% 100%, 100% 100%)' }}
        animate={{
          scale: [1, 1.2, 1],
          rotate: [0, 90, 0],
        }}
        transition={{
          duration: 6,
          repeat: Infinity,
          ease: "easeInOut",
        }}
      />

      <div className="section-container relative z-10">
        <div className="grid lg:grid-cols-2 gap-12 items-center">
          {/* Left Side - Main Content */}
          <motion.div
            initial={{ opacity: 0, x: -50 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ duration: 0.8 }}
            className="space-y-8"
          >
            {/* Pixel Badge */}
            <motion.div
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: 0.2 }}
              className="inline-flex items-center gap-2 bg-white px-6 py-3 border-4 border-gray-900 shadow-pixel"
            >
              <Sparkles className="text-accent" size={20} />
              <span className="font-display font-bold text-sm">Portfolio 2025</span>
            </motion.div>

            {/* Name with Graphic Style */}
            <motion.div
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: 0.3 }}
            >
              <h1 className="text-6xl md:text-8xl font-display font-black leading-none mb-4">
                <span className="inline-block bg-primary text-white px-4 py-2 border-4 border-gray-900 shadow-pixel-lg transform -rotate-1">
                  {personalInfo.name.split(' ')[0]}
                </span>
                <br />
                <span className="inline-block bg-secondary text-white px-4 py-2 border-4 border-gray-900 shadow-pixel-lg transform rotate-1 mt-4">
                  {personalInfo.name.split(' ')[1]}
                </span>
              </h1>
              
              <div className="mt-6 relative">
                <h2 className="text-3xl md:text-4xl font-display font-bold">
                  <span className="gradient-text">{personalInfo.subtitle}</span>
                </h2>
                <div className="absolute -bottom-2 left-0 w-32 h-3 bg-accent-yellow transform skew-x-12" />
              </div>
            </motion.div>

            {/* Bio with Graphic Box */}
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              transition={{ delay: 0.5 }}
              className="bg-white p-6 border-4 border-gray-900 shadow-pixel relative overflow-hidden"
            >
              <div className="absolute top-0 right-0 w-20 h-20 bg-accent-pink opacity-20" 
                   style={{ clipPath: 'polygon(100% 0, 0 0, 100% 100%)' }} />
              <p className="text-lg text-gray-700 leading-relaxed font-body relative z-10">
                {personalInfo.bio}
              </p>
            </motion.div>

            {/* Contact Info Tags */}
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              transition={{ delay: 0.6 }}
              className="flex flex-wrap gap-3"
            >
              <div className="tag-graphic">
                <MapPin size={16} className="inline mr-2 text-primary" />
                {personalInfo.location}
              </div>
              <div className="tag-graphic">
                <Mail size={16} className="inline mr-2 text-secondary" />
                {personalInfo.email}
              </div>
              <div className="tag-graphic">
                <Phone size={16} className="inline mr-2 text-accent" />
                {personalInfo.phone}
              </div>
            </motion.div>

            {/* CTA Buttons */}
            <motion.div
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: 0.7 }}
              className="flex flex-wrap gap-4"
            >
              <a href={personalInfo.resumeLink} download className="btn-pixel inline-flex items-center gap-3">
                <Download size={20} />
                <span>Download CV</span>
              </a>
              <a href="#contact" className="btn-outline-graphic">
                Let's Talk!
              </a>
            </motion.div>

            {/* Social Links with Graphic Style */}
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              transition={{ delay: 0.8 }}
              className="flex gap-4"
            >
              <motion.a
                href={`https://github.com/${personalInfo.github}`}
                target="_blank"
                rel="noopener noreferrer"
                whileHover={{ scale: 1.1, rotate: 5 }}
                whileTap={{ scale: 0.95 }}
                className="w-14 h-14 bg-gray-900 text-white flex items-center justify-center border-4 border-gray-900 shadow-pixel hover:shadow-pixel-lg transition-all"
              >
                <FaGithub size={28} />
              </motion.a>
              <motion.a
                href={`https://linkedin.com/in/${personalInfo.linkedin}`}
                target="_blank"
                rel="noopener noreferrer"
                whileHover={{ scale: 1.1, rotate: -5 }}
                whileTap={{ scale: 0.95 }}
                className="w-14 h-14 bg-pixel-blue text-white flex items-center justify-center border-4 border-gray-900 shadow-pixel hover:shadow-pixel-lg transition-all"
              >
                <FaLinkedin size={28} />
              </motion.a>
            </motion.div>
          </motion.div>

          {/* Right Side - Graphic Illustration */}
          <motion.div
            initial={{ opacity: 0, scale: 0.8 }}
            animate={{ opacity: 1, scale: 1 }}
            transition={{ duration: 0.8, delay: 0.3 }}
            className="relative hidden lg:block"
          >
            <div className="relative w-full h-[600px]">
              {/* Main Graphic Box */}
              <motion.div
                className="absolute inset-0 bg-white border-4 border-gray-900 shadow-pixel-lg p-8 overflow-hidden"
                animate={{ y: [0, -10, 0] }}
                transition={{ duration: 4, repeat: Infinity, ease: "easeInOut" }}
              >
                {/* Decorative Header */}
                <div className="flex gap-2 mb-6">
                  <div className="w-4 h-4 bg-primary border-2 border-gray-900" />
                  <div className="w-4 h-4 bg-accent-yellow border-2 border-gray-900" />
                  <div className="w-4 h-4 bg-secondary border-2 border-gray-900" />
                </div>

                {/* Code-like Graphic Elements */}
                <div className="space-y-4 font-pixel text-xs">
                  {['<Portfolio>', '  name: "Sahil"', '  role: "Developer"', '  passion: "Design"', '  skills: [', '    "React",', '    "UI/UX",', '    "AI/ML"', '  ]', '</Portfolio>'].map((line, index) => (
                    <motion.div
                      key={index}
                      initial={{ opacity: 0, x: -20 }}
                      animate={{ opacity: 1, x: 0 }}
                      transition={{ delay: 1 + index * 0.1 }}
                      className="flex items-center gap-2"
                    >
                      <span className="text-accent">{'>>'}</span>
                      <span className="text-gray-700">{line}</span>
                    </motion.div>
                  ))}
                </div>

                {/* Decorative Shapes */}
                <div className="absolute bottom-10 right-10 space-y-3">
                  <motion.div
                    className="w-16 h-16 bg-primary border-4 border-gray-900"
                    animate={{ rotate: [0, 90, 0] }}
                    transition={{ duration: 3, repeat: Infinity }}
                  />
                  <motion.div
                    className="w-12 h-12 bg-accent-yellow border-4 border-gray-900 -ml-6"
                    animate={{ rotate: [0, -90, 0] }}
                    transition={{ duration: 3, repeat: Infinity, delay: 0.5 }}
                  />
                </div>

                {/* Corner Accent */}
                <div className="absolute top-0 right-0 w-32 h-32 bg-gradient-to-br from-accent-pink to-transparent opacity-30" 
                     style={{ clipPath: 'polygon(100% 0, 0 0, 100% 100%)' }} />
              </motion.div>

              {/* Floating Labels */}
              <motion.div
                className="absolute -top-6 -left-6 bg-accent-yellow px-4 py-2 border-4 border-gray-900 shadow-pixel font-display font-bold transform -rotate-6"
                animate={{ rotate: [-6, -4, -6] }}
                transition={{ duration: 2, repeat: Infinity }}
              >
                Creative
              </motion.div>

              <motion.div
                className="absolute -bottom-6 -right-6 bg-secondary px-4 py-2 border-4 border-gray-900 shadow-pixel font-display font-bold transform rotate-6"
                animate={{ rotate: [6, 4, 6] }}
                transition={{ duration: 2, repeat: Infinity }}
              >
                Innovative
              </motion.div>
            </div>
          </motion.div>
        </div>

        {/* Scroll Indicator */}
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ delay: 1.5 }}
          className="absolute bottom-10 left-1/2 transform -translate-x-1/2"
        >
          <motion.div
            animate={{ y: [0, 10, 0] }}
            transition={{ duration: 1.5, repeat: Infinity }}
            className="flex flex-col items-center gap-2"
          >
            <span className="font-display text-sm font-bold">Scroll</span>
            <div className="w-6 h-10 border-4 border-gray-900 rounded-full flex items-start justify-center p-2 bg-white">
              <motion.div className="w-2 h-2 bg-primary rounded-full" />
            </div>
          </motion.div>
        </motion.div>
      </div>
    </section>
  );
};

export default Hero;
