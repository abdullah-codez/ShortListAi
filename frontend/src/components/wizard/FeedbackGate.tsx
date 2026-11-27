import React, { useState } from 'react';
import { Star, ArrowLeft, Send, Check } from 'lucide-react';
import { submitFeedback } from '../../lib/api';

interface FeedbackGateProps {
  sessionToken: string;
  onReset?: () => void;
}

export const FeedbackGate: React.FC<FeedbackGateProps> = ({ sessionToken, onReset }) => {
  const [rating, setRating] = useState(5);
  const [feedbackText, setFeedbackText] = useState('');
  const [email, setEmail] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      await submitFeedback(sessionToken, feedbackText, rating, email);
      setSubmitted(true);
    } catch (err: any) {
      console.error(err);
      setError(err?.message || 'Could not submit feedback. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  if (submitted) {
    return (
      <div className="max-w-md mx-auto chess-panel p-8 text-center space-y-4">
        <div className="w-14 h-14 bg-[#1d2616] text-[#81b64c] rounded-2xl flex items-center justify-center mx-auto border-2 border-[#81b64c] shadow-[0_4px_0_#537b2b]">
          <Check className="w-8 h-8 stroke-[3]" />
        </div>
        <h2 className="text-xl font-black text-white uppercase tracking-tight">Feedback Received!</h2>
        <p className="text-xs text-[#c3c1be] leading-relaxed">
          Thank you for helping us improve the platform.
          {email ? " Your email has been registered for early-access perks and credits upon our official release!" : ""}
        </p>
        <p className="text-[11px] font-mono text-[#9e9c97] pt-2">
          Your daily generations reset at midnight.
        </p>
        {onReset && (
          <button
            onClick={onReset}
            className="mt-4 inline-flex items-center space-x-1.5 text-xs font-bold text-[#81b64c] hover:underline"
          >
            <ArrowLeft className="w-4 h-4" />
            <span>Return to Resume Builder</span>
          </button>
        )}
      </div>
    );
  }

  return (
    <div className="max-w-md mx-auto chess-panel p-7 space-y-5">
      <div className="text-center space-y-2">
        <div className="inline-block bg-[#3b3223] text-[#e6912c] text-[10px] font-black uppercase px-2.5 py-0.5 rounded-full border border-[#e6912c]/40 mb-1">
          Daily Free Limit Reached (2/2)
        </div>
        <h2 className="text-xl font-black text-white uppercase tracking-tight">
          You've Completed Today's Generations
        </h2>
        <p className="text-xs text-[#9e9c97] leading-relaxed">
          The beta version allows 2 free tailored resumes per day. Share your quick feedback to help us refine the builder and unlock early perks!
        </p>
      </div>

      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label className="block text-[11px] font-black uppercase text-[#c3c1be] mb-1.5 text-center">
            Rate Your Results
          </label>
          <div className="flex justify-center space-x-2 py-1">
            {[1, 2, 3, 4, 5].map((star) => (
              <button
                type="button"
                key={star}
                onClick={() => setRating(star)}
                className={`p-1 transition-transform ${
                  star <= rating ? 'text-[#e6912c] scale-110' : 'text-[#484540] hover:text-[#706c64]'
                }`}
              >
                <Star className="w-6 h-6 fill-current stroke-[2]" />
              </button>
            ))}
          </div>
        </div>

        <div>
          <label className="block text-[11px] font-black uppercase text-[#c3c1be] mb-1">
            Feedback & Feature Requests
          </label>
          <textarea
            required
            rows={4}
            value={feedbackText}
            onChange={(e) => setFeedbackText(e.target.value)}
            placeholder="What worked well? What adjustments would improve your resume?"
            className="chess-input w-full p-3 text-xs text-white"
          />
        </div>

        <div>
          <label className="block text-[11px] font-black uppercase text-[#c3c1be] mb-1">
            Email (Optional — For Beta Rewards)
          </label>
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@domain.com"
            className="chess-input w-full p-2.5 text-xs text-white"
          />
          <span className="text-[10px] text-[#8b8985] mt-1 block font-mono">
            Zero spam. Used exclusively for full-release perks and credits.
          </span>
        </div>

        {error && (
          <p className="text-xs font-bold text-[#dc4542]" role="alert">{error}</p>
        )}

        <button
          type="submit"
          disabled={loading}
          className="btn-chess-green w-full py-3.5 text-xs font-black uppercase tracking-wider space-x-2"
        >
          <Send className="w-3.5 h-3.5 stroke-[3]" />
          <span>{loading ? 'Submitting...' : 'Submit Feedback'}</span>
        </button>
      </form>
    </div>
  );
};
