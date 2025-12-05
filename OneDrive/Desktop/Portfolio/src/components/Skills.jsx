import { motion, useInView } from 'framer-motion';
import { useRef } from 'react';
import { Code, Wrench, Users } from 'lucide-react';
import { skills } from '../data/portfolioData';

const Skills = () => {
  const ref = useRef(null);
  const isInView = useInView(ref, { once: true, margin: "-100px" });

  const skillCategories = [
    {
      title: 'Technical Skills',
      icon: <Code className="text-white" size={28} />,
      items: skills.technical,
      bgColor: 'bg-primary',
    },
    {
      title: 'Frameworks & Tools',
      icon: <Wrench className="text-white" size={28} />,
      items: skills.frameworks,
      bgColor: 'bg-secondary',
    },
    {
      title: 'Soft Skills',
      icon: <Users className="text-white" size={28} />,
      items: skills.soft,
      bgColor: 'bg-accent-yellow',
    },
  ];

  return (
    <section id="skills" className="section-container" ref={ref}>
      <motion.div
        initial={{ opacity: 0, y: 50 }}
        animate={isInView ? { opacity: 1, y: 0 } : {}}
        transition={{ duration: 0.6 }}
      >
        <h2 className="section-title text-left mb-4">
          Skills & <span className="gradient-text">Expertise</span>
        </h2>
        <p className="text-left text-gray-600 mb-12 max-w-2xl text-lg">
          A diverse skill set combining technical proficiency with strong interpersonal abilities.
        </p>

        <div className="grid md:grid-cols-3 gap-8">
          {skillCategories.map((category, categoryIndex) => (
            <motion.div
              key={category.title}
              initial={{ opacity: 0, y: 50 }}
              animate={isInView ? { opacity: 1, y: 0 } : {}}
              transition={{ duration: 0.6, delay: categoryIndex * 0.2 }}
              className="graphic-card"
            >
              <div className="flex items-center gap-3 mb-6">
                <div className={`p-3 ${category.bgColor} border-4 border-gray-900`}>
                  {category.icon}
                </div>
                <h3 className="text-xl md:text-2xl font-bold text-gray-900">{category.title}</h3>
              </div>

              <div className="flex flex-wrap gap-2">
                {category.items.map((skill, index) => (
                  <motion.span
                    key={skill}
                    initial={{ opacity: 0, scale: 0.8 }}
                    animate={isInView ? { opacity: 1, scale: 1 } : {}}
                    transition={{ duration: 0.3, delay: categoryIndex * 0.2 + index * 0.05 }}
                    whileHover={{ scale: 1.1, y: -5 }}
                    className="tag-graphic"
                  >
                    {skill}
                  </motion.span>
                ))}
              </div>
            </motion.div>
          ))}
        </div>

        {/* Skill Stats */}
        <motion.div
          initial={{ opacity: 0, y: 30 }}
          animate={isInView ? { opacity: 1, y: 0 } : {}}
          transition={{ duration: 0.6, delay: 0.8 }}
          className="mt-12 grid grid-cols-2 md:grid-cols-4 gap-6"
        >
          {[
            { label: 'Programming Languages', value: '9+', color: 'bg-primary' },
            { label: 'Frameworks & Tools', value: '15+', color: 'bg-secondary' },
            { label: 'Projects Completed', value: '10+', color: 'bg-accent-yellow' },
            { label: 'Certifications', value: '5+', color: 'bg-[#FF6AC2]' },
          ].map((stat, index) => (
            <motion.div
              key={stat.label}
              initial={{ opacity: 0, scale: 0.8 }}
              animate={isInView ? { opacity: 1, scale: 1 } : {}}
              transition={{ duration: 0.4, delay: 1 + index * 0.1 }}
              className="text-center p-6 bg-white border-4 border-gray-900 shadow-pixel"
            >
              <div className={`text-3xl md:text-4xl font-bold mb-2 ${stat.color} text-white px-4 py-2 border-4 border-gray-900 inline-block`}>
                {stat.value}
              </div>
              <div className="text-gray-600 text-sm font-medium mt-4">{stat.label}</div>
            </motion.div>
          ))}
        </motion.div>
      </motion.div>
    </section>
  );
};

export default Skills;
