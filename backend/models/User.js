const mongoose = require('mongoose');

const userSchema = new mongoose.Schema({
  firstName: { type: String, required: true, trim: true },
  lastName: { type: String, required: true, trim: true },
  email: { type: String, trim: true, lowercase: true },
  password: { type: String, required: true, minlength: 6 },
  studentId: {
    type: String,
    unique: true,
    sparse: true,
    required: function () {
      return this.role !== 'admin';
    }
  },
  adminId: { type: String, unique: true, sparse: true },
  program: { type: String, enum: ['Computer Science', 'Business', 'Engineering', 'Arts', 'Science'] },
  year: { type: Number, min: 1, max: 6 },
  section: { type: String, trim: true, uppercase: true },
  gpa: { type: Number, min: 0, max: 10 },
  mobileNumber: { type: String, trim: true },
  role: { type: String, enum: ['student', 'admin'], default: 'student' },
  language: { type: String, default: 'en' },
  notifications: { type: Boolean, default: true },
  theme: { type: String, enum: ['light', 'dark'], default: 'light' },
  socialProfiles: {
    facebook: String,
    twitter: String,
    linkedin: String,
    instagram: String
  },
  isActive: { type: Boolean, default: true },
  lastLogin: { type: Date, default: Date.now },
  createdAt: { type: Date, default: Date.now },
  updatedAt: { type: Date, default: Date.now }
});

const supportTicketSchema = new mongoose.Schema({
  userId: { type: mongoose.Schema.Types.ObjectId, ref: 'User', required: true },
  subject: { type: String, required: true, maxlength: 200 },
  description: { type: String, required: true, maxlength: 2000 },
  source: {
    type: String,
    enum: ['general', 'chatbot'],
    default: 'general'
  },
  studentQuestion: { type: String, maxlength: 2000 },
  language: { type: String, default: 'en' },
  category: {
    type: String,
    enum: ['admission', 'academic', 'financial', 'campus', 'mental-health', 'technical'],
    required: true
  },
  priority: {
    type: String,
    enum: ['low', 'medium', 'high', 'urgent'],
    default: 'medium'
  },
  status: {
    type: String,
    enum: ['open', 'in-progress', 'resolved', 'closed'],
    default: 'open'
  },
  assignedTo: { type: mongoose.Schema.Types.ObjectId, ref: 'User' },
  resolution: String,
  resolutionTime: Number,
  adminAnswer: { type: String, maxlength: 4000 },
  answeredBy: { type: mongoose.Schema.Types.ObjectId, ref: 'User' },
  answeredAt: Date,
  studentNotified: { type: Boolean, default: false },
  studentRead: { type: Boolean, default: false },
  messages: [{
    sender: { type: mongoose.Schema.Types.ObjectId, ref: 'User' },
    message: String,
    timestamp: { type: Date, default: Date.now },
    isInternal: Boolean
  }],
  createdAt: { type: Date, default: Date.now },
  updatedAt: { type: Date, default: Date.now },
  resolvedAt: Date
});

const chatResponseFeedbackSchema = new mongoose.Schema({
  userId: { type: mongoose.Schema.Types.ObjectId, ref: 'User', required: true },
  responseId: { type: String, required: true, trim: true },
  question: { type: String, required: true, maxlength: 2000 },
  normalizedQuestion: { type: String, required: true, maxlength: 2000 },
  reply: { type: String, required: true, maxlength: 4000 },
  vote: { type: String, enum: ['up', 'down'], required: true },
  language: { type: String, default: 'en' },
  createdAt: { type: Date, default: Date.now },
  updatedAt: { type: Date, default: Date.now }
});
chatResponseFeedbackSchema.index({ userId: 1, responseId: 1 }, { unique: true });
chatResponseFeedbackSchema.index({ normalizedQuestion: 1, vote: 1, updatedAt: -1 });

const chatFeedbackSummarySchema = new mongoose.Schema({
  normalizedQuestion: { type: String, required: true, unique: true, maxlength: 2000 },
  sampleQuestion: { type: String, required: true, maxlength: 2000 },
  sampleReply: { type: String, maxlength: 4000 },
  thumbsUpCount: { type: Number, default: 0 },
  thumbsDownCount: { type: Number, default: 0 },
  alertSent: { type: Boolean, default: false },
  alertTicketId: { type: mongoose.Schema.Types.ObjectId, ref: 'SupportTicket' },
  createdAt: { type: Date, default: Date.now },
  updatedAt: { type: Date, default: Date.now },
  lastSeenAt: { type: Date, default: Date.now }
});
chatFeedbackSummarySchema.index({ thumbsDownCount: -1, updatedAt: -1 });

const User = mongoose.model('User', userSchema);
const SupportTicket = mongoose.model('SupportTicket', supportTicketSchema);
const ChatResponseFeedback = mongoose.model('ChatResponseFeedback', chatResponseFeedbackSchema);
const ChatFeedbackSummary = mongoose.model('ChatFeedbackSummary', chatFeedbackSummarySchema);

module.exports = {
  User,
  SupportTicket,
  ChatResponseFeedback,
  ChatFeedbackSummary
};
