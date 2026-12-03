import mongoose from 'mongoose';
const schema = new mongoose.Schema({
  user: { type: mongoose.Schema.Types.ObjectId, ref: 'User', required: true, index: true },
  month: { type: String, required: true, match: /^\d{4}-(0[1-9]|1[0-2])$/ },
  category: { type: String, required: true, trim: true, maxlength: 50, default: 'Overall' },
  limitCents: { type: Number, required: true, min: 1, validate: Number.isSafeInteger }
}, { timestamps: true });
schema.index({ user: 1, month: 1, category: 1 }, { unique: true });
export default mongoose.model('Budget', schema);
