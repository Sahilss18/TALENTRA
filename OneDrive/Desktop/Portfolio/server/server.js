import express from 'express';
import cors from 'cors';
import dotenv from 'dotenv';
import pool from './db.js';

dotenv.config();

const app = express();
const PORT = process.env.PORT || 5000;

// Middleware
app.use(cors());
app.use(express.json());
app.use(express.urlencoded({ extended: true }));

// Routes

// Root route
app.get('/', (req, res) => {
  res.json({ 
    message: 'Portfolio API Server',
    version: '1.0.0',
    endpoints: {
      health: 'GET /api/health',
      contact: 'POST /api/contact',
      contacts: 'GET /api/contacts',
      projectView: 'POST /api/projects/:id/view',
      projectViews: 'GET /api/projects/views'
    }
  });
});

// Health check
app.get('/api/health', (req, res) => {
  res.json({ status: 'OK', message: 'Server is running' });
});

// Submit contact form
app.post('/api/contact', async (req, res) => {
  try {
    const { name, email, message } = req.body;

    if (!name || !email || !message) {
      return res.status(400).json({ 
        success: false, 
        message: 'All fields are required' 
      });
    }

    const query = 'INSERT INTO contacts (name, email, message) VALUES (?, ?, ?)';
    const [result] = await pool.execute(query, [name, email, message]);

    res.status(201).json({ 
      success: true, 
      message: 'Message sent successfully!',
      id: result.insertId 
    });
  } catch (error) {
    console.error('Error saving contact:', error);
    res.status(500).json({ 
      success: false, 
      message: 'Failed to send message. Please try again.' 
    });
  }
});

// Get all contacts (admin only - you can add authentication later)
app.get('/api/contacts', async (req, res) => {
  try {
    const [rows] = await pool.execute(
      'SELECT * FROM contacts ORDER BY created_at DESC'
    );
    res.json({ success: true, data: rows });
  } catch (error) {
    console.error('Error fetching contacts:', error);
    res.status(500).json({ 
      success: false, 
      message: 'Failed to fetch contacts' 
    });
  }
});

// Track project views
app.post('/api/projects/:id/view', async (req, res) => {
  try {
    const { id } = req.params;
    
    // Check if project exists
    const [existing] = await pool.execute(
      'SELECT * FROM project_views WHERE project_id = ?',
      [id]
    );

    if (existing.length > 0) {
      // Update view count
      await pool.execute(
        'UPDATE project_views SET views = views + 1 WHERE project_id = ?',
        [id]
      );
    } else {
      // Insert new record
      await pool.execute(
        'INSERT INTO project_views (project_id, views) VALUES (?, 1)',
        [id]
      );
    }

    res.json({ success: true, message: 'View recorded' });
  } catch (error) {
    console.error('Error tracking view:', error);
    res.status(500).json({ 
      success: false, 
      message: 'Failed to track view' 
    });
  }
});

// Get project views
app.get('/api/projects/views', async (req, res) => {
  try {
    const [rows] = await pool.execute('SELECT * FROM project_views');
    res.json({ success: true, data: rows });
  } catch (error) {
    console.error('Error fetching views:', error);
    res.status(500).json({ 
      success: false, 
      message: 'Failed to fetch views' 
    });
  }
});

// Start server
app.listen(PORT, () => {
  console.log(`🚀 Server is running on http://localhost:${PORT}`);
});
