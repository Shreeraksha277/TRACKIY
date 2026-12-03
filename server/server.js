import 'dotenv/config';
import app from './app.js';
import connectDB from './config/db.js';
const port = Number(process.env.PORT || 5000);
if (!process.env.JWT_SECRET || process.env.JWT_SECRET.length < 32) throw new Error('Set JWT_SECRET to at least 32 characters in server/.env');
await connectDB();
app.listen(port, () => console.log(`TRACKIY API listening on http://localhost:${port}`));
