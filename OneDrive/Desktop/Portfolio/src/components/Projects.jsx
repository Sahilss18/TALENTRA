import { motion, useInView, useScroll, useTransform } from 'framer-motion';
import { useRef, useState } from 'react';
import { ExternalLink, Github, Code2 } from 'lucide-react';
import { projects } from '../data/portfolioData';

const Projects = () => {
  const containerRef = useRef(null);
  const ref = useRef(null);
  const isInView = useInView(ref, { once: true, margin: "-100px" });
  const [selectedProject, setSelectedProject] = useState(null);

  // Track scroll progress for horizontal movement
  const { scrollYProgress } = useScroll({
    target: containerRef,
    offset: ["start start", "end end"]
  });

  // Transform vertical scroll to horizontal translate
  const x = useTransform(scrollYProgress, [0, 1], ['0%', '-75%']);

  return (
    <>
      <section 
        id="projects" 
        ref={containerRef}
        className="relative bg-[#FFF5E1] z-10"
        style={{ height: `${Math.max(300, projects.length * 60)}vh` }}
      >
        <div className="sticky top-0 h-screen overflow-hidden bg-[#FFF5E1]" ref={ref}>
          {/* Header */}
          <div className="absolute top-0 left-0 right-0 z-40 bg-gradient-to-b from-[#FFF5E1] via-[#FFF5E1] to-transparent pt-8 pb-24 pointer-events-none">
            <div className="text-left px-4 md:px-8 lg:px-16">
              <motion.h2 
                className="section-title mb-4"
                initial={{ scale: 0.5, opacity: 0 }}
                animate={isInView ? { scale: 1, opacity: 1 } : {}}
                transition={{ duration: 0.5, type: "spring", bounce: 0.4 }}
              >
                Featured <span className="gradient-text">Projects</span>
              </motion.h2>
            </div>
          </div>

          {/* Horizontal Scrolling Container */}
          <motion.div
            style={{ x }}
            className="absolute top-0 left-0 h-full flex items-center gap-8 pl-[10vw] pr-[50vw] pointer-events-auto pt-40"
          >
            {projects.map((project, index) => (
              <motion.div
                key={project.id}
                initial={{ opacity: 0, scale: 0.9 }}
                whileInView={{ opacity: 1, scale: 1 }}
                viewport={{ once: true }}
                transition={{ duration: 0.5, delay: index * 0.05 }}
                whileHover={{ scale: 1.03, rotate: 1 }}
                className="flex-shrink-0 w-[85vw] md:w-[380px] cursor-pointer graphic-card group"
                onClick={() => setSelectedProject(project)}
              >
              {/* Project Image */}
              <div className="relative h-40 bg-gradient-to-br from-primary to-secondary rounded-lg mb-3 overflow-hidden border-4 border-gray-900">
                <div className="absolute inset-0 flex items-center justify-center bg-white/90">
                  <Code2 size={56} className="text-primary group-hover:scale-110 transition-transform" />
                </div>
                <div className="absolute top-2 right-2 bg-accent-yellow text-gray-900 text-xs px-2 py-1 font-bold border-2 border-gray-900">
                  {project.date}
                </div>
              </div>

              {/* Project Info */}
              <h3 className="text-xl font-bold mb-2 text-gray-900 group-hover:text-primary transition-colors">
                {project.title}
              </h3>
              <p className="text-secondary text-sm font-bold mb-2">{project.subtitle}</p>
              <p className="text-gray-700 mb-3 text-sm line-clamp-2">{project.description}</p>

              {/* Role */}
              <div className="mb-3 inline-block">
                <span className="tag-graphic bg-[#FF6AC2] border-gray-900 text-white text-xs">
                  {project.role}
                </span>
              </div>

              {/* Technologies */}
              <div className="flex flex-wrap gap-2 mb-3">
                {project.technologies.slice(0, 4).map((tech) => (
                  <span
                    key={tech}
                    className="tag-graphic text-xs"
                  >
                    {tech}
                  </span>
                ))}
                {project.technologies.length > 4 && (
                  <span className="tag-graphic text-xs">
                    +{project.technologies.length - 4} more
                  </span>
                )}
              </div>

              {/* Links */}
              <div className="flex gap-3">
                {project.githubLink && (
                  <a
                    href={project.githubLink}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="btn-outline-graphic text-xs py-2 px-3 flex items-center gap-2"
                    onClick={(e) => e.stopPropagation()}
                  >
                    <Github size={16} />
                    <span>Code</span>
                  </a>
                )}
                {project.liveLink && (
                  <a
                    href={project.liveLink}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="btn-outline-graphic text-xs py-2 px-3 flex items-center gap-2"
                    onClick={(e) => e.stopPropagation()}
                  >
                    <ExternalLink size={16} />
                    <span>Live Demo</span>
                  </a>
                )}
              </div>
            </motion.div>
          ))}
          </motion.div>
        </div>
      </section>

      {/* Project Modal */}
      {selectedProject && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 bg-black/80 backdrop-blur-sm z-50 flex items-center justify-center p-4"
            onClick={() => setSelectedProject(null)}
          >
            <motion.div
              initial={{ scale: 0.8, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              exit={{ scale: 0.8, opacity: 0 }}
              className="bg-[#FFF5E1] rounded-2xl max-w-3xl w-full max-h-[90vh] overflow-y-auto p-8 border-4 border-gray-900 shadow-pixel-lg"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="flex justify-between items-start mb-6">
                <div>
                  <h3 className="text-3xl font-bold mb-2 text-gray-900">{selectedProject.title}</h3>
                  <p className="text-secondary font-bold">{selectedProject.subtitle}</p>
                </div>
                <button
                  onClick={() => setSelectedProject(null)}
                  className="text-gray-900 hover:text-white text-2xl font-bold border-4 border-gray-900 w-10 h-10 flex items-center justify-center bg-white hover:bg-primary transition-all"
                >
                  ×
                </button>
              </div>

              <div className="space-y-6">
                <div>
                  <h4 className="text-lg font-semibold text-primary mb-2 border-l-4 border-primary pl-3">Role</h4>
                  <p className="text-gray-700 pl-3">{selectedProject.role}</p>
                </div>

                <div>
                  <h4 className="text-lg font-semibold text-secondary mb-2 border-l-4 border-secondary pl-3">Description</h4>
                  <p className="text-gray-700 pl-3">{selectedProject.description}</p>
                </div>

                <div>
                  <h4 className="text-lg font-semibold text-accent-yellow mb-2 border-l-4 border-accent-yellow pl-3">Key Highlights</h4>
                  <ul className="list-disc list-inside space-y-2 text-gray-700 pl-3">
                    {selectedProject.highlights.map((highlight, idx) => (
                      <li key={idx}>{highlight}</li>
                    ))}
                  </ul>
                </div>

                <div>
                  <h4 className="text-lg font-semibold text-[#FF6AC2] mb-3 border-l-4 border-[#FF6AC2] pl-3">Technologies Used</h4>
                  <div className="flex flex-wrap gap-2">
                    {selectedProject.technologies.map((tech) => (
                      <span
                        key={tech}
                        className="tag-graphic"
                      >
                        {tech}
                      </span>
                    ))}
                  </div>
                </div>

                <div className="flex gap-4 pt-4">
                  {selectedProject.githubLink && (
                    <a
                      href={selectedProject.githubLink}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="btn-pixel flex items-center gap-2 justify-center"
                    >
                      <Github size={20} />
                      View Code
                    </a>
                  )}
                  {selectedProject.liveLink && (
                    <a
                      href={selectedProject.liveLink}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="btn-outline-graphic flex items-center gap-2 justify-center"
                    >
                      <ExternalLink size={20} />
                      Live Demo
                    </a>
                  )}
                </div>
              </div>
            </motion.div>
          </motion.div>
        )}
      </>
    );
  };

export default Projects;
