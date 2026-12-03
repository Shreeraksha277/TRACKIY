import mongoose from 'mongoose';
const schema = new mongoose.Schema({
  user: { type: mongoose.Schema.Types.ObjectId, ref: 'User', required: true, index: true },
  message: { type: String, required: true, maxlength: 255 },
  createdAt: { type: Date, default: Date.now },
  read: { type: Boolean, default: false },
  fingerprint: { type: String, required: true, maxlength: 160 }
}, { timestamps: true });
schema.index({ fingerprint: 1 }, { unique: true });
schema.index({ user: 1, createdAt: -1 });
export default mongoose.model('Notification', schema);
