import mongoose from 'mongoose';

const preferencesSchema = new mongoose.Schema({
  theme: { type: String, enum: ['light', 'dark'], default: 'light' },
  currency: { type: String, enum: ['INR', 'USD', 'EUR', 'GBP'], default: 'INR' }
}, { _id: false });

const userSchema = new mongoose.Schema({
  name: { type: String, required: true, trim: true, minlength: 2, maxlength: 100 },
  email: { type: String, required: true, unique: true, lowercase: true, trim: true, maxlength: 254 },
  password: { type: String, required: true, select: false },
  preferences: { type: preferencesSchema, default: () => ({}) },
  tokenVersion: { type: Number, default: 0 }
}, { timestamps: true });

userSchema.index({ email: 1 }, { unique: true });
export default mongoose.model('User', userSchema);
