# MySQL Setup Guide for Portfolio

## 🚀 Quick Start

### Step 1: Install MySQL & MySQL Workbench

1. **Download MySQL:**
   - Go to https://dev.mysql.com/downloads/mysql/
   - Download MySQL Community Server for Windows
   - Run installer and follow the setup wizard
   - **Important:** Set a root password during installation (remember it!)

2. **Download MySQL Workbench:**
   - Go to https://dev.mysql.com/downloads/workbench/
   - Download and install MySQL Workbench
   - This gives you a visual interface to manage your database

### Step 2: Setup Database in MySQL Workbench

1. **Open MySQL Workbench**
2. Click on **"+"** to create a new connection
3. Enter connection details:
   - Connection Name: `Portfolio Local`
   - Hostname: `localhost`
   - Port: `3306`
   - Username: `root`
4. Click **"Test Connection"** and enter your password
5. Click **"OK"** to save

6. **Create the Database:**
   - Double-click your new connection to open it
   - Go to **File → Open SQL Script**
   - Navigate to `Portfolio/server/schema.sql`
   - Click the **⚡ Execute** button (or press Ctrl+Shift+Enter)
   - You should see "portfolio_db" database created in the left sidebar

### Step 3: Configure Server

1. Open `server/.env` file
2. Update with your MySQL password:
   ```env
   DB_HOST=localhost
   DB_USER=root
   DB_PASSWORD=YOUR_ACTUAL_PASSWORD_HERE
   DB_NAME=portfolio_db
   DB_PORT=3306
   PORT=5000
   ```

### Step 4: Start the Backend Server

Open a terminal in the `server` folder and run:

```bash
# Install dependencies (if not already done)
npm install

# Start the server
npm run dev
```

You should see:
```
✅ MySQL Database connected successfully!
🚀 Server is running on http://localhost:5000
```

### Step 5: Start the Frontend

In a **separate terminal**, from the main Portfolio folder:

```bash
npm run dev
```

## ✅ Testing the Setup

1. **Test Database Connection:**
   - In MySQL Workbench, run:
     ```sql
     USE portfolio_db;
     SHOW TABLES;
     ```
   - You should see: `contacts`, `project_views`, `visitor_analytics`

2. **Test API:**
   - Open browser: http://localhost:5000/api/health
   - Should show: `{"status":"OK","message":"Server is running"}`

3. **Test Contact Form:**
   - Go to your portfolio website
   - Fill out the contact form
   - Submit it
   - Check MySQL Workbench:
     ```sql
     SELECT * FROM contacts;
     ```
   - You should see your submitted message!

## 📊 View Your Data in MySQL Workbench

```sql
-- View all contact submissions
SELECT * FROM contacts ORDER BY created_at DESC;

-- Count total messages
SELECT COUNT(*) as total_messages FROM contacts;

-- View recent contacts (last 10)
SELECT name, email, created_at 
FROM contacts 
ORDER BY created_at DESC 
LIMIT 10;

-- Delete a specific contact (be careful!)
DELETE FROM contacts WHERE id = 1;

-- Clear all contacts (be very careful!)
TRUNCATE TABLE contacts;
```

## 🔧 Troubleshooting

### Error: "MySQL not running"
- **Windows:** Open Services (Win+R → services.msc)
- Find "MySQL80" or "MySQL"
- Right-click → Start

### Error: "Access denied for user 'root'"
- Double-check password in `.env` file
- Reset MySQL root password if needed

### Error: "Port 5000 already in use"
- Change `PORT=5001` in `.env`
- Update fetch URL in Contact.jsx to `http://localhost:5001`

### Error: "Database 'portfolio_db' doesn't exist"
- Run `schema.sql` in MySQL Workbench again

## 🎯 Next Steps

Now that MySQL is set up, you can:

1. ✅ **Receive contact form submissions** - automatically saved to database
2. 📊 **View analytics** - track project views
3. 💾 **Backup data** - export from MySQL Workbench
4. 🔒 **Add authentication** - protect admin routes later

## 📱 Production Deployment

When deploying to production, you'll need:
- Cloud MySQL database (AWS RDS, Google Cloud SQL, or PlanetScale)
- Update `.env` with production credentials
- Deploy backend to Heroku/Railway/Vercel
- Update frontend API URL to production backend URL

---

**Need Help?** Check `server/README.md` for more detailed information!
