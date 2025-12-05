import { motion } from 'framer-motion';
import { useInView } from 'framer-motion';
import { useRef } from 'react';
import { GraduationCap, Calendar, MapPin, Award } from 'lucide-react';
import { education } from '../data/portfolioData';

const About = () => {
  const ref = useRef(null);
  const isInView = useInView(ref, { once: true, margin: "-100px" });

  return (
    <section id="about" className="section-container" ref={ref}>
      <motion.div
        initial={{ opacity: 0, y: 50 }}
        animate={isInView ? { opacity: 1, y: 0 } : {}}
        transition={{ duration: 0.6 }}
      >
        <h2 className="section-title text-left mb-4">
          About <span className="gradient-text">Me</span>
        </h2>
        <p className="text-left text-gray-600 mb-12 max-w-2xl text-lg">
          Passionate about technology and innovation, constantly learning and building solutions that make a difference.
        </p>

        {/* Education Timeline */}
        <div className="max-w-4xl mx-auto">
          <h3 className="text-2xl md:text-3xl font-bold mb-8 flex items-center gap-3">
            <div className="p-3 bg-primary border-4 border-gray-900">
              <GraduationCap className="text-white" size={32} />
            </div>
            <span className="text-gray-900">Education</span>
          </h3>

          <div className="space-y-6">
            {education.map((edu, index) => (
              <motion.div
                key={edu.id}
                initial={{ opacity: 0, x: -50 }}
                animate={isInView ? { opacity: 1, x: 0 } : {}}
                transition={{ duration: 0.6, delay: index * 0.2 }}
                className="graphic-card hover:scale-[1.02] transition-transform"
              >
                <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
                  <div className="flex-1">
                    <h4 className="text-xl md:text-2xl font-bold text-primary mb-2">
                      {edu.institution}
                    </h4>
                    <p className="text-lg text-gray-900 font-medium mb-2">{edu.degree}</p>
                    <div className="flex flex-wrap gap-4 text-gray-600 text-sm">
                      <div className="flex items-center gap-2">
                        <Calendar size={16} className="text-secondary" />
                        <span>{edu.duration}</span>
                      </div>
                      <div className="flex items-center gap-2">
                        <MapPin size={16} className="text-secondary" />
                        <span>{edu.location}</span>
                      </div>
                    </div>
                  </div>
                  <div className="tag-graphic bg-accent-yellow border-accent-yellow">
                    <Award className="inline-block mr-2" size={20} />
                    <span className="font-bold">{edu.grade}</span>
                  </div>
                </div>
              </motion.div>
            ))}
          </div>
        </div>

        {/* Additional Info */}
        <motion.div
          initial={{ opacity: 0, y: 30 }}
          animate={isInView ? { opacity: 1, y: 0 } : {}}
          transition={{ duration: 0.6, delay: 0.8 }}
          className="mt-12 p-8 bg-gradient-to-r from-primary/10 to-secondary/10 rounded-2xl border border-primary/30"
        >
          <h3 className="text-2xl font-bold mb-4 gradient-text">Philosophy</h3>
          <p className="text-light/80 leading-relaxed text-lg">
            I believe in continuous learning and applying knowledge to solve real-world problems. 
            My approach combines technical expertise with strong leadership and communication skills, 
            enabling me to lead cross-functional teams and deliver innovative solutions that create meaningful impact.
          </p>
        </motion.div>
      </motion.div>
    </section>
  );
};

export default About;
