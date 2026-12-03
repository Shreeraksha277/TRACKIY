import mongoose from 'mongoose';
const schema = new mongoose.Schema({
  user: { type: mongoose.Schema.Types.ObjectId, ref: 'User', required: true, index: true },
  name: { type: String, required: true, trim: true, maxlength: 100 },
  targetCents: { type: Number, required: true, min: 1, validate: Number.isSafeInteger },
  savedCents: { type: Number, default: 0, min: 0, validate: Number.isSafeInteger },
  targetDate: { type: String, default: null, match: /^(\d{4}-\d{2}-\d{2})?$/ }
}, { timestamps: true });
export default mongoose.model('SavingsGoal', schema);
