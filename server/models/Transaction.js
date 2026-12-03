import mongoose from 'mongoose';
const schema = new mongoose.Schema({
  title: { type: String, required: true, trim: true, maxlength: 100 },
  amountCents: { type: Number, required: true, min: 1, validate: Number.isSafeInteger },
  category: { type: String, required: true, trim: true, maxlength: 50 },
  type: { type: String, enum: ['Income', 'Expense'], required: true },
  date: { type: String, required: true, match: /^\d{4}-\d{2}-\d{2}$/ },
  description: { type: String, maxlength: 2000, default: '' },
  receiptFilename: { type: String, default: '' },
  recurringPayment: { type: mongoose.Schema.Types.ObjectId, ref: 'RecurringPayment', default: null },
  legacyRecurringId: { type: String, default: '' },
  user: { type: mongoose.Schema.Types.ObjectId, ref: 'User', required: true, index: true }
}, { timestamps: true });
schema.index({ user: 1, date: -1 });
schema.index({ user: 1, recurringPayment: 1, date: 1 }, { unique: true, partialFilterExpression: { recurringPayment: { $type: 'objectId' } } });
export default mongoose.model('Transaction', schema);
