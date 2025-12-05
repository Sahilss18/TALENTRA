import { motion, useInView } from 'framer-motion';
import { useRef } from 'react';
import { Trophy, Award, Star, Medal, Users } from 'lucide-react';
import { achievements, certificates } from '../data/portfolioData';

const Achievements = () => {
  const ref = useRef(null);
  const isInView = useInView(ref, { once: true, margin: "-100px" });

  const iconMap = {
    trophy: Trophy,
    award: Award,
    star: Star,
    medal: Medal,
    users: Users,
  };

  return (
    <section id="achievements" className="section-container" ref={ref}>
      <motion.div
        initial={{ opacity: 0, y: 50 }}
        animate={isInView ? { opacity: 1, y: 0 } : {}}
        transition={{ duration: 0.6 }}
      >
        <h2 className="section-title text-left mb-4">
          Achievements & <span className="gradient-text">Recognition</span>
        </h2>
        <p className="text-left text-gray-600 mb-12 max-w-2xl text-lg">
          Awards, competitions, and certifications that showcase my dedication and expertise.
        </p>

        {/* Achievements */}
        <div className="mb-16">
          <h3 className="text-2xl md:text-3xl font-bold mb-8 flex items-center gap-3">
            <div className="p-3 bg-accent-yellow border-4 border-gray-900">
              <Trophy className="text-white" size={32} />
            </div>
            <span className="text-gray-900">Achievements</span>
          </h3>

          <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-6">
            {achievements.map((achievement, index) => {
              const Icon = iconMap[achievement.icon] || Trophy;
              return (
                <motion.div
                  key={achievement.id}
                  initial={{ opacity: 0, scale: 0.8 }}
                  animate={isInView ? { opacity: 1, scale: 1 } : {}}
                  transition={{ duration: 0.5, delay: index * 0.1 }}
                  whileHover={{ scale: 1.05 }}
                  className="graphic-card relative overflow-hidden"
                >
                  
                  <div className="relative">
                    <div className="flex items-start justify-between mb-4">
                      <div className="p-3 bg-primary border-4 border-gray-900">
                        <Icon className="text-white" size={28} />
                      </div>
                      <span className="tag-graphic text-xs bg-accent-yellow border-accent-yellow">
                        {achievement.date}
                      </span>
                    </div>
                    
                    <h4 className="text-lg font-bold mb-2 text-primary">
                      {achievement.title}
                    </h4>
                    <p className="text-gray-700 text-sm">
                      {achievement.description}
                    </p>
                  </div>
                </motion.div>
              );
            })}
          </div>
        </div>

        {/* Certificates */}
        <div>
          <h3 className="text-2xl md:text-3xl font-bold mb-8 flex items-center gap-3">
            <div className="p-3 bg-secondary border-4 border-gray-900">
              <Award className="text-white" size={32} />
            </div>
            <span className="text-gray-900">Certificates</span>
            <span className="text-gray-900">Certifications</span>
          </h3>

          <div className="grid md:grid-cols-2 gap-6">
            {certificates.map((cert, index) => (
              <motion.div
                key={cert.id}
                initial={{ opacity: 0, x: -50 }}
                animate={isInView ? { opacity: 1, x: 0 } : {}}
                transition={{ duration: 0.5, delay: index * 0.1 }}
                className="graphic-card hover:scale-[1.02] transition-transform"
              >
                <div className="flex items-start justify-between mb-3">
                  <div className="flex-1">
                    <h4 className="text-xl font-bold mb-1 text-gray-900">{cert.title}</h4>
                    <p className="text-secondary text-sm font-bold">{cert.issuer}</p>
                  </div>
                  <span className="tag-graphic text-xs bg-secondary border-secondary text-white">
                    {cert.date}
                  </span>
                </div>

                {cert.skills && (
                  <div className="flex flex-wrap gap-2 mt-3">
                    {cert.skills.map((skill) => (
                      <span
                        key={skill}
                        className="tag-graphic text-xs"
                      >
                        {skill}
                      </span>
                    ))}
                  </div>
                )}

                {cert.credentialLink && (
                  <a
                    href={cert.credentialLink}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-2 mt-4 btn-outline-graphic text-sm px-4 py-2"
                  >
                    View Credential →
                  </a>
                )}
              </motion.div>
            ))}
          </div>
        </div>

        {/* Stats Section */}
        <motion.div
          initial={{ opacity: 0, y: 30 }}
          animate={isInView ? { opacity: 1, y: 0 } : {}}
          transition={{ duration: 0.6, delay: 0.8 }}
          className="mt-12 grid grid-cols-2 md:grid-cols-4 gap-6"
        >
          {[
            { label: 'Total Achievements', value: achievements.length, icon: Trophy, color: 'bg-primary' },
            { label: 'Certifications', value: certificates.length, icon: Award, color: 'bg-secondary' },
            { label: 'Hackathon Wins', value: '3', icon: Star, color: 'bg-accent-yellow' },
            { label: 'Club Memberships', value: '1+', icon: Users, color: 'bg-[#FF6AC2]' },
          ].map((stat, index) => {
            const Icon = stat.icon;
            return (
              <motion.div
                key={stat.label}
                initial={{ opacity: 0, scale: 0.8 }}
                animate={isInView ? { opacity: 1, scale: 1 } : {}}
                transition={{ duration: 0.4, delay: 1 + index * 0.1 }}
                whileHover={{ scale: 1.05 }}
                className="text-center p-6 graphic-card"
              >
                <div className={`${stat.color} border-4 border-gray-900 p-3 inline-block mb-3`}>
                  <Icon className="text-white" size={32} />
                </div>
                <div className={`text-3xl md:text-4xl font-bold mb-2 ${stat.color} text-white px-4 py-2 border-4 border-gray-900 inline-block`}>
                  {stat.value}
                </div>
                <div className="text-gray-600 text-sm font-medium mt-4">{stat.label}</div>
              </motion.div>
            );
          })}
        </motion.div>
      </motion.div>
    </section>
  );
};

export default Achievements;
