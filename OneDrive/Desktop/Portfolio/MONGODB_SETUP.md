# MongoDB Atlas + Vercel Functions Setup Guide

## 🎯 Overview
- **Database**: MongoDB Atlas (Free 512MB)
- **Backend**: Vercel Serverless Functions (Free)
- **Frontend**: Vercel (Free)

**Total Cost: $0 Forever** 🎉

---

## Part 1: Setup MongoDB Atlas (Database)

### Step 1: Create MongoDB Atlas Account
1. Go to https://www.mongodb.com/cloud/atlas/register
2. Sign up with Google/GitHub (free)
3. Select **"Free Shared"** tier (M0 Sandbox)
4. Choose cloud provider: **AWS** (or any)
5. Choose region: **Closest to you**
6. Cluster name: `Portfolio` (or any name)
7. Click **"Create Cluster"** (takes 3-5 minutes)

### Step 2: Create Database User
1. On left sidebar, click **"Database Access"**
2. Click **"Add New Database User"**
3. Authentication Method: **Password**
4. Username: `portfolioUser` (or any)
5. Password: Click **"Autogenerate Secure Password"** and **COPY IT!**
6. Database User Privileges: **"Read and write to any database"**
7. Click **"Add User"**

### Step 3: Whitelist IP Address
1. On left sidebar, click **"Network Access"**
2. Click **"Add IP Address"**
3. Click **"Allow Access from Anywhere"** (0.0.0.0/0)
   - This is safe for serverless functions
4. Click **"Confirm"**

### Step 4: Get Connection String
1. Go back to **"Database"** (left sidebar)
2. Click **"Connect"** on your cluster
3. Choose **"Connect your application"**
4. Driver: **Node.js**, Version: **5.5 or later**
5. Copy the connection string:
   ```
   mongodb+srv://portfolioUser:<password>@cluster0.xxxxx.mongodb.net/?retryWrites=true&w=majority
   ```
6. **Replace `<password>` with your actual password!**

### Step 5: Create Database and Collections
1. Click **"Browse Collections"**
2. Click **"Add My Own Data"**
3. Database name: `portfolio_db`
4. Collection name: `contacts`
5. Click **"Create"**

Add more collections:
- Click the **"+"** next to your database
- Add collection: `project_views`

---

## Part 2: Update Your Portfolio Code

### Step 1: Install MongoDB Driver
```bash
npm install mongodb
```

### Step 2: Create Environment Variables

Create `.env.local` file in root:
```env
MONGODB_URI=mongodb+srv://portfolioUser:YOUR_PASSWORD@cluster0.xxxxx.mongodb.net/?retryWrites=true&w=majority
MONGODB_DB=portfolio_db
```

⚠️ **Replace with your actual connection string and password!**

### Step 3: Update Contact Form

File: `src/components/Contact.jsx`

Change the fetch URL from:
```javascript
const response = await fetch('http://localhost:5000/api/contact', {
```

To:
```javascript
const response = await fetch('/api/contact', {
```

That's it! Vercel will automatically route `/api/*` to your serverless functions.

---

## Part 3: Deploy to Vercel

### Step 1: Push to GitHub
```bash
git add .
git commit -m "Add MongoDB Atlas integration"
git push origin main
```

### Step 2: Deploy to Vercel
1. Go to https://vercel.com
2. Sign up with GitHub
3. Click **"New Project"**
4. Import your portfolio repository
5. Framework Preset: **Vite**
6. Root Directory: `./`
7. Build Command: `npm run build`
8. Output Directory: `dist`

### Step 3: Add Environment Variables in Vercel
1. Before clicking "Deploy", go to **"Environment Variables"**
2. Add these variables:
   - **Name**: `MONGODB_URI`
   - **Value**: Your MongoDB connection string
   - **Environments**: Check all (Production, Preview, Development)
   
   - **Name**: `MONGODB_DB`
   - **Value**: `portfolio_db`
   - **Environments**: Check all

3. Click **"Deploy"**

---

## Part 4: Testing

### Test Locally:
```bash
# Install Vercel CLI
npm install -g vercel

# Run locally
vercel dev
```

Then visit http://localhost:3000 and test the contact form.

### Test Production:
1. Go to your Vercel URL: `https://your-portfolio.vercel.app`
2. Fill out contact form
3. Submit
4. Check MongoDB Atlas:
   - Go to **"Browse Collections"**
   - Select `portfolio_db` → `contacts`
   - You should see your submission! 🎉

---

## Part 5: View Submissions in MongoDB Atlas

### Option 1: MongoDB Atlas Dashboard
1. Go to **"Browse Collections"**
2. Select `portfolio_db` → `contacts`
3. View all submissions

### Option 2: Query Data
Click **"Aggregation"** tab to run queries:

**Get all contacts:**
```javascript
[
  { $sort: { createdAt: -1 } }
]
```

**Count contacts:**
```javascript
[
  { $count: "total" }
]
```

**Search by email:**
```javascript
[
  { $match: { email: { $regex: "example.com" } } }
]
```

---

## 📁 Project Structure

```
Portfolio/
├── api/                    # Vercel Serverless Functions
│   ├── contact.js         # Handle contact form
│   └── projects.js        # Track project views
├── src/
│   └── components/
│       └── Contact.jsx    # Updated to use /api/contact
├── .env.local             # Local environment variables
├── package.json
└── vercel.json            # Vercel configuration (auto-created)
```

---

## 🔒 Security

### Environment Variables:
- ✅ Never commit `.env.local` to Git
- ✅ MongoDB connection string is secret
- ✅ Only set in Vercel dashboard

### MongoDB Atlas:
- ✅ Database user has limited permissions
- ✅ IP whitelist configured (0.0.0.0/0 for serverless is okay)
- ✅ Connection string includes credentials

---

## 💰 Pricing (Always Free)

### MongoDB Atlas:
- **512MB storage** - Free forever
- **Shared RAM** - Free forever
- **Unlimited connections** - Free tier

### Vercel:
- **Unlimited websites** - Free for personal
- **100GB bandwidth/month** - Free
- **Serverless functions** - Free (100GB-Hrs)

---

## 🐛 Troubleshooting

### "Cannot connect to MongoDB"
- Check connection string is correct
- Verify password is replaced (not `<password>`)
- Check IP whitelist (0.0.0.0/0)
- Verify environment variables in Vercel

### "Contact form not submitting"
- Check browser console for errors
- Verify `/api/contact` endpoint exists
- Check Vercel function logs
- Verify MongoDB credentials

### "Function timeout"
- MongoDB Atlas might be sleeping (free tier)
- First request might be slow (cold start)
- Subsequent requests will be fast

---

## 📊 Monitoring

### Vercel Dashboard:
- View function logs
- Monitor function executions
- Check error rates

### MongoDB Atlas:
- Monitor database usage
- View query performance
- Check storage usage

---

## 🚀 What You Get

✅ **Free forever database** (MongoDB Atlas)
✅ **Free serverless backend** (Vercel Functions)
✅ **Free frontend hosting** (Vercel)
✅ **Automatic HTTPS**
✅ **Auto-deploy on Git push**
✅ **No server maintenance**
✅ **Scales automatically**

---

## 📝 Summary

1. **MongoDB Atlas**: Free database (512MB)
2. **Vercel Functions**: Replace your Express server (free)
3. **Vercel Hosting**: Deploy your portfolio (free)
4. **Total Cost**: $0/month 🎉

Your contact form data is now stored in the cloud and accessible from MongoDB Atlas dashboard!

---

Ready to deploy? Follow the steps above! 🚀
