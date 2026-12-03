import { Router } from 'express';
import bcrypt from 'bcryptjs';
import jwt from 'jsonwebtoken';
import { body, validationResult } from 'express-validator';
import User from '../models/User.js';
import { requireAuth } from '../middleware/auth.js';
const router = Router();
const validate = (req, res, next) => { const errors = validationResult(req); if (!errors.isEmpty()) return res.status(400).json({ message: errors.array()[0].msg }); next(); };
const publicUser = user => ({ id: user.id, name: user.name, email: user.email, preferences: user.preferences });
const tokenFor = user => jwt.sign({ sub: user.id, ver: user.tokenVersion }, process.env.JWT_SECRET, { expiresIn: '12h' });

router.post('/register', body('name').trim().isLength({ min: 2, max: 100 }), body('email').isEmail().normalizeEmail(), body('password').isLength({ min: 8, max: 128 }), validate, async (req, res, next) => {
  try {
    const { name, email, password } = req.body;
    if (await User.exists({ email })) return res.status(409).json({ message: 'An account with that email already exists.' });
    const user = await User.create({ name, email, password: await bcrypt.hash(password, 12) });
    res.status(201).json({ token: tokenFor(user), user: publicUser(user) });
  } catch (error) { next(error); }
});
router.post('/login', body('email').isEmail().normalizeEmail(), body('password').notEmpty(), validate, async (req, res, next) => {
  try {
    const user = await User.findOne({ email: req.body.email }).select('+password');
    if (!user || !(await bcrypt.compare(req.body.password, user.password))) return res.status(401).json({ message: 'Invalid email or password.' });
    res.json({ token: tokenFor(user), user: publicUser(user) });
  } catch (error) { next(error); }
});
router.post('/logout', requireAuth, async (req, res, next) => { try { req.user.tokenVersion += 1; await req.user.save(); res.json({ message: 'Logged out.' }); } catch (e) { next(e); } });
router.get('/me', requireAuth, (req, res) => res.json({ user: publicUser(req.user) }));
export default router;
