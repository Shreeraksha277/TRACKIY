import mongoose from 'mongoose';
const schema = new mongoose.Schema({
  user: { type: mongoose.Schema.Types.ObjectId, ref: 'User', required: true, index: true },
  title: { type: String, required: true, trim: true, maxlength: 100 },
  amountCents: { type: Number, required: true, min: 1, validate: Number.isSafeInteger },
  category: { type: String, required: true, trim: true, maxlength: 50 },
  type: { type: String, enum: ['Income', 'Expense'], default: 'Expense' },
  frequency: { type: String, enum: ['weekly', 'monthly', 'yearly'], required: true },
  nextDate: { type: String, required: true, match: /^\d{4}-\d{2}-\d{2}$/ },
  endDate: { type: String, default: null, match: /^(\d{4}-\d{2}-\d{2})?$/ },
  active: { type: Boolean, default: true }
}, { timestamps: true });
schema.index({ user: 1, active: 1, nextDate: 1 });
export default mongoose.model('RecurringPayment', schema);
