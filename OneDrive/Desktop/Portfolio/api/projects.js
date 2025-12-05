import { MongoClient } from 'mongodb';

let cachedClient = null;
let cachedDb = null;

async function connectToDatabase() {
  if (cachedClient && cachedDb) {
    return { client: cachedClient, db: cachedDb };
  }

  const client = await MongoClient.connect(process.env.MONGODB_URI, {
    useNewUrlParser: true,
    useUnifiedTopology: true,
  });

  const db = client.db(process.env.MONGODB_DB);

  cachedClient = client;
  cachedDb = db;

  return { client, db };
}

export default async function handler(req, res) {
  const { id } = req.query;

  if (req.method === 'POST') {
    // Track project view
    try {
      const { db } = await connectToDatabase();

      const result = await db.collection('project_views').findOneAndUpdate(
        { projectId: id },
        { 
          $inc: { views: 1 },
          $set: { lastViewed: new Date() }
        },
        { upsert: true, returnDocument: 'after' }
      );

      return res.status(200).json({
        success: true,
        views: result.value?.views || 1,
      });
    } catch (error) {
      console.error('Error tracking view:', error);
      return res.status(500).json({
        success: false,
        message: 'Failed to track view',
      });
    }
  } else if (req.method === 'GET') {
    // Get project views
    try {
      const { db } = await connectToDatabase();

      const views = await db.collection('project_views').find({}).toArray();

      return res.status(200).json({
        success: true,
        data: views,
      });
    } catch (error) {
      console.error('Error fetching views:', error);
      return res.status(500).json({
        success: false,
        message: 'Failed to fetch views',
      });
    }
  } else {
    return res.status(405).json({ success: false, message: 'Method not allowed' });
  }
}
