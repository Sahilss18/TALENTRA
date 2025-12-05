-- Create database
CREATE DATABASE IF NOT EXISTS portfolio_db;
USE portfolio_db;

-- Contacts table for storing contact form submissions
CREATE TABLE IF NOT EXISTS contacts (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(255) NOT NULL,
  email VARCHAR(255) NOT NULL,
  message TEXT NOT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_email (email),
  INDEX idx_created_at (created_at)
);

-- Project views tracking table
CREATE TABLE IF NOT EXISTS project_views (
  id INT AUTO_INCREMENT PRIMARY KEY,
  project_id VARCHAR(100) NOT NULL UNIQUE,
  views INT DEFAULT 0,
  last_viewed TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  INDEX idx_project_id (project_id)
);

-- Visitor analytics table (optional)
CREATE TABLE IF NOT EXISTS visitor_analytics (
  id INT AUTO_INCREMENT PRIMARY KEY,
  ip_address VARCHAR(45),
  user_agent TEXT,
  page_visited VARCHAR(255),
  visited_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  INDEX idx_visited_at (visited_at)
);

-- Sample data for testing
-- INSERT INTO contacts (name, email, message) VALUES 
-- ('Test User', 'test@example.com', 'This is a test message');
