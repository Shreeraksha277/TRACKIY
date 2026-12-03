import { Router } from 'express';
import multer from 'multer';
import path from 'node:path';
import crypto from 'node:crypto';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
import Transaction from '../models/Transaction.js';
import { requireAuth } from '../middleware/auth.js';
const router = Router();
const uploadDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../uploads');
fs.mkdirSync(uploadDir, { recursive: true });
const upload = multer({ storage: multer.diskStorage({ destination: uploadDir, filename: (_req, file, cb) => cb(null, `${crypto.randomUUID()}${path.extname(file.originalname).toLowerCase()}`) }), limits: { fileSize: 5 * 1024 * 1024 }, fileFilter: (_req, file, cb) => cb(null, ['image/jpeg', 'image/png'].includes(file.mimetype)) });
const cents = v => { const n = Number(v); return Number.isFinite(n) && n > 0 && n <= 999999999 ? Math.round(n * 100) : null; };
const asJson = d => ({ ...d.toObject(), amount: d.amountCents / 100 });
router.use(requireAuth);
router.get('/', async (req, res, next) => { try {
  const { search, type, category, month, year, start, end } = req.query;
  const filter = { user: req.user.id };
  if (type && ['Income', 'Expense'].includes(type)) filter.type = type;
  if (category) filter.category = category;
  if (search) filter.title = { $regex: String(search).slice(0, 80).replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), $options: 'i' };
  if (month && /^\d{4}-\d\d$/.test(month)) filter.date = { $regex: `^${month}` };
  else if (year && /^\d{4}$/.test(year)) filter.date = { $regex: `^${year}` };
  if (start || end) filter.date = { ...(start ? { $gte: start } : {}), ...(end ? { $lte: end } : {}) };
  const page = Math.max(1, Number(req.query.page) || 1), limit = Math.min(100, Math.max(1, Number(req.query.limit) || 20));
  const [rows, total] = await Promise.all([Transaction.find(filter).sort(req.query.sort === 'amount' ? { amountCents: 1 } : { date: -1, createdAt: -1 }).skip((page - 1) * limit).limit(limit), Transaction.countDocuments(filter)]);
  res.json({ transactions: rows.map(asJson), page, pages: Math.ceil(total / limit), total });
} catch (e) { next(e); } });
router.post('/', upload.single('receipt'), async (req, res, next) => { try {
  const amountCents = cents(req.body.amount);
  if (!req.body.title?.trim() || !req.body.category?.trim() || !amountCents || !['Income', 'Expense'].includes(req.body.type) || !/^\d{4}-\d{2}-\d{2}$/.test(req.body.date || '')) return res.status(400).json({ message: 'Provide title, positive amount, category, valid type and date.' });
  const tx = await Transaction.create({ title: req.body.title.trim().slice(0, 100), amountCents, category: req.body.category.trim().slice(0, 50), type: req.body.type, date: req.body.date, description: (req.body.description || '').slice(0, 2000), receiptFilename: req.file?.filename || '', user: req.user.id });
  res.status(201).json({ transaction: asJson(tx) });
} catch (e) { next(e); } });
router.get('/:id', async (req, res, next) => { try { const tx = await Transaction.findOne({ _id: req.params.id, user: req.user.id }); if (!tx) return res.status(404).json({ message: 'Transaction not found.' }); res.json({ transaction: asJson(tx) }); } catch (e) { next(e); } });
router.put('/:id', upload.single('receipt'), async (req, res, next) => { try {
  const tx = await Transaction.findOne({ _id: req.params.id, user: req.user.id }); if (!tx) return res.status(404).json({ message: 'Transaction not found.' });
  const amountCents = cents(req.body.amount);
  if (!req.body.title?.trim() || !req.body.category?.trim() || !amountCents || !['Income', 'Expense'].includes(req.body.type) || !/^\d{4}-\d{2}-\d{2}$/.test(req.body.date || '')) return res.status(400).json({ message: 'Provide title, positive amount, category, valid type and date.' });
  Object.assign(tx, { title: req.body.title.trim().slice(0,100), amountCents, category: req.body.category.trim().slice(0,50), type: req.body.type, date: req.body.date, description: (req.body.description || '').slice(0,2000) });
  if (req.file) { if (tx.receiptFilename) fs.rmSync(path.join(uploadDir, tx.receiptFilename), { force: true }); tx.receiptFilename = req.file.filename; }
  await tx.save(); res.json({ transaction: asJson(tx) });
} catch (e) { next(e); } });
router.delete('/:id', async (req, res, next) => { try { const tx = await Transaction.findOneAndDelete({ _id: req.params.id, user: req.user.id }); if (!tx) return res.status(404).json({ message: 'Transaction not found.' }); if (tx.receiptFilename) fs.rmSync(path.join(uploadDir, tx.receiptFilename), { force: true }); res.json({ message: 'Transaction deleted.' }); } catch (e) { next(e); } });
router.get('/:id/receipt', async (req, res, next) => { try { const tx = await Transaction.findOne({ _id: req.params.id, user: req.user.id }); if (!tx?.receiptFilename) return res.status(404).json({ message: 'Receipt not found.' }); res.sendFile(path.join(uploadDir, tx.receiptFilename)); } catch (e) { next(e); } });
export default router;
