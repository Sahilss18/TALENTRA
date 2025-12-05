# Portfolio Backend Server

Backend server for portfolio website with MySQL database integration.

## Setup Instructions

### 1. Install MySQL

1. Download and install [MySQL Community Server](https://dev.mysql.com/downloads/mysql/)
2. Download and install [MySQL Workbench](https://dev.mysql.com/downloads/workbench/)
3. During installation, set a root password (remember this!)

### 2. Create Database

1. Open **MySQL Workbench**
2. Create a new connection to `localhost:3306`
3. Enter your root password
4. Open the `schema.sql` file in Workbench
5. Execute the entire script (⚡ icon or Ctrl+Shift+Enter)
6. This will create the `portfolio_db` database and all tables

### 3. Configure Environment

1. Open `server/.env` file
2. Update the database credentials:
   ```env
   DB_HOST=localhost
   DB_USER=root
   DB_PASSWORD=your_actual_password
   DB_NAME=portfolio_db
   DB_PORT=3306
   PORT=5000
   ```

### 4. Install Dependencies

```bash
cd server
npm install
```

### 5. Run the Server

**Development mode (with auto-restart):**
```bash
npm run dev
```

**Production mode:**
```bash
npm start
```

The server will run on `http://localhost:5000`

## API Endpoints

### Health Check
- **GET** `/api/health` - Check if server is running

### Contact Form
- **POST** `/api/contact` - Submit contact form
  ```json
  {
    "name": "John Doe",
    "email": "john@example.com",
    "message": "Hello!"
  }
  ```
- **GET** `/api/contacts` - Get all contact submissions

### Project Analytics
- **POST** `/api/projects/:id/view` - Track project view
- **GET** `/api/projects/views` - Get all project view counts

## Database Tables

### `contacts`
- `id` - Auto-increment primary key
- `name` - Contact name
- `email` - Contact email
- `message` - Message content
- `created_at` - Timestamp

### `project_views`
- `id` - Auto-increment primary key
- `project_id` - Unique project identifier
- `views` - View count
- `last_viewed` - Last view timestamp

### `visitor_analytics`
- `id` - Auto-increment primary key
- `ip_address` - Visitor IP
- `user_agent` - Browser info
- `page_visited` - Page URL
- `visited_at` - Visit timestamp

## Testing with MySQL Workbench

1. Open MySQL Workbench
2. Connect to your database
3. Run queries:
   ```sql
   -- View all contacts
   SELECT * FROM contacts;
   
   -- View project analytics
   SELECT * FROM project_views;
   
   -- Count total messages
   SELECT COUNT(*) as total_messages FROM contacts;
   ```

## Troubleshooting

**Connection Error:**
- Verify MySQL is running (check Services on Windows)
- Check credentials in `.env` file
- Ensure port 3306 is not blocked by firewall

**Database Not Found:**
- Run `schema.sql` in MySQL Workbench
- Or manually create: `CREATE DATABASE portfolio_db;`

**Port Already in Use:**
- Change `PORT` in `.env` to different number (e.g., 5001)
